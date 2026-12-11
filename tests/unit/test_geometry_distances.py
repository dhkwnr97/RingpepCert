"""geometry/distances.py: residue x residue minimum distances and atom-pair counts in one pose.

Definition under test. For residues ``i`` (side a) and ``j`` (side b) with atom sets
``A_i`` and ``B_j``::

    D[i, j] = min over (a in A_i, b in B_j) of ||a - b||        (inf if a set is empty)
    C[i, j] = #{(a, b) in A_i x B_j : ||a - b|| <= cutoff}     (0 if a set is empty)

The reference is a plain double loop over atoms, so the chunking, the sort of the b atoms
by residue and the ``reduceat`` grouping are checked against something with none of them.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from ringpepcert.geometry import distances
from ringpepcert.geometry.distances import count_atom_pairs_within, residue_min_distances


def _brute_force(
    coords_a: np.ndarray,
    res_a: np.ndarray,
    n_res_a: int,
    coords_b: np.ndarray,
    res_b: np.ndarray,
    n_res_b: int,
    cutoff: float,
) -> tuple[np.ndarray, np.ndarray]:
    dmin = np.full((n_res_a, n_res_b), np.inf)
    count = np.zeros((n_res_a, n_res_b), dtype=np.int64)
    for a, ra in zip(coords_a, res_a, strict=True):
        for b, rb in zip(coords_b, res_b, strict=True):
            d = math.sqrt(sum((float(a[k]) - float(b[k])) ** 2 for k in range(3)))
            dmin[ra, rb] = min(dmin[ra, rb], d)
            count[ra, rb] += d <= cutoff
    return dmin, count


def _random_case(seed: int) -> tuple[np.ndarray, np.ndarray, int, np.ndarray, np.ndarray, int]:
    """Uneven atom counts, atoms of one residue not contiguous on side b, one empty residue per side."""
    rng = np.random.default_rng(seed)
    res_a = np.repeat([0, 1, 3, 4], [1, 4, 2, 6])  # residue 2 of 5 has no atoms
    res_b = rng.permutation(np.repeat([0, 2, 3, 4, 5], [3, 1, 5, 2, 4]))  # residue 1 of 6 has none
    coords_a = rng.uniform(-6.0, 6.0, size=(res_a.size, 3))
    coords_b = rng.uniform(-6.0, 6.0, size=(res_b.size, 3))
    return coords_a, res_a, 5, coords_b, res_b, 6


def test_three_four_five_triangle_is_exactly_five() -> None:
    # 3^2 + 4^2 = 25 and sqrt(25) are exact in binary64, so equality is exact, not approximate.
    out = residue_min_distances(
        np.array([[0.0, 0.0, 0.0]]), np.array([0]), 1, np.array([[3.0, 4.0, 0.0]]), np.array([0]), 1
    )
    assert out.shape == (1, 1)
    assert out[0, 0] == 5.0


@pytest.mark.parametrize("block_elements", [7, 40, 2_000_000])
def test_min_distances_and_counts_equal_brute_force(
    monkeypatch: pytest.MonkeyPatch, block_elements: int
) -> None:
    # Side b has 15 atoms, so a block budget of 7 gives one a-atom per block and 40 gives
    # two: the 13 a-atoms (and the 4 atoms of residue 1) are then split across blocks.
    monkeypatch.setattr(distances, "_MAX_BLOCK_ELEMENTS", block_elements)
    case = _random_case(seed=20261207)
    expected_min, expected_count = _brute_force(*case, cutoff=4.5)

    got_min = residue_min_distances(*case)
    got_count = count_atom_pairs_within(*case, 4.5)

    assert got_min.shape == (5, 6)
    finite = np.isfinite(expected_min)
    assert np.array_equal(np.isfinite(got_min), finite)
    np.testing.assert_allclose(got_min[finite], expected_min[finite], rtol=1e-12, atol=0.0)
    assert np.array_equal(got_count, expected_count)
    assert expected_count.sum() > 0  # the case does exercise the counting branch


def test_residue_without_atoms_gives_inf_and_zero_count() -> None:
    case = _random_case(seed=1)
    got_min = residue_min_distances(*case)
    got_count = count_atom_pairs_within(*case, 100.0)
    assert np.isinf(got_min[2, :]).all()  # side a, residue 2
    assert np.isinf(got_min[:, 1]).all()  # side b, residue 1
    assert np.isfinite(np.delete(np.delete(got_min, 2, axis=0), 1, axis=1)).all()
    assert (got_count[2, :] == 0).all()
    assert (got_count[:, 1] == 0).all()

    empty = np.zeros((0, 3))
    none = np.zeros(0, dtype=np.intp)
    one = np.zeros((1, 3))
    assert np.isinf(residue_min_distances(empty, none, 2, one, np.array([0]), 1)).all()
    assert residue_min_distances(one, np.array([0]), 1, empty, none, 3).shape == (1, 3)
    assert (count_atom_pairs_within(empty, none, 2, one, np.array([0]), 1, 5.0) == 0).all()


def test_count_atom_pairs_within_boundary_is_inclusive() -> None:
    # Distances from the origin: 4.5 and 4.5 + 2**-10 (residue 0), 4.5 and 4.4 (residue 1).
    # 4.5 and 4.5 + 2**-10 and their squares are exact in binary64, so the comparison with
    # the cutoff tests the operator (<= versus <), not rounding.
    a = np.array([[0.0, 0.0, 0.0]])
    b = np.array([[4.5, 0.0, 0.0], [4.5 + 2.0**-10, 0.0, 0.0], [0.0, -4.5, 0.0], [0.0, 0.0, 4.4]])
    res_b = np.array([0, 0, 1, 1])
    counts = count_atom_pairs_within(a, np.array([0]), 1, b, res_b, 2, 4.5)
    assert counts.tolist() == [[1, 2]]
    assert counts.dtype == np.int64


def test_residue_index_out_of_range_is_rejected() -> None:
    one = np.zeros((1, 3))
    with pytest.raises(ValueError, match="out of range"):
        residue_min_distances(one, np.array([1]), 1, one, np.array([0]), 1)
    with pytest.raises(ValueError, match="out of range"):
        residue_min_distances(one, np.array([0]), 1, one, np.array([2]), 2)
    with pytest.raises(ValueError, match="out of range"):
        count_atom_pairs_within(one, np.array([0]), 1, one, np.array([-1]), 1, 4.5)
