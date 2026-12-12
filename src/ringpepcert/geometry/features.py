"""Build the candidate pair table (``ringpepcert.pairs.v2``) from five mapped poses.

Nothing here reads an experimental structure, a split file or a label table: this module
is on the inference path and is reused unchanged by the research path.
"""

from __future__ import annotations

import numpy as np

from ..contracts import Roles
from ..types import FEATURE_COLUMNS, MappedCase, PairTable, PartialResidue, RoleAtoms
from .candidates import candidate_distance_table
from .closure import closure_features
from .distances import count_atom_pairs_within, residue_min_distances

# USER DECISION POINT (D-17): graph edges from either closure endpoint.
NEAR_CLOSURE_MAX_STEPS = 1


def _atom_pair_counts(
    mapped: MappedCase, pep_idx: np.ndarray, rec_idx: np.ndarray, cutoff: float
) -> np.ndarray:
    """Median over poses of the number of heavy-atom pairs within ``cutoff`` for each candidate row."""
    pep, rec = mapped.peptide, mapped.receptor
    per_pose = np.empty((mapped.n_poses, pep_idx.size))
    for p in range(mapped.n_poses):
        counts = count_atom_pairs_within(
            pep.coords[p],
            pep.res_index,
            len(pep.residues),
            rec.coords[p],
            rec.res_index,
            len(rec.residues),
            cutoff,
        )
        per_pose[p] = counts[pep_idx, rec_idx]
    return np.median(per_pose, axis=0) if pep_idx.size else np.zeros(0)


def _partial_vs_role(partial: PartialResidue, other: RoleAtoms, n_poses: int) -> np.ndarray:
    """``(n_poses, n_other_res)`` min distances from a partially mapped residue; NaN where it is absent."""
    n_other = len(other.residues)
    out = np.full((n_poses, n_other), np.nan)
    for p in range(n_poses):
        coords = partial.coords_per_pose[p]
        if coords is None or len(coords) == 0:
            continue
        res = np.zeros(len(coords), dtype=np.intp)
        out[p] = residue_min_distances(coords, res, 1, other.coords[p], other.res_index, n_other)[0]
    return out


def _partial_vs_partial(a: PartialResidue, b: PartialResidue, n_poses: int) -> np.ndarray:
    out = np.full(n_poses, np.nan)
    for p in range(n_poses):
        ca, cb = a.coords_per_pose[p], b.coords_per_pose[p]
        if ca is None or cb is None or len(ca) == 0 or len(cb) == 0:
            continue
        diff = ca[:, None, :] - cb[None, :, :]
        out[p] = float(np.sqrt(np.einsum("ijk,ijk->ij", diff, diff)).min())
    return out


def _unmapped_rows(
    mapped: MappedCase, radius: float
) -> list[tuple[str, str, np.ndarray, list[str]]]:
    """Candidate pairs that involve a partially mapped residue: ``(pep_id, rec_id, distances, reasons)``."""
    rows: list[tuple[str, str, np.ndarray, list[str]]] = []
    pep_partial = [r for r in mapped.partial if r.role == "peptide"]
    rec_partial = [r for r in mapped.partial if r.role == "receptor"]
    with np.errstate(invalid="ignore"):
        for part in pep_partial:
            d = _partial_vs_role(part, mapped.receptor, mapped.n_poses)
            for j in np.flatnonzero((d <= radius).any(axis=0)):
                rows.append(
                    (
                        part.key.id,
                        mapped.receptor.residues[int(j)].id,
                        d[:, j].copy(),
                        [part.reason],
                    )
                )
        for part in rec_partial:
            d = _partial_vs_role(part, mapped.peptide, mapped.n_poses)
            for i in np.flatnonzero((d <= radius).any(axis=0)):
                rows.append(
                    (mapped.peptide.residues[int(i)].id, part.key.id, d[:, i].copy(), [part.reason])
                )
        for a in pep_partial:
            for b in rec_partial:
                d = _partial_vs_partial(a, b, mapped.n_poses)
                if (d <= radius).any():
                    rows.append((a.key.id, b.key.id, d, sorted({a.reason, b.reason})))
    rows.sort(key=lambda row: (row[0], row[1]))
    return rows


def featurize(
    mapped: MappedCase, roles: Roles, *, c_star_A: float, radius_A: float = 8.0
) -> PairTable:
    """Return one row per candidate pair with the five distances and all ``FEATURE_COLUMNS``.

    Rows with ``status == "ok"`` come first, ordered by peptide then receptor residue;
    rows that involve a partially mapped residue follow with ``status == "unmapped"`` and
    NaN features. ``k_label`` / ``k8`` count the poses whose distance is ``<=`` the cutoff
    (a pose where the pair cannot be measured does not count).

    Raises ``ValueError`` unless ``0 < c_star_A <= radius_A`` (equality is allowed). Reason:
    a row exists iff ``d_p <= radius_A`` in some pose, while ``k_label`` and the pose
    agreement count ``d_p <= c_star_A``. With ``c_star_A <= radius_A`` every contact is a
    candidate, so ``k_label <= k8`` on every row and no contact is missing from the table.
    With ``c_star_A > radius_A`` a pair at ``radius_A < d_p <= c_star_A`` in every pose is a
    contact in all poses by the cutoff and still has no row, and a row can show
    ``k_label > k8``: the table would contradict itself, so it is not built.
    """
    if not 0.0 < c_star_A <= radius_A:  # also refuses NaN, which compares false
        raise ValueError(
            f"c_star_A must be positive and must not exceed radius_A "
            f"(got c_star_A={c_star_A}, radius_A={radius_A})"
        )
    n_poses = mapped.n_poses
    pep_idx, rec_idx, dist = candidate_distance_table(mapped, radius_A)
    n_ok = pep_idx.size

    k_label = (dist <= c_star_A).sum(axis=1).astype(np.int64)
    k8 = (dist <= radius_A).sum(axis=1).astype(np.int64)
    dmin = dist.min(axis=1) if n_ok else np.zeros(0)
    dmax = dist.max(axis=1) if n_ok else np.zeros(0)
    dmed = np.median(dist, axis=1) if n_ok else np.zeros(0)
    rank1 = (
        dist[:, mapped.rank1_pose].copy()
        if (mapped.rank1_pose is not None and n_ok)
        else np.full(n_ok, np.nan)
    )
    seq_dist, clen_med, clen_rng = closure_features(mapped, roles)

    ring = np.stack([seq_dist, clen_med, clen_rng])[:, pep_idx]
    if len(roles.peptide_chains) > 1:
        ring[:] = np.nan
    missing = np.isnan(ring).any(axis=0)
    near = ~missing & (ring[0] <= NEAR_CLOSURE_MAX_STEPS)
    features: dict[str, np.ndarray] = {
        "n_heavy_pep": np.bincount(mapped.peptide.res_index)[pep_idx],
        "n_heavy_rec": np.bincount(mapped.receptor.res_index)[rec_idx],
        "ring_seq_dist": ring[0],
        "ring_len_median_A": ring[1],
        "ring_len_range_A": ring[2],
        "ring_feature_missing": missing,
        "near_closure_x_range": np.where(near, dmax - dmin, 0.0),
        "k_label_frac": k_label / n_poses,
        "k8_frac": k8 / n_poses,
        "min_distance_A": dmin,
        "median_distance_A": dmed,
        "max_distance_A": dmax,
        "range_distance_A": dmax - dmin,
        "rank1_distance_A": rank1,
        "n_atom_pairs_cstar_median": _atom_pair_counts(mapped, pep_idx, rec_idx, c_star_A),
        "seq_dist_to_closure": seq_dist[pep_idx] if n_ok else np.zeros(0),
        "closure_len_median_A": clen_med[pep_idx] if n_ok else np.zeros(0),
        "closure_len_range_A": clen_rng[pep_idx] if n_ok else np.zeros(0),
    }
    assert set(features) == set(FEATURE_COLUMNS)

    peptide_ids = [mapped.peptide.residues[int(i)].id for i in pep_idx]
    receptor_ids = [mapped.receptor.residues[int(j)].id for j in rec_idx]
    status = ["ok"] * n_ok
    reasons: list[list[str]] = [[] for _ in range(n_ok)]

    extra = _unmapped_rows(mapped, radius_A)
    if extra:
        extra_dist = np.vstack([row[2] for row in extra])
        with np.errstate(invalid="ignore"):
            extra_k_label = (extra_dist <= c_star_A).sum(axis=1).astype(np.int64)
            extra_k8 = (extra_dist <= radius_A).sum(axis=1).astype(np.int64)
        dist = np.vstack([dist, extra_dist]) if n_ok else extra_dist
        k_label = np.concatenate([k_label, extra_k_label])
        k8 = np.concatenate([k8, extra_k8])
        pad = np.full(len(extra), np.nan)
        features = {
            name: np.concatenate([np.asarray(col, dtype=np.float64), pad])
            for name, col in features.items()
        }
        peptide_ids += [row[0] for row in extra]
        receptor_ids += [row[1] for row in extra]
        status += ["unmapped"] * len(extra)
        reasons += [row[3] for row in extra]

    return PairTable(
        peptide_ids=peptide_ids,
        receptor_ids=receptor_ids,
        distances=dist.reshape(len(peptide_ids), n_poses),
        k_label=k_label,
        k8=k8,
        features={name: np.asarray(features[name], dtype=np.float64) for name in FEATURE_COLUMNS},
        status=status,
        reason_codes=reasons,
        c_star_A=c_star_A,
        candidate_radius_A=radius_A,
        n_poses=n_poses,
    )
