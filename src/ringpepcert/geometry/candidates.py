"""Candidate pairs: peptide residue x receptor residue with any pose within the candidate radius."""

from __future__ import annotations

import numpy as np

from ..types import MappedCase
from .distances import residue_min_distances


def pose_distance_stack(mapped: MappedCase) -> np.ndarray:
    """``(n_poses, n_pep_res, n_rec_res)`` minimum heavy-atom distances of the mapped residues."""
    pep, rec = mapped.peptide, mapped.receptor
    n_pep, n_rec = len(pep.residues), len(rec.residues)
    stack = np.full((mapped.n_poses, n_pep, n_rec), np.inf)
    for p in range(mapped.n_poses):
        stack[p] = residue_min_distances(
            pep.coords[p], pep.res_index, n_pep, rec.coords[p], rec.res_index, n_rec
        )
    return stack


def candidate_distance_table(
    mapped: MappedCase, radius: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ``(pep_idx, rec_idx, distances)`` for the union over poses of pairs within ``radius``.

    ``distances`` is ``(n_rows, n_poses)``. A pair that is a candidate because of one pose
    still carries its true distance in the other poses, also when that distance is beyond
    the radius: reading only the radius hits would distort the spread across poses.
    Rows are ordered by ``(pep_idx, rec_idx)``. The boundary is inclusive (``<= radius``).
    """
    stack = pose_distance_stack(mapped)
    mask = (stack <= radius).any(axis=0)
    pep_idx, rec_idx = np.nonzero(mask)  # row-major: sorted by pep, then rec
    distances = stack[:, pep_idx, rec_idx].T.copy()
    return pep_idx.astype(np.intp), rec_idx.astype(np.intp), distances
