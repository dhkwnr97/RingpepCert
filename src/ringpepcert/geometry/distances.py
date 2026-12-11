"""Residue-by-residue minimum heavy-atom distances inside one pose.

Distances are computed inside a single pose, so they do not change under a common
rotation or translation of that pose and no alignment between poses is needed. Only
numpy is used: a peptide has a few hundred heavy atoms, so the full peptide x receptor
atom distance block fits in memory when the peptide side is processed in chunks.
"""

from __future__ import annotations

import numpy as np

# Upper bound on (rows x columns) of one distance block; the (m, n, 3) difference
# array then stays near 50 MB.
_MAX_BLOCK_ELEMENTS = 2_000_000


def _column_groups(res_b: np.ndarray, n_res_b: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sort b-atoms by residue; return (order, start offsets of present residues, their residue indices)."""
    order = np.argsort(res_b, kind="stable")
    sorted_res = res_b[order]
    if sorted_res.size == 0:
        return order, np.zeros(0, dtype=np.intp), np.zeros(0, dtype=np.intp)
    if sorted_res[0] < 0 or sorted_res[-1] >= n_res_b:
        raise ValueError("residue index out of range")
    starts = np.flatnonzero(np.r_[True, sorted_res[1:] != sorted_res[:-1]])
    return order, starts, sorted_res[starts]


def _blocks(n_rows: int, n_cols: int) -> range:
    step = max(1, _MAX_BLOCK_ELEMENTS // max(1, n_cols))
    return range(0, n_rows, step)


def _check(coords: np.ndarray, res: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    coords = np.asarray(coords, dtype=np.float64)
    res = np.asarray(res, dtype=np.intp)
    if coords.ndim != 2 or coords.shape[1] != 3 or res.shape != (coords.shape[0],):
        raise ValueError("coords must be (n, 3) and res must be (n,)")
    return coords, res


def residue_min_distances(
    coords_a: np.ndarray,
    res_a: np.ndarray,
    n_res_a: int,
    coords_b: np.ndarray,
    res_b: np.ndarray,
    n_res_b: int,
) -> np.ndarray:
    """Return the ``(n_res_a, n_res_b)`` matrix of minimum atom-atom distances.

    A residue without atoms yields ``inf`` in its row or column, which keeps
    "no atoms observed" apart from "far away".
    """
    coords_a, res_a = _check(coords_a, res_a)
    coords_b, res_b = _check(coords_b, res_b)
    out = np.full((n_res_a, n_res_b), np.inf, dtype=np.float64)
    if coords_a.shape[0] == 0 or coords_b.shape[0] == 0:
        return out
    if res_a.min() < 0 or res_a.max() >= n_res_a:
        raise ValueError("residue index out of range")
    order, starts, present = _column_groups(res_b, n_res_b)
    b_sorted = coords_b[order]
    step = _blocks(coords_a.shape[0], coords_b.shape[0]).step
    for lo in _blocks(coords_a.shape[0], coords_b.shape[0]):
        rows = slice(lo, lo + step)
        diff = coords_a[rows, None, :] - b_sorted[None, :, :]
        dist = np.sqrt(np.einsum("ijk,ijk->ij", diff, diff))
        per_res_b = np.minimum.reduceat(dist, starts, axis=1)  # (m, n_present_b)
        block = np.full((dist.shape[0], n_res_b), np.inf)
        block[:, present] = per_res_b
        np.minimum.at(out, res_a[rows], block)
    return out


def count_atom_pairs_within(
    coords_a: np.ndarray,
    res_a: np.ndarray,
    n_res_a: int,
    coords_b: np.ndarray,
    res_b: np.ndarray,
    n_res_b: int,
    cutoff: float,
) -> np.ndarray:
    """Return the ``(n_res_a, n_res_b)`` count of atom pairs with distance ``<= cutoff``."""
    coords_a, res_a = _check(coords_a, res_a)
    coords_b, res_b = _check(coords_b, res_b)
    out = np.zeros((n_res_a, n_res_b), dtype=np.int64)
    if coords_a.shape[0] == 0 or coords_b.shape[0] == 0:
        return out
    if res_a.min() < 0 or res_a.max() >= n_res_a:
        raise ValueError("residue index out of range")
    order, starts, present = _column_groups(res_b, n_res_b)
    b_sorted = coords_b[order]
    step = _blocks(coords_a.shape[0], coords_b.shape[0]).step
    for lo in _blocks(coords_a.shape[0], coords_b.shape[0]):
        rows = slice(lo, lo + step)
        diff = coords_a[rows, None, :] - b_sorted[None, :, :]
        within = np.sqrt(np.einsum("ijk,ijk->ij", diff, diff)) <= cutoff
        per_res_b = np.add.reduceat(within.astype(np.int64), starts, axis=1)
        block = np.zeros((within.shape[0], n_res_b), dtype=np.int64)
        block[:, present] = per_res_b
        np.add.at(out, res_a[rows], block)
    return out
