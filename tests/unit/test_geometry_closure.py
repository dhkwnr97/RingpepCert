"""geometry/closure.py: features of the declared ring closures.

Definitions under test. The covalent residue graph ``G`` has one node per residue position
``(chain, seq, ins)`` of the peptide chains and of the linker chains a closure names, taken
over the union of the residues of all poses (mapped in every pose or not). Its edges are

* backbone: two positions that are consecutive when the positions of one peptide chain are
  put in ``(seq, ins)`` order (a gap in the numbering does not cut the chain), and
* closure: the two positions of every declared closure.

For closure ``c`` with end residues ``(a, b)``::

    g_c(r)              = min(graph distance r..a, graph distance r..b)
    seq_dist_to_closure = min over c of g_c(r)
    closure length      = distance between the two declared atoms, one value per pose

A residue takes the length median and range (over the five poses) of its nearest closure
(ties: the first declared one). Nothing is inferred from proximity: without a declared
closure every value is NaN.

``G`` is a function of a set of residues (a union over poses) and of the roles, and the two
length features are functions of the multiset of the five lengths, so no feature may depend
on the order of the poses or on which pose lacks a residue.
"""

from __future__ import annotations

from itertools import permutations
from pathlib import Path

import numpy as np
import pytest

from ringpepcert.contracts import AtomRef, ChainInfo, Closure, Roles
from ringpepcert.geometry import build_mapped_case, featurize
from ringpepcert.geometry.closure import (
    closure_features,
    closure_graph_distances,
    closure_lengths,
    seq_dist_to_closure,
)
from ringpepcert.geometry.mapping import unmapped_components
from ringpepcert.types import Pose, ResidueKey

Seq = int | tuple[int, str]  # residue number, or (number, insertion code)
Atom = tuple[str, Seq, str, str, tuple[float, float, float]]

# Head-to-tail bond length (N of residue 1 to C of residue 8) in poses 0..4.
# Sorted: 1.0, 1.5, 2.0, 2.5, 3.0 -> median 2.0, range 2.0.
RING_BOND = [2.5, 1.0, 3.0, 1.5, 2.0]


def _key(chain: str, seq: Seq, comp: str) -> ResidueKey:
    number, ins = seq if isinstance(seq, tuple) else (seq, "")
    return ResidueKey(chain, number, ins, comp)


def _pose(
    sample: int,
    atoms: list[Atom],
    ranking_score: float | None = None,
    links: list[tuple[AtomRef, AtomRef]] | None = None,
) -> Pose:
    """Build a ``types.Pose`` from ``(chain, seq, comp, atom name, xyz)`` records in file order."""
    residues: list[ResidueKey] = []
    position: dict[ResidueKey, int] = {}
    res_index: list[int] = []
    for chain, seq, comp, _name, _xyz in atoms:
        key = _key(chain, seq, comp)
        if key not in position:
            position[key] = len(residues)
            residues.append(key)
        res_index.append(position[key])
    return Pose(
        sample=sample,
        path=Path(f"pose_{sample}.cif"),
        residues=residues,
        res_index=np.asarray(res_index, dtype=np.int32),
        atom_names=[a[3] for a in atoms],
        elements=[a[3][0] for a in atoms],
        coords=np.asarray([a[4] for a in atoms], dtype=np.float64).reshape(-1, 3),
        chain_kinds={key.chain: "polymer" for key in residues},
        ranking_score=ranking_score,
        links=links or [],
    )


def _ring_poses() -> list[Pose]:
    """Eight peptide residues (N, CA, C on the x axis) and one receptor residue next to each.

    Residue ``i`` has N at ``x = 3i``, CA at ``3i + 1`` and C at ``3i + 2``, except that
    the C of residue 8 is put ``RING_BOND[pose]`` from the N of residue 1. Receptor residue
    ``i`` sits 4 A above the CA of peptide residue ``i``, so every peptide residue is in a
    candidate pair. All coordinates are dyadic, hence exact.
    """
    poses = []
    for p in range(5):
        atoms: list[Atom] = []
        for i in range(1, 9):
            x = 3.0 * i
            c_x = 3.0 + RING_BOND[p] if i == 8 else x + 2.0
            atoms += [
                ("P", i, "ALA", "N", (x, 0.0, 0.0)),
                ("P", i, "ALA", "CA", (x + 1.0, 0.0, 0.0)),
                ("P", i, "ALA", "C", (c_x, 0.0, 0.0)),
            ]
        atoms += [("R", i, "GLY", "CA", (3.0 * i + 1.0, 4.0, 0.0)) for i in range(1, 9)]
        poses.append(_pose(p, atoms))
    return poses


def _closure(kind: str, a: tuple[str, int, str], b: tuple[str, int, str]) -> Closure:
    return Closure(
        kind=kind,
        atom_a=AtomRef(chain=a[0], seq=a[1], atom=a[2]),
        atom_b=AtomRef(chain=b[0], seq=b[1], atom=b[2]),
    )


HEAD_TO_TAIL = _closure("head_to_tail", ("P", 1, "N"), ("P", 8, "C"))


def _roles(*closures: Closure, peptide: tuple[str, ...] = ("P",)) -> Roles:
    return Roles(peptide_chains=list(peptide), receptor_chains=["R"], closures=list(closures))


def _feature_by_peptide_residue(roles: Roles, name: str) -> dict[str, float]:
    table = featurize(build_mapped_case(_ring_poses(), roles), roles, c_star_A=4.5)
    values: dict[str, set[float]] = {}
    for pep_id, value in zip(table.peptide_ids, table.features[name].tolist(), strict=True):
        values.setdefault(pep_id, set()).add(value)
    assert all(len(v) == 1 for v in values.values())  # a peptide-residue property
    return {pep_id: v.pop() for pep_id, v in values.items()}


def test_head_to_tail_ring_of_eight_graph_distance() -> None:
    roles = _roles(HEAD_TO_TAIL)
    mapped = build_mapped_case(_ring_poses(), roles)
    expected = [float(min(i - 1, 8 - i)) for i in range(1, 9)]
    assert expected == [0.0, 1.0, 2.0, 3.0, 3.0, 2.0, 1.0, 0.0]

    assert closure_graph_distances(mapped, roles).tolist() == [expected]
    assert seq_dist_to_closure(mapped, roles).tolist() == expected
    by_residue = _feature_by_peptide_residue(roles, "seq_dist_to_closure")
    assert by_residue == {f"P:{i}:ALA": expected[i - 1] for i in range(1, 9)}


def test_closure_length_median_and_range_over_poses() -> None:
    roles = _roles(HEAD_TO_TAIL)
    mapped = build_mapped_case(_ring_poses(), roles)

    assert closure_lengths(mapped, roles).tolist() == [RING_BOND]
    _dist, median, spread = closure_features(mapped, roles)
    assert median.tolist() == [2.0] * 8
    assert spread.tolist() == [2.0] * 8
    assert set(_feature_by_peptide_residue(roles, "closure_len_median_A").values()) == {2.0}
    assert set(_feature_by_peptide_residue(roles, "closure_len_range_A").values()) == {2.0}


def test_each_residue_takes_its_nearest_closure() -> None:
    # Second closure between residues 2 and 5 (CA-CA, 9 A in every pose). Graph edges:
    # the chain 1-2-...-8, plus 1-8 and 2-5.
    #   g_A (ends 1, 8): 0 1 2 3 2 2 1 0   (residue 5 is reached through the 2-5 edge)
    #   g_B (ends 2, 5): 1 0 1 1 0 1 2 2   (residue 8 is reached through the 1-8 edge)
    # Nearest closure:   A B B B B B A A   -> distance 0 0 1 1 0 1 1 0
    bridge = _closure("other", ("P", 2, "CA"), ("P", 5, "CA"))
    roles = _roles(HEAD_TO_TAIL, bridge)
    mapped = build_mapped_case(_ring_poses(), roles)

    assert closure_graph_distances(mapped, roles).tolist() == [
        [0.0, 1.0, 2.0, 3.0, 2.0, 2.0, 1.0, 0.0],
        [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 2.0, 2.0],
    ]
    assert closure_lengths(mapped, roles).tolist() == [RING_BOND, [9.0] * 5]
    dist, median, spread = closure_features(mapped, roles)
    assert dist.tolist() == [0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 0.0]
    assert median.tolist() == [2.0, 9.0, 9.0, 9.0, 9.0, 9.0, 2.0, 2.0]
    assert spread.tolist() == [2.0, 0.0, 0.0, 0.0, 0.0, 0.0, 2.0, 2.0]


def test_no_declared_closure_gives_nan_features() -> None:
    roles = _roles()
    mapped = build_mapped_case(_ring_poses(), roles)
    assert closure_lengths(mapped, roles).shape == (0, 5)
    assert np.isnan(seq_dist_to_closure(mapped, roles)).all()
    for values in closure_features(mapped, roles):
        assert values.shape == (8,)
        assert np.isnan(values).all()
    # The N of residue 1 and the C of residue 8 are 1 A apart in pose 1, yet no bond is assumed.
    table = featurize(mapped, roles, c_star_A=4.5)
    assert len(table) > 0
    for name in ("seq_dist_to_closure", "closure_len_median_A", "closure_len_range_A"):
        assert np.isnan(table.features[name]).all(), name


def test_closure_that_cannot_be_located_gives_nan() -> None:
    # One end on a chain that is not part of the peptide role (a linker the user left out).
    outside = _closure("linker", ("P", 1, "N"), ("L", 1, "C1"))
    roles = _roles(outside)
    mapped = build_mapped_case(_ring_poses(), roles)
    assert np.isnan(closure_lengths(mapped, roles)).all()
    assert all(np.isnan(v).all() for v in closure_features(mapped, roles))

    # Residues found, atom name not: the ring position is known, the bond length is not.
    wrong_atom = _closure("head_to_tail", ("P", 1, "N"), ("P", 8, "OXT"))
    roles = _roles(wrong_atom)
    dist, median, spread = closure_features(mapped, roles)
    assert dist.tolist() == [0.0, 1.0, 2.0, 3.0, 3.0, 2.0, 1.0, 0.0]
    assert np.isnan(median).all()
    assert np.isnan(spread).all()

    # A component name that contradicts the pose is not matched.
    wrong_comp = Closure(
        kind="head_to_tail",
        atom_a=AtomRef(chain="P", seq=1, atom="N", comp="GLY"),
        atom_b=AtomRef(chain="P", seq=8, atom="C", comp="ALA"),
    )
    assert np.isnan(seq_dist_to_closure(mapped, _roles(wrong_comp))).all()


def test_chains_are_not_joined_without_a_declared_bond() -> None:
    # Peptide role made of chains H (three residues, closed 1-3) and I (two residues) with
    # no declared bond between them: I is unreachable from the closure, so NaN, although
    # H:3 and I:1 are neighbours in the residue list.
    atoms: list[Atom] = [("H", i, "ALA", "CA", (float(i), 0.0, 0.0)) for i in (1, 2, 3)]
    atoms += [("I", i, "ALA", "CA", (float(i), 2.0, 0.0)) for i in (1, 2)]
    atoms += [("R", 1, "GLY", "CA", (2.0, 5.0, 0.0))]
    closure = _closure("other", ("H", 1, "CA"), ("H", 3, "CA"))
    roles = _roles(closure, peptide=("H", "I"))
    mapped = build_mapped_case([_pose(p, atoms) for p in range(5)], roles)

    dist, median, spread = closure_features(mapped, roles)
    assert dist[:3].tolist() == [0.0, 1.0, 0.0]
    assert np.isnan(dist[3:]).all()
    assert median[:3].tolist() == [2.0] * 3
    assert spread[:3].tolist() == [0.0] * 3
    assert np.isnan(median[3:]).all()
    assert np.isnan(spread[3:]).all()


def _linear_peptide(p: int, *, skip: tuple[int, int] | None = None) -> list[Atom]:
    """Eight peptide residues with one CA each at ``x = 3i + 1`` and a receptor residue 4 A above each.

    ``skip = (pose, residue)`` leaves one residue out of one pose.
    """
    atoms: list[Atom] = [
        ("P", i, "ALA", "CA", (3.0 * i + 1.0, 0.0, 0.0)) for i in range(1, 9) if skip != (p, i)
    ]
    atoms += [("R", i, "GLY", "CA", (3.0 * i + 1.0, 4.0, 0.0)) for i in range(1, 9)]
    return atoms


@pytest.mark.regression
def test_regression_staple_through_a_linker_chain_has_closure_features() -> None:
    # A staple: residues 1 and 5 are both bonded to a one-residue linker chain L that is not
    # a peptide chain. Before the fix every closure feature was NaN, because the closure
    # ends were looked up among the peptide residues only.
    # Graph: chain 1-2-...-8 plus the edges 1-L and 5-L.
    #   closure A (ends 1, L): 0 1 2 2 1 2 3 4   (4 and 5 are reached through L)
    #   closure B (ends 5, L): 1 2 2 1 0 1 2 3   (1 is reached through L)
    #   nearest:               A A A B B B B B   (residue 3 ties at 2 -> first declared, A)
    # Lengths: A = RING_BOND per pose (median 2.0, range 2.0); B = 1.0 in every pose.
    poses = []
    for p in range(5):
        atoms = _linear_peptide(p)
        atoms += [
            ("L", 1, "LNK", "C1", (4.0, RING_BOND[p], 0.0)),
            ("L", 1, "LNK", "C2", (16.0, -1.0, 0.0)),
        ]
        poses.append(_pose(p, atoms))
    a = _closure("linker", ("P", 1, "CA"), ("L", 1, "C1"))
    b = _closure("linker", ("P", 5, "CA"), ("L", 1, "C2"))
    roles = _roles(a, b)
    mapped = build_mapped_case(poses, roles)

    assert [key.id for key in mapped.components.residues] == ["L:1:LNK"]
    assert [key.chain for key in mapped.peptide.residues] == [
        "P"
    ] * 8  # the linker is not a peptide row
    assert closure_graph_distances(mapped, roles).tolist() == [
        [0.0, 1.0, 2.0, 2.0, 1.0, 2.0, 3.0, 4.0],
        [1.0, 2.0, 2.0, 1.0, 0.0, 1.0, 2.0, 3.0],
    ]
    assert closure_lengths(mapped, roles).tolist() == [RING_BOND, [1.0] * 5]
    dist, median, spread = closure_features(mapped, roles)
    assert dist.tolist() == [0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 2.0, 3.0]
    assert median.tolist() == [2.0, 2.0, 2.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    assert spread.tolist() == [2.0, 2.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    table = featurize(mapped, roles, c_star_A=4.5)
    assert not any(
        pid.startswith("L:") for pid in table.peptide_ids
    )  # no candidate pair for the linker


@pytest.mark.regression
@pytest.mark.parametrize("gap_pose", [0, 2])
def test_regression_unmapped_residue_keeps_its_place_in_the_ring(gap_pose: int) -> None:
    """A residue that one pose lacks is not a mapped row, but it stays a node of the graph.

    Ring of eight closed 1-8, residue 2 missing from one pose. Correct graph (cycle of
    eight): ``min(i - 1, 8 - i)`` for the rows 1, 3, 4, 5, 6, 7, 8 = 0 2 3 3 2 1 0.

    Why residue 2 and not residue 4: the two wrong graphs must give other numbers.

    * node 2 dropped and the chain cut at 1|3 (path 3-4-...-8, closure 1-8): residue 3 is
      five steps from residue 8 -> 0 5 4 3 2 1 0;
    * node 2 dropped and 1, 3 joined (cycle of seven): 0 1 2 3 2 1 0.

    With residue 4 removed all three graphs give 0 1 2 3 2 1 0, so that test could not fail.
    The gap is tried in pose 0 and in a later pose: the old node order was "first seen over
    the poses", which put a residue absent from pose 0 at the end of its chain.
    """
    poses = [_pose(p, _linear_peptide(p, skip=(gap_pose, 2))) for p in range(5)]
    roles = _roles(_closure("head_to_tail", ("P", 1, "CA"), ("P", 8, "CA")))
    mapped = build_mapped_case(poses, roles)

    assert [key.seq for key in mapped.peptide.residues] == [1, 3, 4, 5, 6, 7, 8]
    assert [key.seq for key in mapped.peptide_order] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert seq_dist_to_closure(mapped, roles).tolist() == [0.0, 2.0, 3.0, 3.0, 2.0, 1.0, 0.0]
    # Both closure atoms are mapped (CA of 1 at x = 4, CA of 8 at x = 25): length 21 in every pose.
    _dist, median, spread = closure_features(mapped, roles)
    assert median.tolist() == [21.0] * 7
    assert spread.tolist() == [0.0] * 7


def _chain_poses(chain: list[Seq], closing: Seq, skip: tuple[int, Seq] | None = None) -> list[Pose]:
    """Five poses of one peptide chain ``P`` whose residues are ``chain``, given in backbone order.

    The residue at backbone position ``j`` (1-based) has N at ``x = 3j``, CA at ``3j + 1``
    and C at ``3j + 2``, except that the C of the residue ``closing`` is put
    ``RING_BOND[pose]`` from the N of the first residue (``x = 3``). Receptor residue ``j``
    sits 4 A above the CA of position ``j``, so every peptide residue is in a candidate
    pair. ``skip = (pose, residue)`` leaves one peptide residue out of one pose.
    """
    poses = []
    for p in range(5):
        atoms: list[Atom] = []
        for j, seq in enumerate(chain, start=1):
            if skip == (p, seq):
                continue
            x = 3.0 * j
            c_x = 3.0 + RING_BOND[p] if seq == closing else x + 2.0
            atoms += [
                ("P", seq, "ALA", "N", (x, 0.0, 0.0)),
                ("P", seq, "ALA", "CA", (x + 1.0, 0.0, 0.0)),
                ("P", seq, "ALA", "C", (c_x, 0.0, 0.0)),
            ]
        atoms += [
            ("R", j, "GLY", "CA", (3.0 * j + 1.0, 4.0, 0.0)) for j in range(1, len(chain) + 1)
        ]
        poses.append(_pose(p, atoms))
    return poses


def _ref(seq: Seq, atom: str) -> AtomRef:
    """Atom of chain P with the insertion code stated (``""`` = stated: none)."""
    number, ins = seq if isinstance(seq, tuple) else (seq, "")
    return AtomRef(chain="P", seq=number, atom=atom, ins=ins)


# (chain in backbone order, residue whose C closes onto the N of the first residue,
#  residue missing from one pose, expected seq_dist_to_closure of the mapped rows)
GAP_CASES = {
    # Cycle 1-2-...-8-1: d(i) = min(i - 1, 8 - i); rows 1, 3, 4, 5, 6, 7, 8.
    "ring_of_eight": (list(range(1, 9)), 8, 2, [0.0, 2.0, 3.0, 3.0, 2.0, 1.0, 0.0]),
    # Path 1-...-8 plus the edge 1-3: d(1) = d(3) = 0, d(2) = 1, d(i) = i - 3 for i >= 3;
    # rows 1, 2, 3, 5, 6, 7, 8. The missing residue 4 carries the only way to the tail.
    "lariat": (list(range(1, 9)), 3, 4, [0.0, 1.0, 0.0, 2.0, 3.0, 4.0, 5.0]),
    # Positions j = 1..7 are residues 1, 2, 2A, 3, 4, 5, 6; cycle of seven closed between
    # j = 1 and j = 7: d(j) = min(j - 1, 7 - j) = 0 1 2 3 2 1 0; rows without 2A (j = 3).
    "insertion_code": (
        [1, 2, (2, "A"), 3, 4, 5, 6],
        6,
        (2, "A"),
        [0.0, 1.0, 3.0, 2.0, 1.0, 0.0],
    ),
}


@pytest.mark.regression
@pytest.mark.parametrize("gap_pose", [0, 2])
@pytest.mark.parametrize("case", sorted(GAP_CASES))
def test_regression_seq_dist_does_not_depend_on_which_pose_lacks_a_residue(
    case: str, gap_pose: int
) -> None:
    """All three closure features are the same for every order of the five poses.

    Claim. Let the poses be a list ``Q_0..Q_4`` and ``s`` any permutation. Then
    ``closure_features([Q_s(0)..Q_s(4)]) == closure_features([Q_0..Q_4])``.

    Argument. (1) The nodes of ``G`` are the union over poses of the residue positions of
    the peptide chains; a union does not depend on the order of its members. (2) The node
    order is a sort of that set by ``(chain, seq, ins)``, a total order, so it is the same
    list for every ``s``; backbone edges join list neighbours of one chain, closure edges
    join the positions the declared ends resolve to, so the edge set is the same. Hence
    every graph distance is the same. (3) The length of the closure in pose ``Q_p`` is a
    property of ``Q_p`` alone, so permuting the poses permutes the five lengths; their
    median and their range (max - min) are symmetric functions. (4) The rows are the mapped
    residues in file order, which all poses share.

    Expected values, by hand (``GAP_CASES`` holds the derivation of the distances). The
    closure joins the N of the first residue and the C of the closing residue, both mapped,
    with lengths ``RING_BOND`` = 2.5, 1.0, 3.0, 1.5, 2.0 -> sorted 1.0, 1.5, 2.0, 2.5, 3.0
    -> median 2.0, range 3.0 - 1.0 = 2.0, for every row because every row can reach the one
    closure.

    What failed before. The nodes were ordered by first appearance over ``poses[0]``,
    ``poses[1]``, ..., so a residue that pose 0 lacks came last in its chain and lost both
    backbone edges: ring_of_eight gave 0 5 4 3 2 1 0 and the lariat gave NaN for the tail.
    With the gap in pose 2 the old code was right, and a permutation that moves that pose to
    the front broke it. All 120 orders are tried, so each of the five poses is at the front
    24 times.
    """
    chain, closing, missing, expected = GAP_CASES[case]
    poses = _chain_poses(chain, closing, skip=(gap_pose, missing))
    roles = _roles(Closure(kind="other", atom_a=_ref(chain[0], "N"), atom_b=_ref(closing, "C")))
    rows = [_key("P", seq, "ALA") for seq in chain if seq != missing]
    order_of_nodes = [_key("P", seq, "ALA") for seq in chain]

    for order in permutations(range(5)):
        mapped = build_mapped_case([poses[i] for i in order], roles)
        assert mapped.peptide.residues == rows, order
        assert mapped.peptide_order == order_of_nodes, order
        assert [part.key for part in mapped.partial] == [_key("P", missing, "ALA")], order
        dist, median, spread = closure_features(mapped, roles)
        assert dist.tolist() == expected, order
        assert median.tolist() == [2.0] * len(rows), order
        assert spread.tolist() == [2.0] * len(rows), order
        assert closure_lengths(mapped, roles).tolist() == [[RING_BOND[i] for i in order]], order

    # The same numbers reach the pair table (one value per peptide residue, all its rows).
    table = featurize(build_mapped_case(poses, roles), roles, c_star_A=4.5)
    seen: dict[str, set[float]] = {}
    ok_rows = [i for i, status in enumerate(table.status) if status == "ok"]
    for i in ok_rows:
        seen.setdefault(table.peptide_ids[i], set()).add(
            float(table.features["seq_dist_to_closure"][i])
        )
    assert seen == {key.id: {value} for key, value in zip(rows, expected, strict=True)}


@pytest.mark.regression
@pytest.mark.parametrize("odd_pose", [0, 2])
def test_regression_two_components_at_one_position_are_one_node(odd_pose: int) -> None:
    """Poses that disagree about the component at one position do not lengthen the ring.

    Ring of eight closed 1-8; residue 2 is GLY in one pose and ALA in the four others, so
    neither ``P:2:ALA`` nor ``P:2:GLY`` is mapped. Position ``(P, 2)`` is one node:
    ``min(i - 1, 8 - i)`` for the rows 1, 3, ..., 8 = 0 2 3 3 2 1 0. Two nodes in a row
    (1 - 2:ALA - 2:GLY - 3 - ...) would make a cycle of nine: 0 3 4 3 2 1 0.
    """
    poses = []
    for p in range(5):
        atoms = _linear_peptide(p)
        if p == odd_pose:
            atoms = [("P", 2, "GLY", *a[3:]) if a[:2] == ("P", 2) else a for a in atoms]
        poses.append(_pose(p, atoms))
    roles = _roles(_closure("head_to_tail", ("P", 1, "CA"), ("P", 8, "CA")))
    mapped = build_mapped_case(poses, roles)

    assert [key.seq for key in mapped.peptide.residues] == [1, 3, 4, 5, 6, 7, 8]
    assert sorted(part.key.id for part in mapped.partial) == ["P:2:ALA", "P:2:GLY"]
    assert seq_dist_to_closure(mapped, roles).tolist() == [0.0, 2.0, 3.0, 3.0, 2.0, 1.0, 0.0]


def _staple_poses(linker_in_pose_3: str) -> list[Pose]:
    """The staple of the regression test above; pose 3 has the linker ``same`` / ``extra_atom`` / ``absent``."""
    poses = []
    for p in range(5):
        atoms = _linear_peptide(p)
        if not (p == 3 and linker_in_pose_3 == "absent"):
            atoms += [
                ("L", 1, "LNK", "C1", (4.0, RING_BOND[p], 0.0)),
                ("L", 1, "LNK", "C2", (16.0, -1.0, 0.0)),
            ]
        if p == 3 and linker_in_pose_3 == "extra_atom":
            atoms.append(("L", 1, "LNK", "C3", (10.0, -3.0, 0.0)))
        poses.append(_pose(p, atoms))
    return poses


STAPLE_A = _closure("linker", ("P", 1, "CA"), ("L", 1, "C1"))
STAPLE_B = _closure("linker", ("P", 5, "CA"), ("L", 1, "C2"))


@pytest.mark.regression
@pytest.mark.parametrize("linker_in_pose_3", ["extra_atom", "absent"])
def test_component_that_differs_in_one_pose_keeps_graph_distance_and_loses_length(
    linker_in_pose_3: str,
) -> None:
    """A linker that is not identical in every pose stays a node; only the lengths are lost.

    The bond to the linker is declared, so the graph is the one of the staple test above
    (chain 1-...-8 plus the edges 1-L and 5-L) whether or not the linker atoms line up:

        closure A (ends 1, L): 0 1 2 2 1 2 3 4
        closure B (ends 5, L): 1 2 2 1 0 1 2 3
        seq_dist_to_closure  : 0 1 2 1 0 1 2 3

    A length needs both atoms in every pose with the same atom set; the linker has none, so
    both lengths, and with them median and range, are NaN. Before the fix the linker was
    dropped from the graph as well and all three features were NaN without a trace.
    """
    roles = _roles(STAPLE_A, STAPLE_B)
    mapped = build_mapped_case(_staple_poses(linker_in_pose_3), roles)

    assert mapped.components is not None
    assert mapped.components.residues == []
    assert [key.id for key in mapped.component_order] == ["L:1:LNK"]
    assert [key.id for key in unmapped_components(mapped)] == ["L:1:LNK"]  # says why
    assert mapped.partial == []  # a linker never forms a candidate pair

    assert closure_graph_distances(mapped, roles).tolist() == [
        [0.0, 1.0, 2.0, 2.0, 1.0, 2.0, 3.0, 4.0],
        [1.0, 2.0, 2.0, 1.0, 0.0, 1.0, 2.0, 3.0],
    ]
    assert np.isnan(closure_lengths(mapped, roles)).all()
    dist, median, spread = closure_features(mapped, roles)
    assert dist.tolist() == [0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 2.0, 3.0]
    assert np.isnan(median).all()
    assert np.isnan(spread).all()

    # The normal case reports nothing.
    assert unmapped_components(build_mapped_case(_staple_poses("same"), roles)) == []


def test_nearest_closure_without_length_does_not_fall_back_to_a_farther_one() -> None:
    """The nearest closure is chosen by graph distance alone, then its length is read.

    Staple as above with an unmapped linker (closures A and B have no length), plus a
    third closure C between the CA of residues 7 and 8 (3 A in every pose). C is parallel
    to a backbone edge, so it changes no distance to A or B. Distances to C: 7 and 8 are 0,
    6 is 1, 5 is 2, 4 is 3, L is 3 (through 5), 1 is 4 (through L), 3 is 4, 2 is 5.

        A: 0 1 2 2 1 2 3 4
        B: 1 2 2 1 0 1 2 3
        C: 4 5 4 3 2 1 0 0
        nearest (ties -> first declared): A A A B B B C C  -> distance 0 1 2 1 0 1 0 0

    Residue 6 ties between B and C and takes B, the first declared, which has no length:
    NaN, not the 3 A of C. Only residues 7 and 8 report a length (median 3, range 0).
    """
    c = _closure("other", ("P", 7, "CA"), ("P", 8, "CA"))
    roles = _roles(STAPLE_A, STAPLE_B, c)
    mapped = build_mapped_case(_staple_poses("extra_atom"), roles)

    assert closure_graph_distances(mapped, roles)[2].tolist() == [
        4.0,
        5.0,
        4.0,
        3.0,
        2.0,
        1.0,
        0.0,
        0.0,
    ]
    dist, median, spread = closure_features(mapped, roles)
    assert dist.tolist() == [0.0, 1.0, 2.0, 1.0, 0.0, 1.0, 0.0, 0.0]
    assert np.isnan(median[:6]).all()
    assert np.isnan(spread[:6]).all()
    assert median[6:].tolist() == [3.0, 3.0]
    assert spread[6:].tolist() == [0.0, 0.0]


def test_segment_attached_only_by_a_bridge_link_has_no_closure_distance() -> None:
    """Pins what the closure features mean for a peptide written as several chains.

    ``G`` is built from ``Roles.closures`` only. Molecule: segment H (three residues, closed
    by a bond H:1 - H:3), one linker residue L, segment I (three residues); L is bonded to
    H:3 and to I:1. Those two bonds close no ring (removing either one disconnects the
    molecule), so they are links of the pose but not closures, and they are not in ``G``:

        H: 0 1 0        I: no path to the closure -> NaN (not a large number)

    The same atoms written as one chain 1..7 (H = 1..3, L = 4, I = 5..7) with the closure
    1-3 have a backbone through the linker: 0 1 0 1 2 3 4. The feature therefore depends on
    how the engine splits the molecule into chains; a fitted model must not use the three
    closure columns across differently segmented peptides (see ``geometry/closure.py``).
    If ``G`` is later built from all links of the peptide system, the first expectation
    changes to the second and this test must be changed with it.
    """
    xs = {("H", 1): 1.0, ("H", 2): 2.0, ("H", 3): 3.0, ("I", 1): 5.0, ("I", 2): 6.0, ("I", 3): 7.0}
    split: list[Atom] = [(chain, seq, "ALA", "CA", (x, 0.0, 0.0)) for (chain, seq), x in xs.items()]
    split += [("L", 1, "LNK", "C1", (4.0, 0.0, 0.0)), ("R", 1, "GLY", "CA", (4.0, 5.0, 0.0))]
    bridges = [
        (AtomRef(chain="H", seq=3, atom="CA"), AtomRef(chain="L", seq=1, atom="C1")),
        (AtomRef(chain="L", seq=1, atom="C1"), AtomRef(chain="I", seq=1, atom="CA")),
    ]
    roles = _roles(_closure("other", ("H", 1, "CA"), ("H", 3, "CA")), peptide=("H", "I"))
    mapped = build_mapped_case([_pose(p, split, links=bridges) for p in range(5)], roles)

    assert mapped.components is None  # no closure names the linker chain
    dist, median, spread = closure_features(mapped, roles)
    assert dist[:3].tolist() == [0.0, 1.0, 0.0]
    assert median[:3].tolist() == [2.0] * 3
    assert spread[:3].tolist() == [0.0] * 3
    for values in (dist, median, spread):
        assert np.isnan(values[3:]).all()

    one_chain: list[Atom] = [("P", i, "ALA", "CA", (float(i), 0.0, 0.0)) for i in range(1, 8)]
    one_chain += [("R", 1, "GLY", "CA", (4.0, 5.0, 0.0))]
    roles = _roles(_closure("other", ("P", 1, "CA"), ("P", 3, "CA")))
    mapped = build_mapped_case([_pose(p, one_chain) for p in range(5)], roles)
    assert seq_dist_to_closure(mapped, roles).tolist() == [0.0, 1.0, 0.0, 1.0, 2.0, 3.0, 4.0]


def _insertion_code_case() -> list[Pose]:
    """Chain P = 1, 2, 3, 4, 5, 5A, 6, 7 (all CYS), written with 5A BEFORE 5 in the file.

    The SG of the residue at backbone position ``j`` (order 5 before 5A) is at ``x = 3j``:
    residue 1 at 3, residue 5 at 15, residue 5A at 18.
    """
    backbone: list[Seq] = [1, 2, 3, 4, 5, (5, "A"), 6, 7]
    x_of = {seq: 3.0 * j for j, seq in enumerate(backbone, start=1)}
    file_order: list[Seq] = [1, 2, 3, 4, (5, "A"), 5, 6, 7]
    atoms: list[Atom] = [("P", seq, "CYS", "SG", (x_of[seq], 0.0, 0.0)) for seq in file_order]
    atoms += [("R", 1, "GLY", "CA", (12.0, 5.0, 0.0))]
    return [_pose(p, atoms) for p in range(5)]


@pytest.mark.regression
def test_closure_end_with_insertion_code_resolves_the_declared_residue() -> None:
    """A closure end names its residue by chain, number and, when stated, insertion code.

    Residues 5 and 5A share the number 5 and the component CYS, so neither the number nor
    ``comp`` tells them apart. Backbone order is ``(seq, ins)`` with the empty code first:
    1 2 3 4 5 5A 6 7. Rows are in file order: 1 2 3 4 5A 5 6 7.

    End ``P:5`` with ``ins=""`` (stated: no code) or ``ins=None`` (not stated: the first
    fit in backbone order, which is the residue without code):
        cycle 1-2-3-4-5-1, tail 5A-6-7 hanging on 5
        backbone order: 0 1 2 1 0 1 2 3   rows: 0 1 2 1 1 0 2 3   length |15 - 3| = 12

    End ``P:5`` with ``ins="A"``:
        cycle 1-2-3-4-5-5A-1, tail 6-7 hanging on 5A
        backbone order: 0 1 2 2 1 0 1 2   rows: 0 1 2 2 0 1 1 2   length |18 - 3| = 15

    End with ``ins="B"``: no such residue, the closure is ignored (NaN), it is not moved to
    a residue with the same number. Before the fix the end went to the first residue with
    number 5 in file order (5A), whatever was declared, and the length was measured there.
    """
    poses = _insertion_code_case()
    start = AtomRef(chain="P", seq=1, atom="SG")

    def run(ins: str | None) -> tuple[list[float], list[list[float]]]:
        end = AtomRef(chain="P", seq=5, atom="SG", comp="CYS", ins=ins)
        roles = _roles(Closure(kind="disulfide", atom_a=start, atom_b=end))
        mapped = build_mapped_case(poses, roles)
        assert [key.id for key in mapped.peptide.residues] == [
            "P:1:CYS",
            "P:2:CYS",
            "P:3:CYS",
            "P:4:CYS",
            "P:5A:CYS",
            "P:5:CYS",
            "P:6:CYS",
            "P:7:CYS",
        ]
        assert [f"{key.seq}{key.ins}" for key in mapped.peptide_order] == [
            "1",
            "2",
            "3",
            "4",
            "5",
            "5A",
            "6",
            "7",
        ]
        return seq_dist_to_closure(mapped, roles).tolist(), closure_lengths(mapped, roles).tolist()

    for ins in ("", None):
        assert run(ins) == ([0.0, 1.0, 2.0, 1.0, 1.0, 0.0, 2.0, 3.0], [[12.0] * 5]), ins
    assert run("A") == ([0.0, 1.0, 2.0, 2.0, 0.0, 1.0, 1.0, 2.0], [[15.0] * 5])
    dist, lengths = run("B")
    assert np.isnan(dist).all()
    assert np.isnan(lengths).all()


@pytest.mark.regression
def test_numbering_gap_uses_the_same_backbone_as_closures_from_links() -> None:
    """``io/roles.py`` and ``geometry/closure.py`` must agree on the backbone of one chain.

    Rule (stated in ``io/roles.py``, used by both): a polymer chain is one unbroken
    backbone, its residues taken in sequence order; a gap in the numbering is not a break.

    Chain P numbered 1, 2, 3, 5, 6 (SG at x = 3, 6, 9, 12, 15) with the declared links
    1-6 and 2-3, in that order.

    ``closures_from_links``: link 1-6 closes a ring only if 1 and 6 are also joined by the
    backbone, that is, only if the backbone runs across the gap 3|5. It returns both links.

    ``closure_graph_distances`` on the same chain (edges 1-2, 2-3, 3-5, 5-6, closure 1-6,
    closure 2-3), rows 1 2 3 5 6:
        to closure 1-6: 0 1 2 1 0
        to closure 2-3: 1 0 0 1 2      (6 is two steps away both ways: 6-1-2 and 6-5-3)
        nearest (ties -> first declared): 1-6, 2-3, 2-3, 1-6, 1-6 -> 0 0 0 1 0
        lengths: 1-6 is 12 A, 2-3 is 3 A -> median 12 3 3 12 12, range 0

    Before the fix this module cut the backbone at the gap, so residue 5 was three steps
    from closure 2-3 (5-6-1-2), and with the closure 1-3 alone residues 5 and 6 had no
    path at all (NaN) where the continuous chain gives 0 1 0 1 2.
    """
    from ringpepcert.io.roles import closures_from_links  # local: only this test needs io

    numbers = [1, 2, 3, 5, 6]
    atoms: list[Atom] = [
        ("P", seq, "CYS", "SG", (3.0 * j, 0.0, 0.0)) for j, seq in enumerate(numbers, start=1)
    ]
    atoms += [("R", 1, "GLY", "CA", (9.0, 5.0, 0.0))]
    links = [
        (AtomRef(chain="P", seq=1, atom="SG"), AtomRef(chain="P", seq=6, atom="SG")),
        (AtomRef(chain="P", seq=2, atom="SG"), AtomRef(chain="P", seq=3, atom="SG")),
    ]
    poses = [_pose(p, atoms, links=links) for p in range(5)]
    chains = [
        ChainInfo(
            chain_id="P",
            kind="polymer",
            n_residues=5,
            n_heavy_atoms=5,
            sequence_preview="CCCCC",
            role="peptide",
        ),
        ChainInfo(
            chain_id="R",
            kind="polymer",
            n_residues=1,
            n_heavy_atoms=1,
            sequence_preview="G",
            role="receptor",
        ),
    ]
    declared = closures_from_links(links, _roles(), chains)
    assert [(c.atom_a.seq, c.atom_b.seq) for c in declared] == [(1, 6), (2, 3)]

    roles = _roles(*declared)
    mapped = build_mapped_case(poses, roles)
    assert closure_graph_distances(mapped, roles).tolist() == [
        [0.0, 1.0, 2.0, 1.0, 0.0],
        [1.0, 0.0, 0.0, 1.0, 2.0],
    ]
    dist, median, spread = closure_features(mapped, roles)
    assert dist.tolist() == [0.0, 0.0, 0.0, 1.0, 0.0]
    assert median.tolist() == [12.0, 3.0, 3.0, 12.0, 12.0]
    assert spread.tolist() == [0.0] * 5

    only_1_3 = _roles(_closure("disulfide", ("P", 1, "SG"), ("P", 3, "SG")))
    assert seq_dist_to_closure(mapped, only_1_3).tolist() == [0.0, 1.0, 0.0, 1.0, 2.0]
