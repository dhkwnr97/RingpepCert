"""Chain roles and ring closures from the covalent links a pose declares.

Everything here works on the chain table and on ``Pose.links`` (the ``_struct_conn``
records). Coordinates are never used: a bond is a bond only because the file says so.

Terms used in this module
-------------------------
ordinary link
    A link inside one polymer chain between residues ``i`` and ``i + 1`` whose atoms are
    ``C`` of residue ``i`` and ``N`` of residue ``i + 1``. It is the normal peptide bond
    (Protenix lists it whenever a non-standard residue is involved). Ordinary links are
    ignored everywhere, because the backbone of a polymer chain is already implied by
    the residue order. The direction matters: ``N`` of residue 1 with ``C`` of residue 2
    in a two-residue chain is a head-to-tail closure, not an ordinary link.
non-ordinary link
    Any other link between two different residues. Repeated records of the same atom
    pair count once; a link inside one residue is dropped.
peptide system
    The peptide chains plus every non-polymer chain that can be reached from them
    through links without passing through another polymer chain (linkers, caps,
    residues written as separate components). Chains declared as receptor are excluded.

Assumptions (true for Protenix output, stated because the code depends on them):
residues of a polymer chain are numbered by ``label_seq_id`` in sequence order, a
polymer chain is one unbroken backbone, and its first residue has number 1.

A residue is addressed by ``(chain, number, insertion code)``. Protenix output has no
insertion codes; a file numbered by its authors can have residues 5 and 5A, which are
two residues here. ``AtomRef.ins`` None means the residue without a code.
"""

from __future__ import annotations

from collections import deque

from ..contracts import AtomRef, ChainInfo, Closure, ClosureKind, Roles
from ..errors import RingpepCertError

# ==== USER DECISION POINT: when may the tool guess chain roles without asking? ====
# These three values and the function below are the whole policy. ``infer_roles`` proposes
# a split with fixed rules and then asks ``accept_inferred_roles``; a refusal means the
# user is asked for the chain ids instead.
#
# Open for the project owner (review finding io-2): the link rule used to accept every
# split of at most MAX_PEPTIDE_RESIDUES. It now also requires the linked group to be no
# longer than the shortest chain it would call receptor. To go back, make the
# ``from_links`` branch of ``accept_inferred_roles`` return True.
MAX_PEPTIDE_RESIDUES = 60  # PRETZEL DEV peptides have at most 49 polymer residues
MIN_RECEPTOR_TO_PEPTIDE_RATIO = 2.0  # used by the length rule only
INCLUDE_ATTACHED_COMPONENTS = False  # linker/cap chains become peptide rows when True


def accept_inferred_roles(
    peptide_residues: int, receptor_lengths: list[int], *, from_links: bool
) -> bool:
    """Decide whether an inferred peptide/receptor split may be used without asking the user.

    ``peptide_residues`` is the number of polymer residues of the peptide candidate(s);
    ``receptor_lengths`` holds the residue count of every receptor candidate chain;
    ``from_links`` is True when the split came from declared links (rule 1 of
    ``infer_roles``) and False when it came from chain lengths only (rule 2).

    Default policy, boundaries included:

    * refuse when there is no peptide residue or no receptor chain;
    * refuse when ``peptide_residues > MAX_PEPTIDE_RESIDUES`` (60 is accepted, 61 is not);
    * for the link rule require ``peptide_residues <= min(receptor_lengths)``: the linked
      group may not be longer than any chain it would call receptor. Equal length is
      accepted, because the links break the tie (20 against 20 is accepted, 21 against 20
      is not). Reason: a declared link marks the chain that carries it, and that chain is
      not always the cyclic peptide. A receptor with a declared disulfide, a covalent
      ligand or a glycan carries links too; when the peptide itself declares none, rule 1
      names that receptor as the peptide. A "peptide" longer than its "receptor" is the
      sign of this mix-up, and asking costs one question;
    * for the length rule require every receptor chain to have at least
      ``MIN_RECEPTOR_TO_PEPTIDE_RATIO * peptide_residues`` residues (exactly twice the
      peptide length is accepted). Chain length alone is weaker evidence than a declared
      link, so the length rule gets the wider margin.

    What the link rule still accepts wrongly: a receptor chain that carries a declared
    link, is at most 60 residues long and is not longer than any other polymer chain,
    next to a peptide that declares no link. No length test can tell that case from a
    cyclic peptide; only the user can.
    """
    if peptide_residues < 1 or not receptor_lengths:
        return False
    if peptide_residues > MAX_PEPTIDE_RESIDUES:
        return False
    if from_links:
        return peptide_residues <= min(receptor_lengths)
    return all(
        length >= MIN_RECEPTOR_TO_PEPTIDE_RATIO * peptide_residues for length in receptor_lengths
    )


# ==== end of decision point ====

Link = tuple[AtomRef, AtomRef]
_Residue = tuple[str, int, str]  # (chain id, sequence number, insertion code or "")

POLYMER = "polymer"
NON_POLYMER = "non_polymer"


def _kinds(chains: list[ChainInfo]) -> dict[str, str]:
    return {chain.chain_id: chain.kind for chain in chains}


def _residue(ref: AtomRef) -> _Residue:
    """Residue a link end belongs to. ``ins`` None (not stated) is the residue without a code."""
    return (ref.chain, ref.seq, (ref.ins or "").strip())


def _in_chain_order(a: AtomRef, b: AtomRef) -> tuple[AtomRef, AtomRef]:
    """The two ends ordered by ``(number, insertion code)``; "" sorts before any code."""
    return (a, b) if _residue(a)[1:] <= _residue(b)[1:] else (b, a)


def _is_ordinary(a: AtomRef, b: AtomRef, kinds: dict[str, str]) -> bool:
    """True for the C(i)-N(i+1) bond of two neighbouring residues in one polymer chain.

    Neighbouring is judged from the addresses, since this module has no residue list:
    the numbers differ by one, or the number is the same and the insertion codes differ
    (5 and 5A). ``C`` must be on the earlier residue and ``N`` on the later one.
    """
    if a.chain != b.chain or kinds.get(a.chain) != POLYMER or _residue(a) == _residue(b):
        return False
    low, high = _in_chain_order(a, b)
    return high.seq - low.seq <= 1 and low.atom == "C" and high.atom == "N"


def _non_ordinary(links: list[Link], kinds: dict[str, str]) -> list[Link]:
    """Links that are not ordinary, in file order, each atom pair once.

    Dropped: links to a chain that is not in the chain table, links inside one residue
    (they connect nothing at residue level) and exact repeats of an atom pair in either
    orientation (a repeated cap record must not look like a second, ring-forming bond).
    """
    seen: set[frozenset[tuple[str, int, str, str]]] = set()
    kept: list[Link] = []
    for a, b in links:
        if a.chain not in kinds or b.chain not in kinds:
            continue
        if _residue(a) == _residue(b):
            continue
        if _is_ordinary(a, b, kinds):
            continue
        pair = frozenset({(*_residue(a), a.atom), (*_residue(b), b.atom)})
        if pair in seen:
            continue
        seen.add(pair)
        kept.append((a, b))
    return kept


def _chain_neighbours(links: list[Link]) -> dict[str, set[str]]:
    """Chain-level graph: two chains are neighbours when a link joins them."""
    graph: dict[str, set[str]] = {}
    for a, b in links:
        if a.chain != b.chain:
            graph.setdefault(a.chain, set()).add(b.chain)
            graph.setdefault(b.chain, set()).add(a.chain)
    return graph


def _peptide_system(links: list[Link], roles: Roles, kinds: dict[str, str]) -> set[str]:
    """Peptide chains plus the non-polymer chains attached to them, directly or through each other.

    Breadth-first search over the chain graph that starts at the peptide chains and only
    steps onto non-polymer chains that are not declared as receptor. A polymer chain is
    never entered, so a peptide bonded to its receptor does not pull the receptor, or
    anything attached to the receptor (a glycan, for example), into the peptide.
    """
    graph = _chain_neighbours(links)
    receptor = set(roles.receptor_chains)
    system = {chain for chain in roles.peptide_chains if chain in kinds}
    queue = deque(system)
    while queue:
        chain = queue.popleft()
        for other in graph.get(chain, ()):
            if other in system or other in receptor or kinds.get(other) != NON_POLYMER:
                continue
            system.add(other)
            queue.append(other)
    return system


def check_roles(roles: Roles, chains: list[ChainInfo]) -> None:
    """Raise ``roles_invalid`` when a declared chain id is not in the pose."""
    present = [chain.chain_id for chain in chains]
    missing = [c for c in [*roles.peptide_chains, *roles.receptor_chains] if c not in present]
    if missing:
        raise RingpepCertError(
            "roles_invalid",
            f"chain id(s) not found in the pose: {', '.join(missing)}",
            hint="Use chain ids that exist in the pose (case-sensitive): "
            f"{', '.join(present) or '(none)'}.",
        )


def attached_components(links: list[Link], roles: Roles, chains: list[ChainInfo]) -> list[str]:
    """Non-polymer chains covalently attached to the peptide that are not peptide chains themselves.

    These are linkers, caps and residues written as separate components. Attachment is
    transitive through other non-polymer chains (see ``_peptide_system``). The result is
    in chain-table order.
    """
    kinds = _kinds(chains)
    system = _peptide_system(_non_ordinary(links, kinds), roles, kinds)
    declared = set(roles.peptide_chains)
    return [c.chain_id for c in chains if c.chain_id in system and c.chain_id not in declared]


def _joined_without(
    adjacency: dict[_Residue, list[tuple[_Residue, int]]],
    start: _Residue,
    goal: _Residue,
    skip: int,
) -> bool:
    """True when ``goal`` can be reached from ``start`` without using edge number ``skip``."""
    seen = {start}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        if node == goal:
            return True
        for other, edge in adjacency.get(node, ()):
            if edge != skip and other not in seen:
                seen.add(other)
                queue.append(other)
    return False


def _closure_kind(
    a: AtomRef, b: AtomRef, kinds: dict[str, str], lengths: dict[str, int]
) -> ClosureKind:
    """Name a closure from atom names and chain kinds; ``conn_type_id`` is not used.

    Protenix writes every bond as ``covale``, so the file's own type cannot tell a
    disulfide from an amide. Tested in this order:

    1. both atoms are named ``SG``                                   -> ``disulfide``
    2. one polymer chain, ``N`` of residue 1 with ``C`` of residue n -> ``head_to_tail``
       (n = number of residues of the chain, n >= 2)
    3. a non-polymer chain takes part                                -> ``linker``
    4. anything else (side-chain bridge, bond between two segments)  -> ``other``
    """
    if a.atom == "SG" and b.atom == "SG":
        return "disulfide"
    if a.chain == b.chain and kinds.get(a.chain) == POLYMER:
        low, high = _in_chain_order(a, b)
        last = lengths.get(a.chain, 0)
        if low.seq == 1 and high.seq == last and last >= 2 and low.atom == "N" and high.atom == "C":
            return "head_to_tail"
    if kinds.get(a.chain) == NON_POLYMER or kinds.get(b.chain) == NON_POLYMER:
        return "linker"
    return "other"


def closures_from_links(links: list[Link], roles: Roles, chains: list[ChainInfo]) -> list[Closure]:
    """The declared links that close a ring of the peptide, in file order.

    Definition. Let G be the residue graph of the peptide system: one node per residue,
    an edge between neighbouring residues of each polymer chain (the backbone), and one
    edge per non-ordinary link whose two residues both belong to the system. Parallel
    edges are kept. A link is a closure iff its edge lies on a cycle of G, which is the
    same as: its two residues are still connected after that one edge is removed (the
    edge is not a bridge). A C-terminal cap hangs on a single bond, so removing the bond
    disconnects it: not a closure. A disulfide between residues 2 and 10 leaves the
    backbone path 2..10 in place: a closure.

    Reduced graph. Only residues that are an end of some link are made nodes, and the
    backbone of a chain is represented by edges between link ends that follow each other
    in sequence order. This gives the same answer as G: every residue left out has only
    its two backbone edges, so any path through it runs along the whole backbone stretch
    between two link ends, which the reduced graph keeps as one edge; stretches before
    the first and after the last link end are dead ends and lie on no cycle.

    Non-polymer chains get no implied backbone edges; their residues are connected only
    by declared links.

    Residues are told apart by ``(chain, number, insertion code)``, so 5 and 5A of an
    author-numbered file are two nodes and a bond between them is not "inside one
    residue". The link ends of a chain are joined in ``(number, insertion code)`` order.
    That order only makes the result reproducible; it cannot change it. Proof: the
    backbone edges of a chain form a tree T over its link ends whatever the order, and
    no link edge e belongs to T. Contracting T to one node keeps, for every e, whether its
    two ends are connected without e (T is connected and e is not in it). After the
    contraction the order is gone, so the set of closures is the same for every order.

    Hand-checked cases: head-to-tail 16-mer (link 1-16 parallel to the backbone edge
    1-16 -> closure); three cysteines bound to one linker residue (each link has a detour
    through another cysteine and the backbone -> three closures); cap on the last residue
    (bridge -> none); N(1)-C(2) of a two-residue chain (parallel to the backbone edge ->
    closure). Cost is one graph search per link, which is small for the tens of links a
    pose declares.
    """
    kinds = _kinds(chains)
    lengths = {chain.chain_id: chain.n_residues for chain in chains}
    candidates = _non_ordinary(links, kinds)
    system = _peptide_system(candidates, roles, kinds)
    inside = [(a, b) for a, b in candidates if a.chain in system and b.chain in system]
    if not inside:
        return []

    edges: list[tuple[_Residue, _Residue]] = [(_residue(a), _residue(b)) for a, b in inside]
    link_ends: dict[str, set[_Residue]] = {}
    for a, b in inside:
        for end in (a, b):
            if kinds.get(end.chain) == POLYMER:
                link_ends.setdefault(end.chain, set()).add(_residue(end))
    for ends in link_ends.values():
        ordered = sorted(ends)  # one chain per set, so this is (number, insertion code) order
        edges.extend(zip(ordered, ordered[1:], strict=False))

    adjacency: dict[_Residue, list[tuple[_Residue, int]]] = {}
    for number, (u, v) in enumerate(edges):
        adjacency.setdefault(u, []).append((v, number))
        adjacency.setdefault(v, []).append((u, number))

    closures: list[Closure] = []
    for number, (a, b) in enumerate(inside):
        u, v = edges[number]
        if _joined_without(adjacency, u, v, number):
            closures.append(Closure(kind=_closure_kind(a, b, kinds, lengths), atom_a=a, atom_b=b))
    return closures


def _components(chain_ids: list[str], links: list[Link]) -> dict[str, int]:
    """Connected components of the chain graph: chain id -> component number."""
    graph = _chain_neighbours(links)
    component: dict[str, int] = {}
    for number, start in enumerate(chain_ids):
        if start in component:
            continue
        component[start] = number
        queue = deque([start])
        while queue:
            chain = queue.popleft()
            for other in graph.get(chain, ()):
                if other not in component:
                    component[other] = number
                    queue.append(other)
    return component


def infer_roles(chains: list[ChainInfo], links: list[Link]) -> Roles | None:
    """Propose peptide and receptor chains (``source="inferred"``), or ``None`` to ask the user.

    Rule 1, declared links. A polymer chain is a ring chain when it takes part in a
    non-ordinary link. The peptide candidates are the polymer chains of the connected
    component of the chain graph (edges = non-ordinary links between chains) that holds
    the ring chains; every other polymer chain is a receptor candidate.
    Reason: a cyclic peptide is the molecule that carries the cyclising bonds, and its
    segments, linkers and caps are tied to each other by declared links.
    If the ring chains fall into two or more components the result is ``None``.
    Reason: then links do not single out one molecule (two cyclic peptides, or a
    receptor with its own declared disulfides or glycans).
    "Takes part in a link" is weaker than "is cyclic": a receptor with a declared
    disulfide or a covalently bound ligand is a ring chain by this rule, and when the
    peptide declares no link it is the only one. ``accept_inferred_roles`` therefore
    refuses a linked group that is longer than a chain it would call receptor.

    Rule 2, chain length, used only when there is no ring chain. The single shortest
    polymer chain is the peptide candidate, the other polymer chains are receptor
    candidates; a tie for shortest gives ``None``.
    Reason: without declared links the only signal left is that the peptide is much
    smaller than its receptor, which is weak, so the policy asks for a margin.

    Both rules: ``None`` when there are fewer than two polymer chains or no receptor
    candidate is left (for example a peptide covalently bound to its only receptor
    chain), and ``None`` when ``accept_inferred_roles`` refuses the split.
    Reason: a wrong guess silently analyses the wrong interface; asking costs one question.

    Non-polymer chains are never receptor chains. Those attached to the peptide are
    added to ``peptide_chains`` only when ``INCLUDE_ATTACHED_COMPONENTS`` is True.
    Reason: a linker has no position in the peptide sequence; whether it gets rows in
    the contact table is a decision of the project owner (see the decision block above).

    ``closures`` is left empty; the caller fills it with ``closures_from_links``.
    """
    kinds = _kinds(chains)
    lengths = {chain.chain_id: chain.n_residues for chain in chains}
    polymers = [chain.chain_id for chain in chains if chain.kind == POLYMER]
    if len(polymers) < 2:
        return None

    candidates = _non_ordinary(links, kinds)
    linked = {end.chain for link in candidates for end in link}
    ring_chains = [chain for chain in polymers if chain in linked]

    attached: list[str] = []
    if ring_chains:
        component = _components([chain.chain_id for chain in chains], candidates)
        groups = {component[chain] for chain in ring_chains}
        if len(groups) != 1:
            return None
        group = next(iter(groups))
        peptide = [chain for chain in polymers if component[chain] == group]
        attached = [
            chain.chain_id
            for chain in chains
            if chain.kind != POLYMER and component[chain.chain_id] == group
        ]
        from_links = True
    else:
        shortest = min(lengths[chain] for chain in polymers)
        tied = [chain for chain in polymers if lengths[chain] == shortest]
        if len(tied) != 1:
            return None
        peptide = tied
        from_links = False

    receptor = [chain for chain in polymers if chain not in peptide]
    if not receptor:
        return None
    peptide_residues = sum(lengths[chain] for chain in peptide)
    if not accept_inferred_roles(
        peptide_residues, [lengths[chain] for chain in receptor], from_links=from_links
    ):
        return None
    peptide_chains = [*peptide, *attached] if INCLUDE_ATTACHED_COMPONENTS else peptide
    return Roles(peptide_chains=peptide_chains, receptor_chains=receptor, source="inferred")
