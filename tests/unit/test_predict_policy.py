"""predict/policy.py: which candidate pairs get a probability and which are withheld.

The rule that matters most: a pair is either *scored* (it has a finite ``p_contact`` in
[0, 1]) or *withheld* (it has reason codes and no probability field at all). Each row of
the pair table ends up in exactly one of the two lists. Checks are applied in this order:
mapping status, no bundle, minimum observed poses, NaN probability, out-of-range policy.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from pydantic import ValidationError

from ringpepcert.contracts import (
    FLAG_OUT_OF_CALIBRATION_RANGE,
    FLAG_ROLES_INFERRED,
    REASON_MISSING_FEATURE,
    REASON_MISSING_POSE_ATOMS,
    REASON_NO_COMPATIBLE_BUNDLE,
    REASON_POLICY_MIN_POSES,
    Bundle,
    BundleMember,
    BundlePolicy,
    FeatureScorer,
    IsotonicCalibrator,
    ScoredContact,
    WithheldContact,
)
from ringpepcert.predict import split_scored_withheld
from ringpepcert.types import FEATURE_COLUMNS, PairTable

C_STAR = 4.5
RADIUS = 8.0
NAN = math.nan


def _table(
    distances: list[list[float]],
    *,
    status: list[str] | None = None,
    reasons: list[list[str]] | None = None,
    rank1: list[float] | None = None,
) -> PairTable:
    """A pair table with k counts and distance features derived from ``distances`` (NaN-aware)."""
    dist = np.asarray(distances, dtype=np.float64).reshape(-1, 5)
    n = dist.shape[0]
    with np.errstate(invalid="ignore"):
        k_label = (dist <= C_STAR).sum(axis=1).astype(np.int64)
        k8 = (dist <= RADIUS).sum(axis=1).astype(np.int64)
    features = {name: np.full(n, np.nan) for name in FEATURE_COLUMNS}
    features["k_label_frac"] = k_label / 5
    features["k8_frac"] = k8 / 5
    if n:
        features["min_distance_A"] = np.nanmin(dist, axis=1)
        features["median_distance_A"] = np.nanmedian(dist, axis=1)
        features["max_distance_A"] = np.nanmax(dist, axis=1)
    if rank1 is not None:
        features["rank1_distance_A"] = np.asarray(rank1, dtype=np.float64)
    return PairTable(
        peptide_ids=[f"P:{i + 1}:ALA" for i in range(n)],
        receptor_ids=[f"R:{i + 1}:GLY" for i in range(n)],
        distances=dist,
        k_label=k_label,
        k8=k8,
        features=features,
        status=status or ["ok"] * n,
        reason_codes=reasons or [[] for _ in range(n)],
        c_star_A=C_STAR,
        candidate_radius_A=RADIUS,
        n_poses=5,
    )


def _bundle(**policy: int | bool) -> Bundle:
    return Bundle(
        bundle_id="unit-test-fixture",
        bundle_kind="synthetic_fixture",
        label_basis="not_applicable",
        notice="unit test bundle",
        engines=["synthetic-fixture"],
        c_star_A=C_STAR,
        features=["k_label_frac"],
        members=[
            BundleMember(
                scorer=FeatureScorer(feature="k_label_frac"),
                calibrator=IsotonicCalibrator(x=[0.0, 1.0], y=[0.0, 1.0]),
            )
        ],
        policy=BundlePolicy(**policy),
        created="2026-12-08",
    )


# Five rows that take the five different exits of the policy:
#   0 scored   1 scored with a clipped score   2 NaN probability   3 unmapped   4 scored
MIXED = [
    [3.0, 3.5, 4.5, 8.0, 9.0],
    [3.0, 3.0, 3.0, 3.0, 3.0],
    [5.0, 5.0, 5.0, 5.0, 5.0],
    [4.0, 4.0, NAN, 4.0, 6.0],
    [7.0, 7.5, 8.0, 8.5, 9.5],
]
MIXED_STATUS = ["ok", "ok", "ok", "unmapped", "ok"]
MIXED_REASONS = [[], [], [], [REASON_MISSING_POSE_ATOMS], []]
MIXED_P = np.array([0.6, 1.0, NAN, NAN, 0.123456789])
MIXED_OUT_OF_RANGE = np.array([False, True, False, False, False])


def _mixed_table() -> PairTable:
    return _table(
        MIXED, status=MIXED_STATUS, reasons=MIXED_REASONS, rank1=[3.5, 3.0, 5.0, NAN, NAN]
    )


def _pairs(rows: list[ScoredContact] | list[WithheldContact]) -> list[tuple[str, str]]:
    return [(r.peptide_residue_id, r.receptor_residue_id) for r in rows]


@pytest.mark.regression
def test_regression_scored_always_has_probability_withheld_never() -> None:
    table = _mixed_table()
    all_pairs = list(zip(table.peptide_ids, table.receptor_ids, strict=True))

    # The contract itself: no probability field on a withheld row, a required one on a scored row.
    assert "p_contact" not in WithheldContact.model_fields
    assert ScoredContact.model_fields["p_contact"].is_required()
    ids = {"peptide_residue_id": "P:1:ALA", "receptor_residue_id": "R:1:GLY"}
    with pytest.raises(ValidationError):
        WithheldContact(**ids, status="unscorable", reason_codes=["x"], p_contact=0.5)
    for bad in (NAN, -0.01, 1.01):
        with pytest.raises(ValidationError):
            ScoredContact(
                **ids, p_contact=bad, k_label=1, k8=1, min_distance_A=3.0, median_distance_A=3.0
            )

    # With a bundle: every row lands in exactly one list.
    scored, withheld = split_scored_withheld(table, MIXED_P, MIXED_OUT_OF_RANGE, _bundle())
    assert _pairs(scored) == [all_pairs[0], all_pairs[1], all_pairs[4]]
    assert _pairs(withheld) == [all_pairs[2], all_pairs[3]]
    for row in scored:
        assert math.isfinite(row.p_contact)
        assert 0.0 <= row.p_contact <= 1.0
    for row in withheld:
        assert "p_contact" not in row.model_dump()
        assert row.reason_codes

    # Without a bundle (evidence-only run): nothing is scored, whatever arrays are passed.
    for p, out_of_range in ((None, None), (MIXED_P, MIXED_OUT_OF_RANGE), (np.full(5, 0.9), None)):
        scored, withheld = split_scored_withheld(table, p, out_of_range, None)
        assert scored == []
        assert _pairs(withheld) == all_pairs
        assert [w.status for w in withheld] == [
            "unscorable",
            "unscorable",
            "unscorable",
            "unmapped",
            "unscorable",
        ]
        assert [w.reason_codes for w in withheld] == [
            [REASON_NO_COMPATIBLE_BUNDLE],
            [REASON_NO_COMPATIBLE_BUNDLE],
            [REASON_NO_COMPATIBLE_BUNDLE],
            [REASON_MISSING_POSE_ATOMS],  # the mapping reason is kept
            [REASON_NO_COMPATIBLE_BUNDLE],
        ]
        # The evidence is still reported: pose support and the median distance. For the
        # unmapped row the median is over the four poses where the pair can be measured.
        assert [w.k_label for w in withheld] == [3, 5, 0, 3, 0]
        assert [w.k8 for w in withheld] == [4, 5, 5, 4, 3]
        assert [w.median_distance_A for w in withheld] == [4.5, 3.0, 5.0, 4.0, 8.0]
        assert all("p_contact" not in w.model_dump() for w in withheld)


def test_scored_row_values_and_flags() -> None:
    table = _mixed_table()
    scored, _ = split_scored_withheld(table, MIXED_P, MIXED_OUT_OF_RANGE, _bundle())
    first, clipped, last = scored

    assert first.model_dump() == {
        "peptide_residue_id": "P:1:ALA",
        "receptor_residue_id": "R:1:GLY",
        "p_contact": 0.6,
        "k_label": 3,
        "k8": 4,
        "min_distance_A": 3.0,
        "median_distance_A": 4.5,
        "rank1_distance_A": 3.5,
        "flags": [],
    }
    # Clipped to the calibrated range but not withheld (default policy): flagged.
    assert clipped.p_contact == 1.0
    assert clipped.flags == [FLAG_OUT_OF_CALIBRATION_RANGE]
    # Six decimals for the probability; a missing rank-1 distance is None, not NaN.
    assert last.p_contact == 0.123457
    assert last.rank1_distance_A is None
    assert (last.k_label, last.k8, last.min_distance_A, last.median_distance_A) == (0, 3, 7.0, 8.0)


def test_row_flags_are_attached_to_every_scored_row() -> None:
    table = _mixed_table()
    scored, withheld = split_scored_withheld(
        table, MIXED_P, MIXED_OUT_OF_RANGE, _bundle(), row_flags=[FLAG_ROLES_INFERRED]
    )
    assert [s.flags for s in scored] == [
        [FLAG_ROLES_INFERRED],
        [FLAG_ROLES_INFERRED, FLAG_OUT_OF_CALIBRATION_RANGE],
        [FLAG_ROLES_INFERRED],
    ]
    scored[0].flags.append("local edit")
    assert scored[2].flags == [FLAG_ROLES_INFERRED]  # rows do not share one list
    assert all("flags" not in w.model_dump() for w in withheld)


def test_out_of_range_is_a_flag_by_default_and_withheld_on_request() -> None:
    table = _mixed_table()
    scored, withheld = split_scored_withheld(
        table, MIXED_P, MIXED_OUT_OF_RANGE, _bundle(withhold_out_of_range=True)
    )
    assert _pairs(scored) == [("P:1:ALA", "R:1:GLY"), ("P:5:ALA", "R:5:GLY")]
    assert all(s.flags == [] for s in scored)
    by_pair = {w.peptide_residue_id: w for w in withheld}
    assert set(by_pair) == {"P:2:ALA", "P:3:ALA", "P:4:ALA"}
    assert by_pair["P:2:ALA"].status == "withheld_by_policy"
    assert by_pair["P:2:ALA"].reason_codes == [FLAG_OUT_OF_CALIBRATION_RANGE]
    assert (by_pair["P:2:ALA"].k_label, by_pair["P:2:ALA"].median_distance_A) == (5, 3.0)

    # No out_of_range array means nothing was clipped.
    scored, _ = split_scored_withheld(table, MIXED_P, None, _bundle(withhold_out_of_range=True))
    assert len(scored) == 3
    assert all(s.flags == [] for s in scored)


def test_nan_probability_is_withheld_as_missing_feature() -> None:
    table = _mixed_table()
    _, withheld = split_scored_withheld(table, MIXED_P, MIXED_OUT_OF_RANGE, _bundle())
    missing = withheld[0]
    assert missing.peptide_residue_id == "P:3:ALA"
    assert missing.status == "unscorable"
    assert missing.reason_codes == [REASON_MISSING_FEATURE]
    assert (missing.k_label, missing.k8, missing.median_distance_A) == (0, 5, 5.0)


def test_min_poses_policy() -> None:
    # A mapped row whose pair can be measured in four poses only.
    table = _table([[3.0, 3.0, NAN, 3.0, 3.0], [3.0] * 5])
    p = np.array([0.8, 0.8])
    clear = np.array([False, False])

    scored, withheld = split_scored_withheld(table, p, clear, _bundle())  # default: all 5
    assert _pairs(scored) == [("P:2:ALA", "R:2:GLY")]
    assert _pairs(withheld) == [("P:1:ALA", "R:1:GLY")]
    assert withheld[0].status == "withheld_by_policy"
    assert withheld[0].reason_codes == [REASON_POLICY_MIN_POSES]
    assert (withheld[0].k_label, withheld[0].k8, withheld[0].median_distance_A) == (4, 4, 3.0)

    scored, withheld = split_scored_withheld(table, p, clear, _bundle(min_poses_required=4))
    assert len(scored) == 2
    assert withheld == []

    # The pose-count rule is checked before the probability: the reason names the policy.
    _, withheld = split_scored_withheld(table, np.array([NAN, 0.8]), clear, _bundle())
    assert withheld[0].reason_codes == [REASON_POLICY_MIN_POSES]


def test_empty_table_gives_two_empty_lists() -> None:
    table = _table([])
    assert split_scored_withheld(table, np.zeros(0), np.zeros(0, dtype=bool), _bundle()) == ([], [])
    assert split_scored_withheld(table, None, None, None) == ([], [])
