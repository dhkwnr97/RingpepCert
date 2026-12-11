"""Out-of-fold isotonic calibration with group-wise folds, and calibrator export."""

from __future__ import annotations

from collections import Counter

import numpy as np
import pytest

from ringpepcert.contracts import IsotonicCalibrator
from ringpepcert.predict.score import calibrate
from ringpepcert.research.calibration import (
    fit_isotonic,
    group_folds,
    oof_isotonic,
    to_calibrator,
)

pytestmark = pytest.mark.research


def test_fit_isotonic_weighted_pooling_hand_value() -> None:
    # Levels 0 -> y=1 (weight 1) and 1 -> y=0 (weight 3) violate monotonicity and are
    # pooled to the weighted mean (1*1 + 3*0) / 4 = 0.25. Unweighted, the pool is 0.5.
    weighted = fit_isotonic([0.0, 1.0], [1, 0], sample_weight=[1.0, 3.0])
    np.testing.assert_allclose(weighted.predict([0.0, 1.0]), [0.25, 0.25], atol=1e-15)
    plain = fit_isotonic([0.0, 1.0], [1, 0])
    np.testing.assert_allclose(plain.predict([0.0, 1.0]), [0.5, 0.5], atol=1e-15)
    with pytest.raises(ValueError, match="NaN"):
        fit_isotonic([0.0, np.nan], [0, 1])


def test_group_folds_deterministic_balanced_and_order_free() -> None:
    groups = [f"g{i:02d}" for i in range(11)]
    folds = group_folds(groups, n_splits=5, seed=7)
    assert folds == group_folds(list(reversed(groups)) * 3, n_splits=5, seed=7)
    assert sorted(Counter(folds.values()).values()) == [2, 2, 2, 2, 3]
    assert folds != group_folds(groups, n_splits=5, seed=8)
    with pytest.raises(ValueError, match="cannot fill"):
        group_folds(groups[:4], n_splits=5, seed=7)


def test_oof_never_uses_the_rows_own_group() -> None:
    """Group "odd" has labels opposite to every other group.

    Elsewhere score 0 -> y=0 and score 1 -> y=1 without exception. In "odd" it is reversed.
    A calibrator fitted without "odd" maps 0 -> 0 and 1 -> 1 exactly, so the out-of-fold
    prediction of each "odd" row is exactly 1 - y. Any use of the group's own rows would
    move these predictions away from 0 and 1.
    """
    groups: list[str] = []
    score: list[float] = []
    y: list[int] = []
    for g in ["odd", *[f"g{i}" for i in range(9)]]:
        for s in (0.0, 0.0, 1.0, 1.0):
            groups.append(g)
            score.append(s)
            y.append(int(s) if g != "odd" else 1 - int(s))
    result = oof_isotonic(score, y, groups, n_splits=5, seed=3)

    group_arr = np.array(groups)
    y_arr = np.array(y, dtype=float)
    odd = group_arr == "odd"
    np.testing.assert_array_equal(result.p[odd], 1.0 - y_arr[odd])

    # Rows held out together with "odd" are also predicted without it: exact 0 and 1.
    same_fold = (result.fold == result.fold_of_group["odd"]) & ~odd
    np.testing.assert_array_equal(result.p[same_fold], y_arr[same_fold])
    # Every other fold was trained with "odd" in it, so its predictions are pulled inwards.
    other = result.fold != result.fold_of_group["odd"]
    assert other.any()
    assert ((result.p[other] > 0.0) & (result.p[other] < 1.0)).all()

    # One fold per group, and each row is held out exactly once.
    assert all(len(set(result.fold[group_arr == g])) == 1 for g in set(groups))
    assert not np.isnan(result.p).any()
    assert result.single_class_folds == ()
    assert not result.out_of_range.any()


def test_oof_flags_single_class_training_and_out_of_range_scores() -> None:
    # Fold 0 holds g0, fold 1 holds g1 (given, not drawn).
    # Held out g0: trained on g1 only, labels all 0 -> constant 0, flagged single-class;
    #              scores 0.0 and 1.0 lie outside the training range [0.4, 0.6] -> out of range.
    # Held out g1: trained on g0, (0 -> 0, 1 -> 1) -> linear, so p = score = 0.4, 0.6.
    result = oof_isotonic(
        [0.0, 1.0, 0.4, 0.6],
        [0, 1, 0, 0],
        ["g0", "g0", "g1", "g1"],
        seed=0,
        fold_of_group={"g0": 0, "g1": 1},
    )
    np.testing.assert_allclose(result.p, [0.0, 0.0, 0.4, 0.6], atol=1e-15)
    assert result.single_class_folds == (0,)
    assert result.out_of_range.tolist() == [True, True, False, False]


def test_export_reproduces_sklearn_to_1e12() -> None:
    rng = np.random.default_rng(20261208)
    score = np.round(rng.normal(size=400), 1)  # many ties
    y = (rng.random(400) < 1.0 / (1.0 + np.exp(-2.0 * score))).astype(float)
    weight = rng.random(400) + 0.1
    fitted = fit_isotonic(score, y, weight)
    calibrator = to_calibrator(fitted)

    assert isinstance(calibrator, IsotonicCalibrator)
    assert (np.diff(calibrator.x) > 0).all()
    grid = np.concatenate([np.linspace(-6.0, 6.0, 20001), score])  # includes out-of-range
    exported, out_of_range = calibrate(grid, calibrator)
    assert np.max(np.abs(exported - fitted.predict(grid))) <= 1e-12
    assert out_of_range[0] and out_of_range[20000] and not out_of_range[-400:].any()


def test_export_single_unique_score_is_widened_to_two_knots() -> None:
    fitted = fit_isotonic([0.4, 0.4, 0.4, 0.4], [0, 1, 1, 1])
    assert fitted.X_thresholds_.size == 1
    calibrator = to_calibrator(fitted)
    assert len(calibrator.x) == 2 and calibrator.x[0] == 0.4 and calibrator.x[1] > 0.4
    p, out_of_range = calibrate(np.array([0.0, 0.4, 0.9]), calibrator)
    np.testing.assert_allclose(p, [0.75, 0.75, 0.75], atol=1e-15)
    assert out_of_range.tolist() == [True, False, True]


def test_export_refuses_settings_other_than_the_registered_ones() -> None:
    from sklearn.isotonic import IsotonicRegression

    not_clip = IsotonicRegression(out_of_bounds="nan").fit([0.0, 1.0], [0.0, 1.0])
    with pytest.raises(ValueError, match="clip"):
        to_calibrator(not_clip)
    single = IsotonicRegression(out_of_bounds="clip").fit(
        np.array([0.0, 1.0], dtype=np.float32), np.array([0.0, 1.0], dtype=np.float32)
    )
    with pytest.raises(ValueError, match="float32"):
        to_calibrator(single)


def test_group_folds_refuses_mixed_id_types() -> None:
    """research-ids-1: one split group must not be dealt as two groups.

    ``1`` and ``"1"`` are different Python values, and so are ``"1"`` and ``" 1"``. Dealt
    as two groups they can land in two folds; the rows of one would then be used to fit
    the calibrator that predicts the other, although they belong to one split group. The
    old code raised an accidental TypeError for the first pair (sorting int and str) and
    accepted the second.

    The fold assignment must not depend on the type of the id column either: the groups
    1..55 get the same folds as integers, as floats and as text, because the ids are put
    in the order of their text form before the seeded shuffle. (Sorted as given, integers
    are in numeric order and text in lexicographic order, "10" < "2", and the seed 20261205
    dealt 44 of the 55 groups differently.)
    """
    with pytest.raises(ValueError, match="mixes integer and text values"):
        group_folds([1, "1", 2, 3, 4, 5], n_splits=5, seed=7)
    with pytest.raises(ValueError, match="two spellings of one id"):
        group_folds(["1", " 1", "2", "3", "4", "5"], n_splits=5, seed=7)
    with pytest.raises(ValueError, match="missing group id"):
        group_folds(["1", None, "2", "3", "4", "5"], n_splits=5, seed=7)

    as_int = group_folds(list(range(1, 56)), n_splits=5, seed=20261205)
    as_text = group_folds([str(i) for i in range(1, 56)], n_splits=5, seed=20261205)
    as_float = group_folds([float(i) for i in range(1, 56)], n_splits=5, seed=20261205)
    assert {str(g): f for g, f in as_int.items()} == as_text
    assert {str(int(g)): f for g, f in as_float.items()} == as_text
    assert sorted(Counter(as_text.values()).values()) == [11, 11, 11, 11, 11]

    # The same refusal on both paths of oof_isotonic: drawn folds and a given assignment.
    score, y = [0.0, 1.0, 0.0, 1.0], [0, 1, 0, 1]
    with pytest.raises(ValueError, match="mixes integer and text values"):
        oof_isotonic(score, y, [1, 1, "1", "1"], seed=0, fold_of_group={1: 0, "1": 1})
    with pytest.raises(ValueError, match="two spellings of one id"):
        oof_isotonic(score, y, ["1", "1", " 1", " 1"], seed=0, fold_of_group={"1": 0, " 1": 1})
    with pytest.raises(ValueError, match="mixes integer and text values"):
        oof_isotonic(score * 3, y * 3, [1, 1, "1", "1", 2, 2, 3, 3, 4, 4, 5, 5], seed=0)


def test_oof_score_is_not_the_score_of_the_refitted_calibrator() -> None:
    """What the out-of-fold Brier score estimates, on numbers small enough to check by hand.

    Two groups, one case each, every row with the same raw score 0.2: group "a" has the
    labels 1, 1, 0 (rate 2/3) and group "b" the labels 1, 0, 0 (rate 1/3). Both classes
    occur in each group, so neither fold trains on a single class.

    Out of fold: "a" is predicted by the fit on "b", the constant 1/3; "b" by the fit on
    "a", the constant 2/3. Squared errors: "a" (2/3)^2, (2/3)^2, (1/3)^2 -> mean 1/3;
    "b" (1/3)^2, (2/3)^2, (2/3)^2 -> mean 1/3. Hierarchical (one case per group) Brier
    = 1/3.

    Refitted on all six rows, as a bundle stores it: the constant 1/2, with in-sample
    Brier 1/4. The two numbers answer different questions: 1/3 is how the procedure does
    on a group it has not seen when fitted on the other group; 1/4 is the stored
    calibrator on its own training rows. Neither is the score of the stored calibrator on
    unseen groups, which these data cannot give.
    """
    score = [0.2] * 6
    y = [1, 1, 0, 1, 0, 0]
    groups = ["a", "a", "a", "b", "b", "b"]
    result = oof_isotonic(score, y, groups, seed=0, fold_of_group={"a": 0, "b": 1})
    np.testing.assert_allclose(result.p, [1 / 3] * 3 + [2 / 3] * 3, atol=1e-15)
    assert result.single_class_folds == ()
    oof_brier = float(np.mean((result.p - np.array(y)) ** 2))
    assert oof_brier == pytest.approx(1 / 3, abs=1e-15)

    refitted = fit_isotonic(score, y)
    in_sample = float(np.mean((refitted.predict(score) - np.array(y)) ** 2))
    assert refitted.predict([0.2])[0] == pytest.approx(0.5, abs=1e-15)
    assert in_sample == pytest.approx(0.25, abs=1e-15)


def test_single_class_fold_prediction_ignores_the_scores() -> None:
    """Why a single-class fold is undetermined: its predictions are a function of labels only.

    Group "pos" holds every positive row. Held out, it is predicted by a fit on "neg"
    alone, where every label is 0: the fit is the constant 0 whatever the scores are. The
    squared errors of the "pos" rows are y^2, that is 1, 1, 0 for labels 1, 1, 0, with
    the mean 2/3. Changing the scores of the held-out rows (second call) changes nothing,
    so this number does not measure how well the score predicts contact.
    """
    y = [1, 1, 0, 0, 0, 0]
    groups = ["pos", "pos", "pos", "neg", "neg", "neg"]
    folds = {"pos": 0, "neg": 1}
    first = oof_isotonic([1.0, 0.8, 0.0, 0.2, 0.4, 0.0], y, groups, seed=0, fold_of_group=folds)
    second = oof_isotonic([0.0, 0.2, 1.0, 0.2, 0.4, 0.0], y, groups, seed=0, fold_of_group=folds)
    assert first.single_class_folds == (0,)
    np.testing.assert_array_equal(first.p[:3], [0.0, 0.0, 0.0])
    np.testing.assert_array_equal(second.p[:3], first.p[:3])
    assert float(np.mean((first.p[:3] - np.array(y[:3])) ** 2)) == pytest.approx(2 / 3)
