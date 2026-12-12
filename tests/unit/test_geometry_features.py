"""geometry/candidates.py, features.py and agreement.py on hand-built poses.

Definitions under test (pair = one peptide residue x one receptor residue, d_p = minimum
heavy-atom distance of the pair inside pose p, p = 1..5):

* candidate      <=> d_p <= 8.0 for at least one p; a candidate keeps all five d_p;
* k8             =   #{p : d_p <= 8.0},  k_label = #{p : d_p <= c*}  (both inclusive);
* min / median / max / range over the five d_p; rank1 = d_p of the top-ranked pose;
* n_atom_pairs_cstar_median = median over p of #{atom pairs of the pair within c*};
* pose agreement = median over pose pairs (p, q) of |S_p & S_q| / |S_p | S_q| with
  S_p = {mapped pairs with d_p <= c*}, skipping pose pairs whose union is empty.

Every quantity is a function of within-pose distances and of the *set* of poses, so it
must not change when the poses are reordered or when each pose is moved rigidly on its own.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ringpepcert.contracts import AtomRef, Closure, Roles
from ringpepcert.geometry import (
    build_mapped_case,
    candidate_distance_table,
    featurize,
    pose_agreement,
)
from ringpepcert.types import FEATURE_COLUMNS, PairTable, Pose, ResidueKey

Atom = tuple[str, int, str, str, tuple[float, float, float]]

ROLES = Roles(peptide_chains=["P"], receptor_chains=["R"])
C_STAR = 4.5
RADIUS = 8.0
STEP = 2.0**-10  # 8.0 + STEP and 4.5 + STEP, and their squares, are exact in binary64


def _pose(sample: int, atoms: list[Atom], ranking_score: float | None = None) -> Pose:
    """Build a ``types.Pose`` from ``(chain, seq, comp, atom name, xyz)`` records in file order."""
    residues: list[ResidueKey] = []
    position: dict[ResidueKey, int] = {}
    res_index: list[int] = []
    for chain, seq, comp, _name, _xyz in atoms:
        key = ResidueKey(chain, seq, "", comp)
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


def _line_poses(
    unit_distances: list[list[float]], *, n_atoms: int = 1, scores: list[float] | None = None
) -> list[Pose]:
    """Five poses in which pair ``u`` (``P:u:ALA`` x ``R:u:GLY``) has a prescribed distance.

    Unit ``u`` lies on the line ``y = 100 u``: peptide atoms at ``x = 0, -1, ...`` and
    receptor atoms at ``x = d, d + 1, ...`` with ``d = unit_distances[u - 1][pose]``. The
    minimum distance of the pair is then exactly ``d`` and the other atom pairs are
    ``d + 1`` (twice) and ``d + 2`` apart. Different units are about 100 A apart, so only
    the pairs ``(P:u, R:u)`` can be candidates.
    """
    poses = []
    for p in range(5):
        atoms: list[Atom] = []
        for u, _dist in enumerate(unit_distances, start=1):
            atoms += [("P", u, "ALA", f"A{k}", (-float(k), 100.0 * u, 0.0)) for k in range(n_atoms)]
        for u, dist in enumerate(unit_distances, start=1):
            atoms += [
                ("R", u, "GLY", f"B{k}", (dist[p] + k, 100.0 * u, 0.0)) for k in range(n_atoms)
            ]
        poses.append(_pose(p, atoms, None if scores is None else scores[p]))
    return poses


def _random_poses(
    seed: int, scores: list[float], peptide_sizes: tuple[int, ...] = (2, 4, 3, 2)
) -> list[Pose]:
    """Five noisy copies of one random complex: 4 peptide and 6 receptor residues, uneven atom counts.

    One reference structure is drawn, then every pose moves each residue by about 1.5 A
    and each atom by about 0.3 A. Pairs that are in contact in the reference then stay in
    contact in most poses (so medians over poses are not all zero), while pairs near a
    cutoff cross it in some poses only (so the pose counts take values between 0 and 5).
    ``peptide_sizes`` gives the atom count of every peptide residue (default: four residues).
    """
    rng = np.random.default_rng(seed)
    layout = (
        ("P", "ALA", "A", list(peptide_sizes), 4.0),
        ("R", "GLY", "B", [1, 5, 2, 3, 4, 2], 7.0),
    )
    reference: list[tuple[str, int, str, str, np.ndarray]] = []
    for chain, comp, tag, sizes, spread in layout:
        for seq, n in enumerate(sizes, start=1):
            centre = rng.uniform(-spread, spread, size=3)
            reference += [
                (chain, seq, comp, f"{tag}{k}", centre + rng.uniform(-1.5, 1.5, size=3))
                for k in range(n)
            ]
    poses = []
    for p in range(5):
        shift = {(c, s): rng.normal(0.0, 1.5, size=3) for c, s, *_ in reference}
        atoms: list[Atom] = []
        for chain, seq, comp, name, xyz in reference:
            x, y, z = (xyz + shift[(chain, seq)] + rng.normal(0.0, 0.3, size=3)).tolist()
            atoms.append((chain, seq, comp, name, (x, y, z)))
        poses.append(_pose(p, atoms, scores[p]))
    return poses


def _assert_case_has_power(table: PairTable) -> None:
    """The random case must exercise every feature, or an invariance test proves nothing."""
    assert len(table) >= 8
    assert ((table.k8 > 0) & (table.k8 < 5)).any()  # candidate in part of the poses only
    assert ((table.k_label > 0) & (table.k_label < 5)).any()  # contact in part of the poses only
    assert (table.features["n_atom_pairs_cstar_median"] > 0).any()
    assert (table.features["range_distance_A"] > 1.0).any()
    assert not np.isnan(table.features["rank1_distance_A"]).any()
    assert not np.isnan(table.features["closure_len_median_A"]).any()
    assert (table.features["closure_len_range_A"] > 0).all()
    assert pose_agreement(table).jaccard_median is not None


RING_ROLES = Roles(
    peptide_chains=["P"],
    receptor_chains=["R"],
    closures=[
        Closure(
            kind="head_to_tail",
            atom_a=AtomRef(chain="P", seq=1, atom="A0"),
            atom_b=AtomRef(chain="P", seq=4, atom="A0"),
        )
    ],
)


def _margin_to_cutoffs(poses: list[Pose]) -> float:
    """Smallest ``|d - cutoff|`` over all peptide x receptor atom pairs, both cutoffs, all poses."""
    margin = np.inf
    for pose in poses:
        chains = np.array([pose.residues[i].chain for i in pose.res_index])
        pep, rec = pose.coords[chains == "P"], pose.coords[chains == "R"]
        d = np.linalg.norm(pep[:, None, :] - rec[None, :, :], axis=2)
        margin = min(margin, np.abs(d - C_STAR).min(), np.abs(d - RADIUS).min())
    return float(margin)


def _rows(table: PairTable) -> dict[tuple[str, str], np.ndarray]:
    """Pair id -> ``[k_label, k8, *FEATURE_COLUMNS]`` as one float vector."""
    out = {}
    for i in range(len(table)):
        values = [table.k_label[i], table.k8[i], *(table.features[n][i] for n in FEATURE_COLUMNS)]
        out[(table.peptide_ids[i], table.receptor_ids[i])] = np.asarray(values, dtype=np.float64)
    return out


def _featurize(poses: list[Pose], roles: Roles = ROLES) -> PairTable:
    return featurize(build_mapped_case(poses, roles), roles, c_star_A=C_STAR, radius_A=RADIUS)


# --------------------------------------------------------------------------- candidates


def test_candidate_in_one_pose_keeps_its_real_distance_in_all_poses() -> None:
    only_pose_0 = [7.0, 9.0, 10.0, 11.0, 12.0]
    poses = _line_poses([only_pose_0, [3.0] * 5, [9.0] * 5])
    pep_idx, rec_idx, dist = candidate_distance_table(build_mapped_case(poses, ROLES), RADIUS)
    assert pep_idx.tolist() == [0, 1]  # unit 3 is never within 8 A
    assert rec_idx.tolist() == [0, 1]
    assert dist.shape == (2, 5)
    assert dist[0].tolist() == only_pose_0  # not clipped, not NaN beyond the radius
    assert dist[1].tolist() == [3.0] * 5


def test_candidate_rows_are_ordered_by_peptide_then_receptor() -> None:
    # Receptor first and in reverse sequence order in the file; all four pairs within 8 A.
    atoms: list[Atom] = [
        ("R", 2, "GLY", "CA", (1.0, 3.0, 0.0)),
        ("R", 1, "GLY", "CA", (0.0, 3.0, 0.0)),
        ("P", 1, "ALA", "CA", (0.0, 0.0, 0.0)),
        ("P", 2, "ALA", "CA", (1.0, 0.0, 0.0)),
    ]
    mapped = build_mapped_case([_pose(p, atoms) for p in range(5)], ROLES)
    pep_idx, rec_idx, dist = candidate_distance_table(mapped, RADIUS)
    assert list(zip(pep_idx.tolist(), rec_idx.tolist(), strict=True)) == [
        (0, 0),
        (0, 1),
        (1, 0),
        (1, 1),
    ]
    # Row indices refer to the mapped residue lists (file order inside a role).
    assert [r.id for r in mapped.receptor.residues] == ["R:2:GLY", "R:1:GLY"]
    assert dist[:, 0].tolist() == pytest.approx([10.0**0.5, 3.0, 3.0, 10.0**0.5])


@pytest.mark.regression
def test_regression_boundary_is_inclusive() -> None:
    poses = _line_poses(
        [
            [8.0, 9.0, 9.0, 9.0, 9.0],  # exactly on the candidate radius in one pose
            [8.0 + STEP] * 5,  # just outside in every pose
            [4.5, 4.5 + STEP, 5.0, 5.0, 5.0],  # exactly on c* in one pose, just above in another
        ]
    )
    table = _featurize(poses)
    assert list(zip(table.peptide_ids, table.receptor_ids, strict=True)) == [
        ("P:1:ALA", "R:1:GLY"),
        ("P:3:ALA", "R:3:GLY"),
    ]
    assert table.distances[0].tolist() == [8.0, 9.0, 9.0, 9.0, 9.0]
    assert table.k8.tolist() == [1, 5]
    assert table.k_label.tolist() == [0, 1]
    assert table.features["k8_frac"].tolist() == [0.2, 1.0]
    assert table.features["k_label_frac"].tolist() == [0.0, 0.2]
    # One atom pair at exactly c* in one pose: counts over poses are [1, 0, 0, 0, 0].
    assert table.features["n_atom_pairs_cstar_median"].tolist() == [0.0, 0.0]
    assert pose_agreement(table).n_pose_pairs == 4  # pose 0 against each of the other four


# --------------------------------------------------------------------------- features


def test_model_ring_columns_and_segment_mask():
    """Six residues, closure 1 to 6. Distances 0,1,2,2,1,0, range 4 per pair."""
    poses = _line_poses([[2, 3, 4, 5, 6]] * 6)
    feat = _featurize(poses, SIX_RING_ROLES).features
    assert feat["ring_seq_dist"].tolist() == [0, 1, 2, 2, 1, 0]
    assert feat["near_closure_x_range"].tolist() == [4, 4, 0, 0, 4, 4]
    assert feat["ring_len_median_A"].tolist() == [500] * 6
    assert not feat["ring_len_range_A"].any()
    assert not feat["ring_feature_missing"].any()
    for pose in poses:
        pose.residues[2] = ResidueKey("Q", 3, "", "ALA")
    roles = SIX_RING_ROLES.model_copy(update={"peptide_chains": ["P", "Q"]})
    segmented = _featurize(poses, roles).features
    for col in ("ring_seq_dist", "ring_len_median_A", "ring_len_range_A"):
        assert np.isnan(segmented[col]).all()
    assert segmented["ring_feature_missing"].all()
    assert not segmented["near_closure_x_range"].any()
    assert np.isfinite(segmented["seq_dist_to_closure"]).any()


def test_featurize_hand_computed_case() -> None:
    d = [3.0, 3.5, 4.5, 8.0, 9.0]
    poses = _line_poses([d], n_atoms=2, scores=[0.1, 0.9, 0.5, 0.3, 0.2])
    table = _featurize(poses)

    assert len(table) == 1
    assert (table.peptide_ids, table.receptor_ids) == (["P:1:ALA"], ["R:1:GLY"])
    assert (table.status, table.reason_codes) == (["ok"], [[]])
    assert table.distances.tolist() == [d]
    assert (table.c_star_A, table.candidate_radius_A, table.n_poses) == (C_STAR, RADIUS, 5)
    assert table.k_label.tolist() == [3]  # 3.0, 3.5, 4.5
    assert table.k8.tolist() == [4]  # all but 9.0
    assert set(table.features) == set(FEATURE_COLUMNS)
    expected = {
        "k_label_frac": 3 / 5,
        "k8_frac": 4 / 5,
        "min_distance_A": 3.0,
        "median_distance_A": 4.5,
        "max_distance_A": 9.0,
        "range_distance_A": 6.0,
        "rank1_distance_A": 3.5,  # pose 1 has the highest ranking score
        # atom pairs are d, d+1, d+1, d+2 apart: 3, 3, 1, 0, 0 of them within 4.5 -> median 1
        "n_atom_pairs_cstar_median": 1.0,
        "n_heavy_pep": 2.0,
        "n_heavy_rec": 2.0,
        "ring_feature_missing": 1.0,
        "near_closure_x_range": 0.0,
    }
    for name, value in expected.items():
        assert table.features[name].tolist() == [value], name
    for name in ("seq_dist_to_closure", "closure_len_median_A", "closure_len_range_A"):
        assert np.isnan(table.features[name]).all(), name  # no closure declared


def test_featurize_without_ranking_scores_or_candidates() -> None:
    table = _featurize(_line_poses([[5.0] * 5]))
    assert np.isnan(table.features["rank1_distance_A"]).all()

    empty = _featurize(_line_poses([[9.0] * 5, [20.0] * 5]))
    assert len(empty) == 0
    assert empty.distances.shape == (0, 5)
    assert all(empty.features[name].shape == (0,) for name in FEATURE_COLUMNS)
    agreement = pose_agreement(empty)
    assert agreement.jaccard_median is None
    assert agreement.note


@pytest.mark.regression
def test_regression_pose_order_invariance() -> None:
    scores = [0.31, 0.87, 0.12, 0.55, 0.64]
    poses = _random_poses(seed=7, scores=scores)
    order = [3, 0, 4, 1, 2]
    base = _featurize(poses, RING_ROLES)
    permuted = _featurize([poses[i] for i in order], RING_ROLES)

    _assert_case_has_power(base)
    rows_base, rows_perm = _rows(base), _rows(permuted)
    assert list(rows_base) == list(rows_perm)  # same pairs, same row order
    for pair, values in rows_base.items():
        assert np.array_equal(values, rows_perm[pair], equal_nan=True), pair
    # The distance columns follow the poses; only their order differs.
    assert np.array_equal(base.distances[:, order], permuted.distances)
    assert pose_agreement(base) == pose_agreement(permuted)


def _without_residue(pose: Pose, chain: str, seq: int) -> Pose:
    """Copy of ``pose`` in which one residue has no atoms and is not listed."""
    kept = [i for i, key in enumerate(pose.residues) if (key.chain, key.seq) != (chain, seq)]
    new_index = {old: new for new, old in enumerate(kept)}
    atoms = [j for j, r in enumerate(pose.res_index.tolist()) if r in new_index]
    return Pose(
        sample=pose.sample,
        path=pose.path,
        residues=[pose.residues[i] for i in kept],
        res_index=np.asarray([new_index[int(pose.res_index[j])] for j in atoms], dtype=np.int32),
        atom_names=[pose.atom_names[j] for j in atoms],
        elements=[pose.elements[j] for j in atoms],
        coords=pose.coords[atoms],
        chain_kinds=pose.chain_kinds,
        ranking_score=pose.ranking_score,
    )


SIX_RING_ROLES = Roles(
    peptide_chains=["P"],
    receptor_chains=["R"],
    closures=[
        Closure(
            kind="head_to_tail",
            atom_a=AtomRef(chain="P", seq=1, atom="A0"),
            atom_b=AtomRef(chain="P", seq=6, atom="A0"),
        )
    ],
)


@pytest.mark.regression
@pytest.mark.parametrize("gap_pose", [0, 3])
def test_regression_pose_order_invariance_with_partial_residue(gap_pose: int) -> None:
    """Pose order must not matter when one pose lacks a peptide residue.

    Six peptide residues closed head to tail (1-6); residue 2 is missing from one pose, so
    it is a partial residue (rows ``unmapped``) and the mapped rows are 1, 3, 4, 5, 6.

    ``seq_dist_to_closure`` by hand: the graph is the cycle 1-2-3-4-5-6-1 over the union of
    the residues of all poses, so ``d(i) = min(i - 1, 6 - i)`` = 0 1 2 2 1 0, and the rows
    1, 3, 4, 5, 6 carry 0 2 2 1 0. The old code built the graph on the order of first
    appearance over the poses; with the gap in the first pose residue 2 came last, the
    chain was cut at 1|3 and residue 3 was three steps from residue 6 (0 3 2 1 0). A ring
    of four cannot show this (cut or not, the rows 1, 3, 4 carry 0 1 0), hence six residues.

    Every other feature is a function of within-pose distances and of the set of poses.
    The table must therefore be identical for every order of the poses, with the gap pose
    first or later, and its distance columns must follow the poses.
    """
    scores = [0.31, 0.87, 0.12, 0.55, 0.64]
    full = _random_poses(seed=7, scores=scores, peptide_sizes=(2, 4, 3, 2, 3, 2))
    poses = [
        _without_residue(pose, "P", 2) if p == gap_pose else pose for p, pose in enumerate(full)
    ]
    base = _featurize(poses, SIX_RING_ROLES)

    ok = [i for i, status in enumerate(base.status) if status == "ok"]
    unmapped = [i for i, status in enumerate(base.status) if status == "unmapped"]
    assert unmapped and {base.peptide_ids[i] for i in unmapped} == {"P:2:ALA"}
    assert np.isnan(base.distances[unmapped][:, gap_pose]).all()
    seq_dist: dict[str, set[float]] = {}
    for i in ok:
        seq_dist.setdefault(base.peptide_ids[i], set()).add(
            float(base.features["seq_dist_to_closure"][i])
        )
    assert seq_dist == {
        "P:1:ALA": {0.0},
        "P:3:ALA": {2.0},
        "P:4:ALA": {2.0},
        "P:5:ALA": {1.0},
        "P:6:ALA": {0.0},
    }
    # The case has power: the closure length varies over the poses and is known on every ok row.
    assert (base.features["closure_len_range_A"][ok] > 0).all()
    assert not np.isnan(base.features["closure_len_median_A"][ok]).any()
    assert ((base.k_label[ok] > 0) & (base.k_label[ok] < 5)).any()

    rows_base = _rows(base)
    for order in ([3, 0, 4, 1, 2], [4, 3, 2, 1, 0], [1, 2, 3, 4, 0]):
        permuted = _featurize([poses[i] for i in order], SIX_RING_ROLES)
        rows_perm = _rows(permuted)
        assert list(rows_base) == list(rows_perm), order  # same pairs, same row order
        for pair, values in rows_base.items():
            assert np.array_equal(values, rows_perm[pair], equal_nan=True), (order, pair)
        assert base.status == permuted.status, order
        assert base.reason_codes == permuted.reason_codes, order
        assert np.array_equal(base.distances[:, order], permuted.distances, equal_nan=True), order
        assert pose_agreement(base) == pose_agreement(permuted), order


def test_featurize_rejects_c_star_above_radius() -> None:
    """The label cutoff must not exceed the candidate radius (equality is allowed).

    Definitions: a pair is a row iff ``d_p <= radius`` in some pose; ``k_label`` counts the
    poses with ``d_p <= c*`` and ``k8`` those with ``d_p <= radius``. If ``c* <= radius``
    then ``d_p <= c*`` implies ``d_p <= radius``: every contact is in a row and
    ``k_label <= k8``. If ``c* > radius`` both statements fail. With radius 8 and c* = 9:

    * pair 1 at 8.5 A in all five poses is a contact in every pose and has no row;
    * pair 2 at 7.5 A in pose 0 and 8.5 A in the others would get ``k_label = 5`` and
      ``k8 = 1``, a contact fraction of 1.0 next to a candidate fraction of 0.2.

    So the table is not built. At the boundary ``c* = radius = 8`` the definitions agree:
    pair 2 is the only row and ``k_label = k8 = 1``. A cutoff that is zero, negative or NaN
    is refused as well (NaN would silently give ``k_label = 0`` on every row).
    """
    poses = _line_poses([[8.5] * 5, [7.5, 8.5, 8.5, 8.5, 8.5]])
    mapped = build_mapped_case(poses, ROLES)
    for bad in (9.0, RADIUS + STEP, 0.0, -1.0, float("nan")):
        with pytest.raises(ValueError, match="c_star_A"):
            featurize(mapped, ROLES, c_star_A=bad, radius_A=RADIUS)

    table = featurize(mapped, ROLES, c_star_A=RADIUS, radius_A=RADIUS)
    assert list(zip(table.peptide_ids, table.receptor_ids, strict=True)) == [("P:2:ALA", "R:2:GLY")]
    assert table.k_label.tolist() == [1]
    assert table.k8.tolist() == [1]
    assert (table.c_star_A, table.candidate_radius_A) == (RADIUS, RADIUS)


@pytest.mark.regression
def test_regression_rank1_tie_goes_to_lowest_sample_index() -> None:
    # Samples 0 and 1 share the top score. The top-ranked pose is sample 0 wherever it
    # stands in the list, so rank1_distance_A is its distance (4.0), never sample 1's (6.0).
    d = [4.0, 6.0, 7.0, 7.5, 7.75]
    poses = _line_poses([d], scores=[0.9, 0.9, 0.1, 0.1, 0.1])
    for order in ([0, 1, 2, 3, 4], [1, 0, 2, 3, 4], [4, 3, 2, 1, 0]):
        table = _featurize([poses[i] for i in order])
        assert table.features["rank1_distance_A"].tolist() == [4.0], order


def _rotation(rng: np.random.Generator) -> np.ndarray:
    q, _ = np.linalg.qr(rng.normal(size=(3, 3)))
    if np.linalg.det(q) < 0:
        q[:, 0] = -q[:, 0]
    return q


@pytest.mark.regression
def test_regression_poses_do_not_share_a_frame() -> None:
    poses = _random_poses(seed=11, scores=[0.2, 0.9, 0.4, 0.6, 0.1])
    # Rotations change distances by rounding error only (about 1e-13 A here). Counts stay
    # the same as long as no atom pair sits that close to a cutoff, which is checked.
    assert _margin_to_cutoffs(poses) > 1e-6
    rng = np.random.default_rng(2026)
    moved = []
    for pose in poses:
        rotation, shift = _rotation(rng), rng.uniform(-50.0, 50.0, size=3)
        assert np.linalg.det(rotation) == pytest.approx(1.0)
        moved.append(
            Pose(
                sample=pose.sample,
                path=pose.path,
                residues=pose.residues,
                res_index=pose.res_index,
                atom_names=pose.atom_names,
                elements=pose.elements,
                coords=pose.coords @ rotation.T + shift,
                chain_kinds=pose.chain_kinds,
                ranking_score=pose.ranking_score,
            )
        )
    assert (
        max(float(np.abs(m.coords - p.coords).max()) for m, p in zip(moved, poses, strict=True))
        > 1.0
    )

    base, other = _featurize(poses, RING_ROLES), _featurize(moved, RING_ROLES)
    _assert_case_has_power(base)
    rows_base, rows_other = _rows(base), _rows(other)
    assert list(rows_base) == list(rows_other)
    for pair, values in rows_base.items():
        np.testing.assert_allclose(values, rows_other[pair], rtol=0.0, atol=1e-9, err_msg=str(pair))
    assert np.array_equal(base.k_label, other.k_label)
    assert np.array_equal(base.k8, other.k8)
    np.testing.assert_allclose(base.distances, other.distances, rtol=0.0, atol=1e-9)
    assert pose_agreement(base) == pose_agreement(other)


# --------------------------------------------------------------------------- agreement


def _table(distances: list[list[float]], status: list[str] | None = None) -> PairTable:
    dist = np.asarray(distances, dtype=np.float64).reshape(-1, 5)
    n = dist.shape[0]
    with np.errstate(invalid="ignore"):
        k_label = (dist <= C_STAR).sum(axis=1)
        k8 = (dist <= RADIUS).sum(axis=1)
    return PairTable(
        peptide_ids=[f"P:{i + 1}:ALA" for i in range(n)],
        receptor_ids=["R:1:GLY"] * n,
        distances=dist,
        k_label=k_label,
        k8=k8,
        features={name: np.full(n, np.nan) for name in FEATURE_COLUMNS},
        status=status or ["ok"] * n,
        reason_codes=[[] for _ in range(n)],
        c_star_A=C_STAR,
        candidate_radius_A=RADIUS,
        n_poses=5,
    )


def test_agreement_identical_poses_is_one() -> None:
    result = pose_agreement(_table([[3.0] * 5, [4.5] * 5, [6.0] * 5]))
    assert result.jaccard_median == 1.0
    assert result.n_pose_pairs == 10  # C(5, 2)


def test_agreement_disjoint_contact_sets_is_zero() -> None:
    far, near = 7.0, 3.0
    rows = [[near if p == i else far for p in range(5)] for i in range(5)]
    result = pose_agreement(_table(rows))
    assert result.jaccard_median == 0.0
    assert result.n_pose_pairs == 10


def test_agreement_hand_computed_median_and_skipped_pose_pairs() -> None:
    # Contact sets S0 = S3 = S4 = {r0, r1, r2}, S1 = {r0, r1}, S2 = {r0}.
    # Jaccard: (0,1) 2/3, (0,2) 1/3, (0,3) 1, (0,4) 1, (1,2) 1/2, (1,3) 2/3, (1,4) 2/3,
    # (2,3) 1/3, (2,4) 1/3, (3,4) 1. Sorted, the 5th and 6th values are both 2/3.
    rows = [[3.0] * 5, [3.0, 3.0, 7.0, 3.0, 3.0], [3.0, 7.0, 7.0, 3.0, 3.0]]
    result = pose_agreement(_table(rows))
    assert result.jaccard_median == pytest.approx(2 / 3, abs=5e-5)  # stored to 4 decimals
    assert result.n_pose_pairs == 10

    # S0 = S1 = S2 = {r0}, S3 = S4 = {}. The pose pair (3, 4) has an empty union and is
    # skipped. Of the nine others, (0,1), (0,2), (1,2) give 1 and the six pairs with one
    # empty side give 0, so the median is 0.
    rows = [[3.0, 3.0, 3.0, 7.0, 7.0]]
    result = pose_agreement(_table(rows))
    assert result.n_pose_pairs == 9
    assert result.jaccard_median == 0.0


def test_agreement_without_contacts_gives_a_note_and_no_value() -> None:
    no_contact = pose_agreement(_table([[6.0] * 5, [7.9] * 5]))
    assert no_contact.jaccard_median is None
    assert no_contact.n_pose_pairs == 0
    assert no_contact.note

    # Unmapped rows do not enter the contact sets, whatever their distances.
    only_unmapped = pose_agreement(_table([[3.0] * 5], status=["unmapped"]))
    assert only_unmapped.jaccard_median is None
    assert only_unmapped.note
    # With the unmapped row counted, six of the ten pose pairs would give 1/2 (median 0.5).
    mixed = pose_agreement(
        _table([[3.0] * 5, [3.0, 3.0, 3.0, 7.0, 7.0]], status=["ok", "unmapped"])
    )
    assert mixed.jaccard_median == 1.0
