"""Ring-closure features from closures the user (or an adapter) declared.

Closures are never guessed from proximity: two atoms that happen to be close are not
treated as bonded. Without a declared closure every feature here is NaN.

Definitions
-----------
*Covalent residue graph* ``G``.

Nodes. One node per residue *position* ``(chain, seq, ins)`` of the peptide chains and of
the component chains (linker or staple chains that a declared closure names and that have
neither role), taken over the UNION of the residues of all poses. A position is a node
whether or not its residue is mapped (identical in every pose): a residue that one pose
lacks keeps its place. If two poses name different components at one position it is still
one node, so such a disagreement cannot lengthen a path.

Edges. (a) *Backbone*: inside one peptide chain, two positions that are consecutive when
the positions of that chain are put in ``(seq, ins)`` order (the empty insertion code
first: 5, 5A, 5B, 6). The chain is one unbroken backbone, so a gap in the numbering
(1, 2, 3, 5, 6) does not cut it; this is the rule ``io/roles.py`` uses when it decides
which links close a ring, and the two modules must agree about the same chain. Component
chains get no backbone edge. (b) *Closure*: the two positions of every declared closure
whose two ends can be resolved.

One difference from ``io/roles.py`` remains and is stated here because it cannot be
removed in this module: ``roles.py`` gives backbone edges to polymer chains only, while
this module gives them to every chain declared as a peptide chain (``MappedCase`` does
not carry the chain kind). The two agree unless a non-polymer chain with two or more
residues is declared as a peptide chain.

Resolving a closure end. An ``AtomRef`` names ``chain`` and ``seq``; ``comp`` and ``ins``
narrow the address only when they are stated (``None`` = not stated). Among the nodes that
fit, the first one in chain order is taken, so an end without ``ins`` goes to the residue
without insertion code when 5 and 5A both exist. The length of the closure is measured on
the atoms of exactly the residues the graph uses. A closure with an end on a receptor
chain, or on a residue that occurs in no pose, is ignored (no edge, no distance, no
length).

*Graph distance to a closure*. ``d(r, c)`` is the smaller of the two shortest-path
lengths in ``G`` from residue ``r`` to the residues joined by closure ``c``. For a
head-to-tail ring of eight residues closed between residues 1 and 8, residue ``i`` has
``d = min(i - 1, 8 - i)``. For a staple ``CYS1 - linker - CYS8``, each cysteine and the
linker are at distance 0 of their own closure. A residue with no path to the closure has
no distance (NaN), which is different from a large one.

*Closure length*. The distance between the two declared atoms inside one pose, so it does
not depend on the frame of the pose. It needs both atoms in every pose with the same
atom set, so it is NaN when an end residue is not mapped, although the graph distance of
that closure is still known. It is a feature, not a validity test: declared closure atoms
in predicted poses were measured from 0.5 to 4.7 A apart.

Why the order of the poses cannot matter
----------------------------------------
The node set is a union over poses, and a union has no order. The node order, the
backbone edges and the resolution of closure ends are functions of that set and of
``Roles`` only (``mapping.residues_in_chain_order`` is a sort with a total key). Hence
``G`` and every ``d(r, c)`` are the same for any order of the poses. A closure length is
one number per pose; the features use its median and its range (max - min), which are
functions of the multiset of the five values. The "nearest closure" of a residue is an
argmin over closures in declared order, which does not involve the poses.

What the three features mean, and what they do not
--------------------------------------------------
They are defined on ``Roles.closures`` only. ``G`` is not the full covalent graph of the
molecule: a declared link that closes no ring (a terminal cap, a bridge between two
segments) is not in ``Roles.closures`` and therefore not in ``G``. Two consequences for a
peptide that the engine writes as several chains:

* an ordinary amide bond into a residue written as its own component chain is a declared
  closure, so ``seq_dist_to_closure`` is then the distance to the nearest segment boundary
  or ring-closing link, not a position in one ring;
* a segment that is attached to the ring segment only by a link that closes no ring has
  no path to any closure and gets NaN, while the same atoms written as one chain would
  get a finite tail distance.

When two closures are equally near, the two length features come from the one declared
first (file order of the links). The values are therefore comparable between peptides
only when the peptides are written the same way (one chain, closures declared); a fitted
model must not use these columns across differently segmented peptides.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from ..contracts import AtomRef, Roles
from ..types import MappedCase, ResidueKey
from .mapping import component_chains, residues_in_chain_order

# (chain, seq, ins): one place in a chain, whatever component a pose names there.
_Position = tuple[str, int, str]


def _position(key: ResidueKey) -> _Position:
    return (key.chain, key.seq, key.ins)


def _matches(key: ResidueKey, ref: AtomRef) -> bool:
    """True when ``ref`` can address ``key``: chain and number always, ``comp`` and ``ins`` when stated."""
    return (
        key.chain == ref.chain
        and key.seq == ref.seq
        and (ref.comp is None or key.comp == ref.comp)
        and (ref.ins is None or key.ins == ref.ins.strip())
    )


@dataclass(frozen=True)
class _Graph:
    """Nodes of ``G`` and, per declared closure, the node numbers of its two ends (None = ignored).

    ``keys[i]`` holds the residue keys seen at node ``i``: one key, unless the poses
    disagree about the component at that position.
    """

    keys: list[list[ResidueKey]]
    chains: list[str]  # chain id of every node
    n_peptide: int  # the first n_peptide nodes are the peptide positions in chain order
    node_of_position: dict[_Position, int]
    ends: list[tuple[int, int] | None]


def _graph(mapped: MappedCase, roles: Roles) -> _Graph:
    """Build the node list and resolve every closure end (see the module docstring).

    The mapped residues are added to ``peptide_order`` / ``component_order`` before
    sorting, so a ``MappedCase`` built by hand without those lists still gives every
    mapped peptide residue a node.
    """
    peptide = residues_in_chain_order(
        [*mapped.peptide_order, *mapped.peptide.residues], roles.peptide_chains
    )
    peptide_positions = {_position(key) for key in peptide}
    mapped_components = mapped.components.residues if mapped.components is not None else []
    components = residues_in_chain_order(
        [
            key
            for key in [*mapped.component_order, *mapped_components]
            if _position(key) not in peptide_positions
        ],
        component_chains(roles),
    )

    # Keys that share a position are neighbours in the sorted lists (the sort key is
    # chain, seq, ins, comp), so one pass groups them and keeps the chain order.
    keys: list[list[ResidueKey]] = []
    node_of_position: dict[_Position, int] = {}
    n_peptide = 0
    for role_keys, is_peptide in ((peptide, True), (components, False)):
        for key in role_keys:
            node = node_of_position.setdefault(_position(key), len(keys))
            if node == len(keys):
                keys.append([])
                n_peptide += int(is_peptide)
            keys[node].append(key)

    def node_of(ref: AtomRef) -> int | None:
        # First match in chain order: deterministic, and "" sorts before any insertion code.
        for node, node_keys in enumerate(keys):
            if any(_matches(key, ref) for key in node_keys):
                return node
        return None

    ends: list[tuple[int, int] | None] = []
    for closure in roles.closures:
        a, b = node_of(closure.atom_a), node_of(closure.atom_b)
        ends.append(None if a is None or b is None else (a, b))
    return _Graph(
        keys=keys,
        chains=[node_keys[0].chain for node_keys in keys],
        n_peptide=n_peptide,
        node_of_position=node_of_position,
        ends=ends,
    )


def _atom_table(mapped: MappedCase) -> dict[tuple[ResidueKey, str], np.ndarray]:
    """``(residue, atom name) -> (n_poses, 3)`` for the mapped peptide and component atoms."""
    table: dict[tuple[ResidueKey, str], np.ndarray] = {}
    sources = [mapped.peptide] if mapped.components is None else [mapped.peptide, mapped.components]
    for source in sources:
        for j, (r, name) in enumerate(
            zip(source.res_index.tolist(), source.atom_names, strict=True)
        ):
            table.setdefault((source.residues[r], name), source.coords[:, j, :])
    return table


def _lengths(mapped: MappedCase, roles: Roles, graph: _Graph) -> np.ndarray:
    out = np.full((len(roles.closures), mapped.n_poses), np.nan)
    atoms = _atom_table(mapped)

    def end_atom(node: int, ref: AtomRef) -> np.ndarray | None:
        # The atom of the residue the graph resolved this end to. Only a residue that is
        # mapped in every pose has an entry in ``atoms``.
        for key in graph.keys[node]:
            if _matches(key, ref) and (key, ref.atom) in atoms:
                return atoms[(key, ref.atom)]
        return None

    for c, (closure, ends) in enumerate(zip(roles.closures, graph.ends, strict=True)):
        if ends is None:
            continue
        a = end_atom(ends[0], closure.atom_a)
        b = end_atom(ends[1], closure.atom_b)
        if a is None or b is None:
            continue
        out[c] = np.linalg.norm(a - b, axis=1)
    return out


def closure_lengths(mapped: MappedCase, roles: Roles) -> np.ndarray:
    """``(n_closures, n_poses)`` distance between the two declared closure atoms.

    A row is NaN in every pose when an end cannot be resolved, when the resolved residue is
    not mapped in every pose, or when it has no atom of the declared name.
    """
    return _lengths(mapped, roles, _graph(mapped, roles))


def _distances(mapped: MappedCase, roles: Roles, graph: _Graph) -> np.ndarray:
    pep = mapped.peptide
    out = np.full((len(roles.closures), len(pep.residues)), np.nan)
    if not pep.residues or not roles.closures:
        return out
    n_nodes = len(graph.keys)
    neighbours: list[set[int]] = [set() for _ in range(n_nodes)]
    # Backbone: the peptide nodes are sorted by chain and then (seq, ins), so two list
    # neighbours of one chain are consecutive positions of that chain. No test on the
    # numbers: a numbering gap does not cut the chain.
    for i in range(1, graph.n_peptide):
        if graph.chains[i - 1] == graph.chains[i]:
            neighbours[i].add(i - 1)
            neighbours[i - 1].add(i)
    for ends in graph.ends:
        if ends is not None and ends[0] != ends[1]:
            neighbours[ends[0]].add(ends[1])
            neighbours[ends[1]].add(ends[0])

    # Column of ``out`` -> node. A mapped peptide residue always has a node (see ``_graph``).
    node_of_row = [graph.node_of_position[_position(key)] for key in pep.residues]
    for c, ends in enumerate(graph.ends):
        if ends is None:
            continue
        dist = [-1] * n_nodes
        queue: deque[int] = deque()
        for e in sorted(set(ends)):
            dist[e] = 0
            queue.append(e)
        while queue:  # breadth-first search: every edge has length one
            u = queue.popleft()
            for v in neighbours[u]:
                if dist[v] < 0:
                    dist[v] = dist[u] + 1
                    queue.append(v)
        for row, node in enumerate(node_of_row):
            if dist[node] >= 0:
                out[c, row] = dist[node]
    return out


def closure_graph_distances(mapped: MappedCase, roles: Roles) -> np.ndarray:
    """``(n_closures, n_pep_res)`` graph distance ``d(r, c)`` for the mapped peptide residues.

    Columns follow ``mapped.peptide.residues``. NaN where the closure is ignored or the
    residue has no path to it (see the module docstring).
    """
    return _distances(mapped, roles, _graph(mapped, roles))


def seq_dist_to_closure(mapped: MappedCase, roles: Roles) -> np.ndarray:
    """``(n_pep_res,)`` graph distance to the nearest declared closure: the minimum over closures of ``d(r, c)``.

    NaN for every residue when no closure is declared, and for a residue that no closure can reach.
    """
    return closure_features(mapped, roles)[0]


def closure_features(mapped: MappedCase, roles: Roles) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per mapped peptide residue: ``(seq_dist_to_closure, closure_len_median_A, closure_len_range_A)``.

    The two length features are taken from the residue's nearest closure (ties: the first
    declared one), as the median and the range (max - min) of that closure's length over
    the poses. They are NaN when one of the closure atoms is not mapped in every pose,
    even though the graph distance is known: this holds for a peptide end residue and for
    a linker component alike. The nearest closure is chosen by graph distance alone, so a
    residue whose nearest closure has no length gets NaN lengths; it does not fall back to
    a farther closure that happens to be measurable.
    """
    n = len(mapped.peptide.residues)
    nan = np.full(n, np.nan)
    if not roles.closures or n == 0:
        return nan.copy(), nan.copy(), nan.copy()
    graph = _graph(mapped, roles)
    distances = _distances(mapped, roles, graph)  # (n_closures, n)
    lengths = _lengths(mapped, roles, graph)  # (n_closures, n_poses)
    usable = ~np.isnan(distances)
    if not usable.any():
        return nan.copy(), nan.copy(), nan.copy()
    filled = np.where(usable, distances, np.inf)
    nearest = np.argmin(filled, axis=0)  # first minimum, so ties go to the first declared closure
    reachable = usable.any(axis=0)
    seq_dist = np.where(reachable, filled[nearest, np.arange(n)], np.nan)
    measured = ~np.isnan(lengths).any(axis=1)
    medians = np.array(
        [np.median(row) if ok else np.nan for row, ok in zip(lengths, measured, strict=True)]
    )
    ranges = np.array(
        [row.max() - row.min() if ok else np.nan for row, ok in zip(lengths, measured, strict=True)]
    )
    return (
        seq_dist,
        np.where(reachable, medians[nearest], np.nan),
        np.where(reachable, ranges[nearest], np.nan),
    )
