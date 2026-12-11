"""geometry/mapping.py: lining up the five poses residue by residue and atom by atom.

Contract under test. A residue of a declared chain is *mapped* when it has atoms in every
pose and the heavy-atom name set is the same (and free of duplicates) in every pose; its
atoms are then stored in the atom order of the first pose. Any other residue is a
``PartialResidue`` with the reason. A candidate pair that involves a partial residue is a
row with status ``unmapped``: it carries the distances that can be measured, and it never
gets a probability.
"""

from __future__ import annotations

import math
from itertools import permutations
from pathlib import Path

import numpy as np
import pytest

from ringpepcert.contracts import (
    REASON_ATOM_SET_DIFFERS,
    REASON_MISSING_POSE_ATOMS,
    AtomRef,
    Bundle,
    BundleMember,
    Closure,
    FeatureScorer,
    IsotonicCalibrator,
    Roles,
)
from ringpepcert.geometry import build_mapped_case, featurize
from ringpepcert.geometry.mapping import (
    rank1_pose_index,
    residues_in_chain_order,
    unmapped_components,
)
from ringpepcert.predict import score_pairs, split_scored_withheld
from ringpepcert.types import FEATURE_COLUMNS, Pose, ResidueKey

Seq = int | tuple[int, str]  # residue number, or (number, insertion code)
Atom = tuple[str, Seq, str, str, tuple[float, float, float]]

ROLES = Roles(peptide_chains=["P"], receptor_chains=["R"])


def _pose(sample: int, atoms: list[Atom], ranking_score: float | None = None) -> Pose:
    """Build a ``types.Pose`` from ``(chain, seq, comp, atom name, xyz)`` records in file order."""
    residues: list[ResidueKey] = []
    position: dict[ResidueKey, int] = {}
    res_index: list[int] = []
    for chain, seq, comp, _name, _xyz in atoms:
        number, ins = seq if isinstance(seq, tuple) else (seq, "")
        key = ResidueKey(chain, number, ins, comp)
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
    )


def _partial_case() -> list[Pose]:
    """One mapped pair and three pairs that involve a partial residue.

    ``P:1`` (0,0,0) and ``R:1`` (3,0,0) are present and identical in all poses.
    ``P:2`` (3,5,0) is absent from pose 4. ``R:2`` (0,0,4) has an extra atom, 30 A away,
    in pose 0 only. Distances: P1-R1 = 3, P1-R2 = 4, P2-R1 = 5, P2-R2 = sqrt(50).
    """
    poses = []
    for p in range(5):
        atoms: list[Atom] = [("P", 1, "ALA", "CA", (0.0, 0.0, 0.0))]
        if p != 4:
            atoms.append(("P", 2, "ALA", "CA", (3.0, 5.0, 0.0)))
        atoms.append(("R", 1, "GLY", "CA", (3.0, 0.0, 0.0)))
        atoms.append(("R", 2, "GLY", "CA", (0.0, 0.0, 4.0)))
        if p == 0:
            atoms.append(("R", 2, "GLY", "CB", (0.0, 0.0, 30.0)))
        poses.append(_pose(p, atoms))
    return poses


def _bundle() -> Bundle:
    return Bundle(
        bundle_id="unit-test-fixture",
        bundle_kind="synthetic_fixture",
        label_basis="not_applicable",
        notice="unit test bundle",
        engines=["synthetic-fixture"],
        c_star_A=4.5,
        features=["k_label_frac"],
        members=[
            BundleMember(
                scorer=FeatureScorer(feature="k_label_frac"),
                calibrator=IsotonicCalibrator(x=[0.0, 1.0], y=[0.1, 0.9]),
            )
        ],
        created="2026-12-08",
    )


def test_missing_residue_and_differing_atom_set_become_partial() -> None:
    mapped = build_mapped_case(_partial_case(), ROLES)

    assert mapped.n_poses == 5
    assert [r.id for r in mapped.peptide.residues] == ["P:1:ALA"]
    assert [r.id for r in mapped.receptor.residues] == ["R:1:GLY"]
    assert mapped.peptide.coords.shape == (5, 1, 3)
    assert mapped.receptor.res_index.tolist() == [0]

    partial = {part.key.id: part for part in mapped.partial}
    assert list(partial) == ["P:2:ALA", "R:2:GLY"]  # peptide first, then receptor
    missing, differs = partial["P:2:ALA"], partial["R:2:GLY"]
    assert (missing.role, missing.reason) == ("peptide", REASON_MISSING_POSE_ATOMS)
    assert [c is None for c in missing.coords_per_pose] == [False, False, False, False, True]
    assert missing.coords_per_pose[0].tolist() == [[3.0, 5.0, 0.0]]
    assert (differs.role, differs.reason) == ("receptor", REASON_ATOM_SET_DIFFERS)
    assert [len(c) for c in differs.coords_per_pose] == [2, 1, 1, 1, 1]


def test_duplicate_atom_name_is_not_mapped() -> None:
    # Two atoms with one name cannot be aligned by name, so the residue is set aside even
    # though the name *set* is the same in every pose.
    atoms: list[Atom] = [
        ("P", 1, "ALA", "CA", (0.0, 0.0, 0.0)),
        ("P", 1, "ALA", "CA", (1.0, 0.0, 0.0)),
        ("R", 1, "GLY", "CA", (3.0, 0.0, 0.0)),
    ]
    mapped = build_mapped_case([_pose(p, atoms) for p in range(5)], ROLES)
    assert mapped.peptide.residues == []
    assert mapped.peptide.coords.shape == (5, 0, 3)
    assert [(part.key.id, part.reason) for part in mapped.partial] == [
        ("P:1:ALA", REASON_ATOM_SET_DIFFERS)
    ]


def test_atom_order_differences_are_aligned_by_name() -> None:
    names = ["N", "CA", "C", "O"]

    def xyz(pose: int, seq: int, name: str) -> tuple[float, float, float]:
        return (float(pose), float(seq), float(names.index(name)))

    orders = [[0, 1, 2, 3], [3, 2, 1, 0], [1, 3, 0, 2], [0, 1, 2, 3], [2, 0, 3, 1]]
    poses = []
    for p, order in enumerate(orders):
        atoms: list[Atom] = []
        for seq in (1, 2):
            atoms += [("P", seq, "ALA", names[k], xyz(p, seq, names[k])) for k in order]
        atoms.append(("R", 1, "GLY", "CA", (0.0, 0.0, 9.0)))
        poses.append(_pose(p, atoms))
    mapped = build_mapped_case(poses, ROLES)

    pep = mapped.peptide
    assert mapped.partial == []
    assert pep.atom_names == names * 2  # atom order of the first pose
    assert pep.res_index.tolist() == [0, 0, 0, 0, 1, 1, 1, 1]
    for p in range(5):
        for j, (r, name) in enumerate(zip(pep.res_index.tolist(), pep.atom_names, strict=True)):
            assert pep.coords[p, j].tolist() == list(xyz(p, r + 1, name)), (p, j)


def test_roles_select_and_order_the_residues() -> None:
    atoms: list[Atom] = [
        ("P", 1, "ALA", "CA", (0.0, 0.0, 0.0)),
        ("X", 1, "HOH", "O", (1.0, 0.0, 0.0)),  # named in neither role: ignored
        ("Q", 1, "CYS", "SG", (2.0, 0.0, 0.0)),
        ("R", 1, "GLY", "CA", (3.0, 0.0, 0.0)),
    ]
    roles = Roles(peptide_chains=["Q", "P"], receptor_chains=["R"])
    mapped = build_mapped_case([_pose(p, atoms) for p in range(5)], roles)
    assert [r.id for r in mapped.peptide.residues] == ["Q:1:CYS", "P:1:ALA"]  # declared chain order
    assert [r.id for r in mapped.receptor.residues] == ["R:1:GLY"]
    assert mapped.partial == []
    assert mapped.ranking_scores == [None] * 5
    assert mapped.rank1_pose is None


def test_rank1_pose_index() -> None:
    assert rank1_pose_index([0.2, 0.9, 0.4]) == 1
    assert rank1_pose_index([]) is None
    assert rank1_pose_index([0.2, None, 0.4]) is None  # a partly known ranking is no ranking
    assert rank1_pose_index([0.2, math.nan, 0.4]) is None
    assert rank1_pose_index([0.9, 0.9, 0.4]) == 0  # tie, no sample indices: list position
    assert rank1_pose_index([0.9, 0.9, 0.4], samples=[3, 1, 0]) == 1  # tie: lowest sample index
    assert rank1_pose_index([0.4, 0.9, 0.9], samples=[0, 2, 2]) == 1  # equal samples: first


def test_residues_in_chain_order_is_a_function_of_the_set() -> None:
    """The backbone order is a sort with a total key, so the order of the input cannot matter.

    Key: position of the chain in the declared list, then ``(seq, ins)`` with the empty
    insertion code first (5, 5A, 5B, 6), then ``comp`` (only to keep the order total when
    two poses disagree about a position). Six distinct keys are tried in all 720 orders,
    with one key repeated, as it is when several poses hold the same residue.
    """
    keys = [
        ResidueKey("P", 5, "A", "CYS"),
        ResidueKey("P", 5, "", "CYS"),
        ResidueKey("P", 6, "", "ALA"),
        ResidueKey("P", 5, "B", "CYS"),
        ResidueKey("Q", 9, "", "GLY"),
        ResidueKey("P", 2, "", "ALA"),
    ]
    expected = ["Q:9:GLY", "P:2:ALA", "P:5:CYS", "P:5A:CYS", "P:5B:CYS", "P:6:ALA"]
    for order in permutations(keys):
        result = residues_in_chain_order([*order, order[0]], ["Q", "P"])
        assert [key.id for key in result] == expected

    # A chain that is not listed comes after the listed ones, by chain id.
    others = [ResidueKey("Z", 1, "", "LNK"), ResidueKey("A", 1, "", "LNK"), keys[2]]
    assert [key.id for key in residues_in_chain_order(others, ["P"])] == [
        "P:6:ALA",
        "A:1:LNK",
        "Z:1:LNK",
    ]
    same_position = [ResidueKey("P", 3, "", "GLY"), ResidueKey("P", 3, "", "ALA")]
    assert [key.id for key in residues_in_chain_order(same_position, ["P"])] == [
        "P:3:ALA",
        "P:3:GLY",
    ]
    assert residues_in_chain_order([], ["P"]) == []


@pytest.mark.regression
@pytest.mark.parametrize("gap_pose", [None, 0, 2])
def test_regression_peptide_order_is_backbone_order_and_rows_keep_file_order(
    gap_pose: int | None,
) -> None:
    """Two orders with two jobs: rows follow the file, graph nodes follow the backbone.

    The peptide is written in the file order 3, 1, 2A, 2. Residue 2 is left out of one pose
    (or of none).

    * Rows of ``RoleAtoms`` (and so of every output table): the mapped residues in
      first-seen file order -> 3, 1, 2A, 2, without residue 2 when a pose lacks it. This
      order did not change with the fix.
    * ``peptide_order`` (nodes of the covalent residue graph): every residue of the union
      over poses in ``(seq, ins)`` order -> 1, 2, 2A, 3, whichever pose lacks residue 2 and
      wherever that pose stands in the list. Before the fix this list was the first-seen
      order, so residue 2 came last when pose 0 lacked it.
    """
    file_order: list[Seq] = [3, 1, (2, "A"), 2]
    poses = []
    for p in range(5):
        atoms: list[Atom] = [
            ("P", seq, "ALA", "CA", (float(i), 0.0, 0.0))
            for i, seq in enumerate(file_order)
            if not (p == gap_pose and seq == 2)
        ]
        atoms.append(("R", 1, "GLY", "CA", (0.0, 3.0, 0.0)))
        poses.append(_pose(p, atoms))

    rows = ["P:3:ALA", "P:1:ALA", "P:2A:ALA"] + ([] if gap_pose is not None else ["P:2:ALA"])
    for order in ([0, 1, 2, 3, 4], [4, 3, 2, 1, 0], [2, 0, 1, 3, 4], [1, 2, 3, 4, 0]):
        mapped = build_mapped_case([poses[i] for i in order], ROLES)
        assert [key.id for key in mapped.peptide.residues] == rows, order
        assert [key.id for key in mapped.peptide_order] == [
            "P:1:ALA",
            "P:2:ALA",
            "P:2A:ALA",
            "P:3:ALA",
        ], order
        assert mapped.components is None
        assert mapped.component_order == []


def test_component_order_lists_linker_residues_mapped_or_not() -> None:
    """A linker chain named by a closure is listed in ``component_order`` even when it is not mapped.

    ``components`` holds atoms and therefore only residues that are identical in every
    pose. ``component_order`` holds the residue keys of the union over poses, so that the
    linker stays a node of the residue graph; ``unmapped_components`` is the difference
    and tells a caller why a closure through the linker has no length. A linker never
    forms a candidate pair, so it is not in ``partial``.
    """
    closure = Closure(
        kind="linker",
        atom_a=AtomRef(chain="P", seq=1, atom="CA"),
        atom_b=AtomRef(chain="L", seq=1, atom="C1"),
    )
    roles = Roles(peptide_chains=["P"], receptor_chains=["R"], closures=[closure])

    def poses(extra_atom_in_pose: int | None) -> list[Pose]:
        out = []
        for p in range(5):
            atoms: list[Atom] = [
                ("P", 1, "ALA", "CA", (0.0, 0.0, 0.0)),
                ("L", 1, "LNK", "C1", (1.0, 0.0, 0.0)),
                ("R", 1, "GLY", "CA", (3.0, 0.0, 0.0)),
            ]
            if p == extra_atom_in_pose:
                atoms.append(("L", 1, "LNK", "C2", (2.0, 0.0, 0.0)))
            out.append(_pose(p, atoms))
        return out

    same = build_mapped_case(poses(None), roles)
    assert same.components is not None
    assert [key.id for key in same.components.residues] == ["L:1:LNK"]
    assert [key.id for key in same.component_order] == ["L:1:LNK"]
    assert unmapped_components(same) == []

    for odd_pose in (0, 3):
        differs = build_mapped_case(poses(odd_pose), roles)
        assert differs.components is not None
        assert differs.components.residues == []
        assert [key.id for key in differs.component_order] == ["L:1:LNK"]
        assert [key.id for key in unmapped_components(differs)] == ["L:1:LNK"]
        assert differs.partial == []

    # Without a closure that names it, chain L has no role at all and is not read.
    unnamed = build_mapped_case(poses(0), ROLES)
    assert unnamed.components is None
    assert unnamed.component_order == []
    assert unmapped_components(unnamed) == []


@pytest.mark.regression
def test_regression_partial_residue_pairs_are_unmapped_and_never_scored() -> None:
    mapped = build_mapped_case(_partial_case(), ROLES)
    table = featurize(mapped, ROLES, c_star_A=4.5, radius_A=8.0)

    pairs = list(zip(table.peptide_ids, table.receptor_ids, strict=True))
    assert pairs == [
        ("P:1:ALA", "R:1:GLY"),  # mapped rows first
        ("P:1:ALA", "R:2:GLY"),
        ("P:2:ALA", "R:1:GLY"),
        ("P:2:ALA", "R:2:GLY"),
    ]
    assert table.status == ["ok", "unmapped", "unmapped", "unmapped"]
    assert table.reason_codes == [
        [],
        [REASON_ATOM_SET_DIFFERS],
        [REASON_MISSING_POSE_ATOMS],
        [REASON_ATOM_SET_DIFFERS, REASON_MISSING_POSE_ATOMS],
    ]
    assert table.distances.shape == (4, 5)
    assert table.distances[0].tolist() == [3.0] * 5
    assert table.distances[1].tolist() == [4.0] * 5  # measured with the atoms each pose has
    assert table.distances[2, :4].tolist() == [5.0] * 4
    assert np.isnan(table.distances[2, 4])  # P:2 is absent from pose 4
    np.testing.assert_allclose(table.distances[3, :4], 50.0**0.5)
    assert np.isnan(table.distances[3, 4])
    # A pose in which the pair cannot be measured supports neither count.
    assert table.k_label.tolist() == [5, 5, 0, 0]
    assert table.k8.tolist() == [5, 5, 4, 4]
    for name in FEATURE_COLUMNS:
        assert np.isnan(table.features[name][1:]).all(), name
    assert table.features["k_label_frac"][0] == 1.0

    bundle = _bundle()
    p, out_of_range = score_pairs(table, bundle)
    assert p[0] == pytest.approx(0.9)
    assert np.isnan(p[1:]).all()

    # Even a caller that hands in a finite probability for every row gets no score for
    # the unmapped rows: the mapping status is checked first.
    for probabilities in (p, np.full(4, 0.5)):
        scored, withheld = split_scored_withheld(table, probabilities, out_of_range, bundle)
        assert [(s.peptide_residue_id, s.receptor_residue_id) for s in scored] == pairs[:1]
        assert [(w.peptide_residue_id, w.receptor_residue_id) for w in withheld] == pairs[1:]
        assert [w.status for w in withheld] == ["unmapped"] * 3
        assert [w.reason_codes for w in withheld] == table.reason_codes[1:]
        assert [(w.k_label, w.k8) for w in withheld] == [(5, 5), (0, 4), (0, 4)]
        assert [w.median_distance_A for w in withheld] == [4.0, 5.0, round(50.0**0.5, 4)]
