"""predict/score.py: raw score -> calibrated probability -> mean over bundle members.

Definitions under test, for one row with feature vector ``f``:

* feature scorer:   ``s = f[name]``
* logistic scorer:  ``s = intercept + sum_j coef_j * (f_j - mean_j) / scale_j``  (a logit;
  no sigmoid is applied, the calibrator maps the logit)
* calibrator with knots ``(x_k, y_k)``: linear interpolation between neighbouring knots,
  ``y_0`` below ``x_0`` and ``y_K`` above ``x_K``; those two cases set ``out_of_range``
* ``p = mean over members of calibrator_m(s_m)``; ``out_of_range`` if any member clipped
* a NaN in a feature that a member's scorer uses makes ``p`` NaN (never a number)

The expected values below were worked out by hand; the arithmetic is in the comments.
"""

from __future__ import annotations

import numpy as np
import pytest

from ringpepcert.contracts import (
    Bundle,
    BundleMember,
    FeatureScorer,
    IsotonicCalibrator,
    LogisticScorer,
)
from ringpepcert.predict import score_pairs
from ringpepcert.predict.score import calibrate, raw_scores
from ringpepcert.types import FEATURE_COLUMNS, PairTable


def test_v2_imputation_and_finite_values():
    member = BundleMember(
        scorer=LogisticScorer(intercept=0, coef=[1, 1], mean=[0, 0], scale=[1, 1]),
        calibrator=IsotonicCalibrator(x=[0, 10], y=[0, 1]),
    )
    payload = _bundle(["k_label_frac", "k8_frac"], [member]).model_dump()
    scorer = payload["members"][0]["scorer"]
    assert "fill" not in scorer
    scorer["fill"] = [None, 2]
    with pytest.raises(ValueError, match="v1"):
        Bundle.model_validate(payload)
    payload.update(
        schema_version="ringpepcert.bundle.v2",
        feature_schema="ringpepcert.pairs.v2",
        features=["k_label_frac", "ring_seq_dist"],
    )
    bundle = Bundle.model_validate(payload)
    table = _table(k_label_frac=[1, 1, 1, np.nan], ring_seq_dist=[np.nan, 3, np.inf, 1])
    p, _ = score_pairs(table, bundle)
    np.testing.assert_allclose(p, [0.3, 0.4, np.nan, np.nan])
    assert np.isnan(table.features["ring_seq_dist"][0])
    for invalid in ([1, 2], [None], [None, None], None, [None, np.inf]):
        scorer["fill"] = invalid
        with pytest.raises(ValueError):
            Bundle.model_validate(payload)


def _table(**columns: list[float]) -> PairTable:
    """A pair table whose listed feature columns are given; the others are NaN."""
    n = len(next(iter(columns.values())))
    features = {name: np.full(n, np.nan) for name in FEATURE_COLUMNS}
    for name, values in columns.items():
        assert name in features, name
        features[name] = np.asarray(values, dtype=np.float64)
    return PairTable(
        peptide_ids=[f"P:{i + 1}:ALA" for i in range(n)],
        receptor_ids=["R:1:GLY"] * n,
        distances=np.full((n, 5), 3.0),
        k_label=np.full(n, 5, dtype=np.int64),
        k8=np.full(n, 5, dtype=np.int64),
        features=features,
        status=["ok"] * n,
        reason_codes=[[] for _ in range(n)],
        c_star_A=4.5,
        candidate_radius_A=8.0,
        n_poses=5,
    )


def _bundle(features: list[str], members: list[BundleMember]) -> Bundle:
    return Bundle(
        bundle_id="unit-test-fixture",
        bundle_kind="synthetic_fixture",
        label_basis="not_applicable",
        notice="unit test bundle",
        engines=["synthetic-fixture"],
        c_star_A=4.5,
        features=features,
        members=members,
        created="2026-12-08",
    )


def _feature_member(feature: str, x: list[float], y: list[float]) -> BundleMember:
    return BundleMember(
        scorer=FeatureScorer(feature=feature), calibrator=IsotonicCalibrator(x=x, y=y)
    )


def test_calibrate_interpolates_clips_and_flags() -> None:
    cal = IsotonicCalibrator(x=[0.0, 1.0, 2.0], y=[0.1, 0.5, 0.9])
    #               mid    mid    knot   below  above  first  last   missing
    raw = np.array([0.5, 1.5, 1.0, -1.0, 3.0, 0.0, 2.0, np.nan])
    p, out_of_range = calibrate(raw, cal)
    np.testing.assert_allclose(p[:7], [0.3, 0.7, 0.5, 0.1, 0.9, 0.1, 0.9], rtol=0, atol=1e-15)
    assert np.isnan(p[7])
    # On a boundary knot the score is inside the calibrated range; NaN is not "out of range".
    assert out_of_range.tolist() == [False, False, False, True, True, False, False, False]
    assert out_of_range.dtype == np.bool_


def test_calibrate_flat_segments_stay_flat() -> None:
    # An isotonic fit has plateaus (pooled blocks); inside one the output is constant.
    cal = IsotonicCalibrator(x=[0.0, 1.0, 2.0, 3.0], y=[0.2, 0.2, 0.6, 0.6])
    p, out_of_range = calibrate(np.array([0.25, 1.0, 1.5, 2.75]), cal)
    np.testing.assert_allclose(p, [0.2, 0.2, 0.4, 0.6], rtol=0, atol=1e-15)
    assert not out_of_range.any()


def test_feature_scorer_hand_computed() -> None:
    # B2-style bundle: raw score k_label / 5, one knot per possible value.
    x = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    y = [0.02, 0.10, 0.30, 0.55, 0.80, 0.95]
    bundle = _bundle(["k_label_frac"], [_feature_member("k_label_frac", x, y)])
    fracs = [k / 5 for k in range(6)]
    table = _table(k_label_frac=[*fracs, 0.3])

    assert raw_scores(table, bundle, 0).tolist() == [*fracs, 0.3]
    p, out_of_range = score_pairs(table, bundle)
    # At a knot the knot value; 0.3 is midway between the knots 0.2 and 0.4: (0.10 + 0.30) / 2.
    np.testing.assert_allclose(p, [*y, 0.20], rtol=0, atol=1e-12)
    assert not out_of_range.any()


def test_logistic_scorer_hand_computed() -> None:
    scorer = LogisticScorer(intercept=0.5, coef=[-1.0, 2.0], mean=[5.0, 0.5], scale=[2.0, 0.25])
    cal = IsotonicCalibrator(x=[-4.0, 0.0, 6.0], y=[0.0, 0.5, 0.8])
    bundle = _bundle(["min_distance_A", "k8_frac"], [BundleMember(scorer=scorer, calibrator=cal)])
    table = _table(min_distance_A=[3.0, 7.0, 1.0], k8_frac=[1.0, 0.5, 1.0])
    # row 0: z = ((3-5)/2, (1-0.5)/0.25) = (-1, 2);  s = 0.5 + 1 + 4 = 5.5
    #        p = 0.5 + (5.5 - 0)/(6 - 0) * (0.8 - 0.5) = 0.775
    # row 1: z = (1, 0);  s = 0.5 - 1 + 0 = -0.5
    #        p = 0.0 + (-0.5 + 4)/(0 + 4) * (0.5 - 0.0) = 0.4375
    # row 2: z = (-2, 2); s = 0.5 + 2 + 4 = 6.5 > 6 -> clipped to the last knot, p = 0.8
    np.testing.assert_allclose(raw_scores(table, bundle, 0), [5.5, -0.5, 6.5], rtol=0, atol=1e-12)
    p, out_of_range = score_pairs(table, bundle)
    np.testing.assert_allclose(p, [0.775, 0.4375, 0.8], rtol=0, atol=1e-12)
    assert out_of_range.tolist() == [False, False, True]


def test_members_are_averaged_and_any_clip_is_flagged() -> None:
    bundle = _bundle(
        ["k_label_frac"],
        [
            _feature_member("k_label_frac", [0.0, 1.0], [0.0, 1.0]),
            _feature_member("k_label_frac", [0.2, 0.8], [0.3, 0.9]),
        ],
    )
    table = _table(k_label_frac=[0.0, 0.4, 1.0])
    # member 1: 0.0, 0.4, 1.0            (identity, nothing clipped)
    # member 2: 0.3 (clipped), 0.5, 0.9 (clipped);  0.4 -> 0.3 + (0.2/0.6) * 0.6 = 0.5
    # mean:     0.15, 0.45, 0.95
    p, out_of_range = score_pairs(table, bundle)
    np.testing.assert_allclose(p, [0.15, 0.45, 0.95], rtol=0, atol=1e-12)
    assert out_of_range.tolist() == [True, False, True]
    assert ((p >= 0.0) & (p <= 1.0)).all()


def test_nan_feature_gives_nan_probability() -> None:
    identity = ([0.0, 1.0], [0.0, 1.0])
    logistic = BundleMember(
        scorer=LogisticScorer(intercept=0.0, coef=[1.0, 0.0], mean=[0.0, 0.0], scale=[1.0, 1.0]),
        calibrator=IsotonicCalibrator(x=[-1.0, 1.0], y=[0.0, 1.0]),
    )
    features = ["k_label_frac", "rank1_distance_A"]
    table = _table(k_label_frac=[0.4, np.nan, 0.4], rank1_distance_A=[3.0, 3.0, np.nan])

    # A feature scorer needs its own feature only: rank1_distance_A may be missing.
    p, out_of_range = score_pairs(
        table, _bundle(features, [_feature_member("k_label_frac", *identity)])
    )
    assert p[0] == pytest.approx(0.4)
    assert np.isnan(p[1])
    assert p[2] == pytest.approx(0.4)
    assert not out_of_range.any()

    # A logistic scorer uses every listed feature, so a NaN in any of them gives NaN, also
    # where the coefficient is 0 (0 * NaN is NaN): no value is silently imputed.
    p, out_of_range = score_pairs(table, _bundle(features, [logistic]))
    assert p[0] == pytest.approx(0.7)  # logit 0.4 on x = [-1, 1] -> 0.7
    assert np.isnan(p[1:]).all()
    assert not out_of_range.any()

    # One member without a value leaves the row without a value: the mean is not taken
    # over the members that happen to be available.
    two = _bundle(
        features,
        [
            _feature_member("k_label_frac", *identity),
            _feature_member("rank1_distance_A", [0.0, 10.0], [1.0, 1.0]),
        ],
    )
    p, _ = score_pairs(table, two)
    assert p[0] == pytest.approx(0.7)  # (0.4 + 1.0) / 2
    assert np.isnan(p[1:]).all()


def test_empty_table_scores_to_empty_arrays() -> None:
    bundle = _bundle(["k_label_frac"], [_feature_member("k_label_frac", [0.0, 1.0], [0.0, 1.0])])
    p, out_of_range = score_pairs(_table(k_label_frac=[]), bundle)
    assert p.shape == (0,)
    assert out_of_range.shape == (0,)
    assert out_of_range.dtype == np.bool_
