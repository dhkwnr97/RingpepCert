"""Isotonic calibration: out-of-fold fitting with group-wise folds, and export to a bundle.

Registered setting (docs/02_gates_statistics_v3.md section 4, ``configs/gonogo.yaml``
``baselines``): ``IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1)`` fitted on
the training groups of a grouped 5-fold over the DEV split groups and applied to the
held-out groups.

Why out of fold, and why by group. An isotonic fit on ``n`` distinct scores has up to
``n`` free levels, so in-sample calibrated predictions are optimistic. Holding out single
rows would not help: pairs of one case share poses and cases of one group share a
receptor family, so a held-out row would still be predicted from its own group. The fold
unit is therefore the split group, the unit of independence of the whole evaluation. Each
row gets exactly one prediction, from a calibrator that saw no row of the row's group.

How groups are assigned to the five folds. The documents do not say; the registered gate
run (``scripts/gates/g3_headroom.py``, 2026-12-06) used scikit-learn ``GroupKFold(5)``
without shuffling, which balances rows per fold and uses no seed. Two assignments are
available here:

* ``gate_group_kfold``: that assignment, reproduced exactly (the B2 baseline that P3/P4
  compare against is the gate's, so its folds must be the gate's);
* ``group_folds``: the unique group ids, sorted by their text form, shuffled with
  ``numpy.random.default_rng(seed)`` and dealt round-robin, which balances the number of
  groups per fold (not rows).

Either result, or a frozen ``fold_manifest.csv`` (P3-2), is passed to ``oof_isotonic``
through ``fold_of_group``; without it ``oof_isotonic`` draws ``group_folds``.

What the out-of-fold score is an estimate of. Let ``A`` be the fitting procedure (weighted
isotonic regression of the label on the raw score). Row ``j`` of a group in fold ``f`` is
predicted by ``A`` applied to the rows of all other folds, so the out-of-fold Brier score
estimates the expected score, on a group that took no part in the fit, of *a calibrator
that* ``A`` *produces from about (K - 1) / K of the groups*. It is a statement about the
procedure. It is not the score of any one calibrator: K different calibrators made the
predictions, and the calibrator a bundle ships is a further one, refitted on all rows
(``bundle_builder``), that was never applied to a row it had not seen. Being fitted on
more groups, the shipped calibrator is usually no worse than the out-of-fold figure
suggests, but nothing guarantees that and the figure is not a bound. The estimate also
depends on the fold assignment (the seed), assumes that groups are exchangeable, and says
nothing about cases outside the population the rows were drawn from (other engines or
conditions, the TEST split).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.model_selection import GroupKFold

from ..contracts import IsotonicCalibrator
from ..predict.score import calibrate
from .metrics import check_labels, distinct_ids
from .splits import group_key

EXPORT_TOLERANCE = 1e-12
_INTEGER = re.compile(r"-?[0-9]+")


def _scores(score: object) -> np.ndarray:
    # float64 on purpose: scikit-learn keeps float32 input as float32, and a float32 fit
    # cannot be reproduced to 1e-12 by the float64 inference code.
    out = np.asarray(score, dtype=np.float64)
    if out.ndim != 1:
        raise ValueError("score must be one-dimensional")
    if not np.isfinite(out).all():
        raise ValueError("score holds NaN or infinite values; calibrate scorable rows only")
    return out


def _weights(sample_weight: object | None, n: int) -> np.ndarray | None:
    if sample_weight is None:
        return None
    out = np.asarray(sample_weight, dtype=np.float64)
    if out.shape != (n,) or not np.isfinite(out).all() or (out < 0).any():
        raise ValueError("sample_weight must be finite, non-negative, one entry per row")
    return out


def fit_isotonic(
    score: object, y: object, sample_weight: object | None = None
) -> IsotonicRegression:
    """Fit the registered isotonic calibrator on ``(score, y)``.

    Weighted isotonic regression minimises ``sum_i w_i (f(s_i) - y_i)^2`` over
    non-decreasing ``f``. Rows with equal score are first replaced by their weighted mean
    label; adjacent levels that violate monotonicity are pooled to their weighted mean.
    The result does not change when all weights are multiplied by a constant.
    """
    s = _scores(score)
    labels = check_labels(y)
    if s.size == 0 or s.shape != labels.shape:
        raise ValueError("score and y must be non-empty and of equal length")
    weight = _weights(sample_weight, s.size)
    if weight is not None and not (weight > 0).any():
        raise ValueError("all sample weights are zero")
    model = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0, increasing=True)
    return model.fit(s, labels, sample_weight=weight)


def group_folds(groups: object, *, n_splits: int = 5, seed: int) -> dict[object, int]:
    """Assign every group to one of ``n_splits`` folds; fold sizes differ by at most one group.

    Deterministic for a given set of group ids and seed; the row order does not matter.

    The ids are put in the order of their text form (``splits.group_key``) before they are
    shuffled, so the assignment does not depend on the type of the column: the groups
    ``1..55`` get the same folds whether the ids arrive as integers or as text. (Sorting
    the raw values would order integers numerically and text lexicographically, ``2 < 10``
    but ``"10" < "2"``, and the same seed would then deal the same groups differently.)

    Raises ``ValueError`` when the ids mix kinds of values or when two distinct ids have
    the same text form (``1`` and ``"1"``, ``"1"`` and ``" 1"``). Such a pair is one split
    group written in two ways; dealt as two groups it can land in two folds, and its rows
    would then calibrate each other, which is the leak the grouped folds exist to prevent.
    The keys of the result are the ids as given.
    """
    ordered = sorted(distinct_ids(groups, "group id", canonical=group_key), key=group_key)
    if n_splits < 2:
        raise ValueError("n_splits must be at least 2")
    if len(ordered) < n_splits:
        raise ValueError(
            f"{len(ordered)} group(s) cannot fill {n_splits} folds; every fold needs a group"
        )
    order = np.random.default_rng(seed).permutation(len(ordered))
    return {ordered[int(g)]: position % n_splits for position, g in enumerate(order)}


def gate_group_kfold(groups: object, *, n_splits: int = 5) -> dict[object, int]:
    """The fold of every group under the registered gate procedure; no seed is involved.

    ``scripts/gates/g3_headroom.py`` (the run that recorded B2 = 0.068094) called
    ``GroupKFold(n_splits=5).split(x, y, groups=group_id)`` on the rows of the comparison
    set, with ``group_id`` read by pandas as integers, and held out the ``k``-th test set
    in fold ``k``. This function makes the same call and returns ``{group: k}``, keyed by
    the ids as given.

    The algorithm of the non-shuffling ``GroupKFold`` (scikit-learn 1.9.1,
    ``model_selection/_split.py``; ``shuffle`` exists since 1.6 and defaults to False):

    1. ``unique_groups = numpy.unique(groups)`` (sorted) and ``n_g`` = rows of group ``g``;
    2. order the groups by ``n_g`` descending: a stable ascending argsort of the counts,
       reversed, so groups with equal counts come in *descending* order of their id;
    3. give each group, in that order, to the fold with the fewest rows so far (the
       lowest fold index on a tie).

    The row order does not matter, only the row count per group and the order of the ids.
    That order is why the ids are converted to integers first: ``numpy.unique`` sorts text
    lexicographically (``"10" < "2"``) and integers numerically (``2 < 10``), so two
    groups of equal size can swap folds when the ids arrive as text, as they do from the
    split file. Ids that are not integers (after ``splits.group_key``) raise
    ``ValueError``: the gate had none, and any other order would not be the gate's.

    Example (hand-derived; ``tests/research/test_b2_registered_procedure.py``): groups
    1..6 with 5, 4, 3, 2, 2, 1 rows and ``n_splits = 3``. Order 1, 2, 3, 5, 4, 6 (4 and 5
    tie, 5 comes first). Fold totals: 1 -> fold 0 (5, 0, 0); 2 -> 1 (5, 4, 0); 3 -> 2
    (5, 4, 3); 5 -> 2 (5, 4, 5); 4 -> 1 (5, 6, 5); 6 -> 0 (6, 6, 5, tie of folds 0 and 2
    goes to 0). Result {1: 0, 2: 1, 3: 2, 4: 1, 5: 2, 6: 0}.
    """
    given = pd.Series(groups).to_numpy(dtype=object)
    if given.size == 0:
        raise ValueError("no rows")
    distinct_ids(given, "group id", canonical=group_key)
    as_int = np.empty(given.size, dtype=np.int64)
    for i, value in enumerate(given.tolist()):
        text = group_key(value)
        if not _INTEGER.fullmatch(text):
            raise ValueError(
                f"group id {value!r} is not an integer; the gate's GroupKFold ordered integer "
                "group ids, and another order of the ids can give other folds"
            )
        as_int[i] = int(text)
    n_groups = np.unique(as_int).size
    if n_splits < 2 or n_groups < n_splits:
        raise ValueError(f"{n_groups} group(s) cannot fill {n_splits} folds (n_splits >= 2)")
    placeholder = np.zeros((given.size, 1))
    folds: dict[object, int] = {}
    for k, (_, test) in enumerate(GroupKFold(n_splits=n_splits).split(placeholder, groups=as_int)):
        for g in set(given[test].tolist()):
            folds[g] = k
    return folds


@dataclass(frozen=True)
class OofIsotonic:
    """Out-of-fold calibrated predictions, aligned with the input rows."""

    p: np.ndarray  # (n,) calibrated probability from the calibrator that excluded the row's fold
    fold: np.ndarray  # (n,) fold in which the row was held out
    out_of_range: np.ndarray  # (n,) score outside the score range of the training folds (clipped)
    fold_of_group: dict[object, int]
    calibrators: dict[int, IsotonicRegression]  # fold -> calibrator fitted without that fold
    single_class_folds: tuple[int, ...]  # folds whose training rows held one label value only


def oof_isotonic(
    score: object,
    y: object,
    groups: object,
    *,
    n_splits: int = 5,
    seed: int,
    sample_weight: object | None = None,
    fold_of_group: Mapping[object, int] | None = None,
) -> OofIsotonic:
    """Out-of-fold isotonic calibration with whole groups held out.

    For each fold ``f`` the calibrator is fitted on all rows whose group is in another
    fold and applied to the rows of fold ``f``. No row of a group is ever used to fit the
    calibrator that predicts that group.

    ``sample_weight`` (for example ``metrics.hierarchical_weights``) is restricted to the
    training rows of each fold. Because whole groups are kept or removed, the relative
    weights of the remaining rows are still the hierarchical ones.

    Flags instead of silent output (docs/02_gates_statistics_v3.md section 5):
    ``out_of_range`` marks held-out scores outside the training score range, where the
    prediction is the clipped end value; ``single_class_folds`` lists folds whose training
    labels were all 0 or all 1.

    Why such a fold leaves its part of the score undetermined. If every training label of
    fold ``f`` equals ``c``, the least-squares non-decreasing fit is the constant ``c``
    whatever the scores are, so every held-out row of the fold is predicted ``c`` and its
    squared error is ``(c - y)^2``: 0 where ``y = c`` and 1 elsewhere. The fold's
    contribution to a Brier score is then the (weighted) share of held-out labels that
    differ from ``c``. That number is a function of the labels alone; the scores of the
    held-out rows do not enter it, so it does not measure how well the calibrated score
    predicts contact. (When the whole table has both classes, all rows of the other class
    sit in fold ``f``, so the constant is wrong exactly there.) A score that averages such
    a fold with the others mixes a calibration result with a label count. This function
    still returns the predictions and names the folds; the caller must not report a score
    over them as an out-of-fold calibration result (the bundle script stops).

    The group ids must be of one kind and one spelling per group (``metrics.distinct_ids``
    under ``splits.group_key``); ``1`` and ``"1"`` in one column raise ``ValueError``.
    """
    s = _scores(score)
    labels = check_labels(y)
    group_arr = pd.Series(groups).to_numpy(dtype=object)
    if not (s.shape == labels.shape == group_arr.shape) or s.size == 0:
        raise ValueError("score, y and groups must be non-empty and of equal length")
    # Refused on both paths (drawn folds and a given fold_of_group): one group written in
    # two ways must not be treated as two groups.
    distinct_ids(group_arr, "group id", canonical=group_key)
    weight = _weights(sample_weight, s.size)

    if fold_of_group is None:
        assignment = group_folds(group_arr, n_splits=n_splits, seed=seed)
    else:
        assignment = {g: int(f) for g, f in fold_of_group.items()}
        absent = sorted({g for g in group_arr.tolist() if g not in assignment}, key=str)
        if absent:
            raise ValueError(f"fold_of_group lacks group(s): {absent[:10]}")
    fold = np.array([assignment[g] for g in group_arr.tolist()], dtype=np.int64)
    folds = sorted(set(fold.tolist()))
    if len(folds) < 2:
        raise ValueError("out-of-fold calibration needs at least 2 folds with rows")

    p = np.full(s.size, np.nan)
    out_of_range = np.zeros(s.size, dtype=bool)
    calibrators: dict[int, IsotonicRegression] = {}
    single_class: list[int] = []
    for f in folds:
        held = fold == f
        train = ~held
        if weight is not None:
            train = train & (weight > 0)
            if not train.any():
                raise ValueError(f"fold {f}: every training row has zero weight")
        if np.unique(labels[train]).size < 2:
            single_class.append(f)
        model = fit_isotonic(s[train], labels[train], None if weight is None else weight[train])
        p[held] = model.predict(s[held])
        out_of_range[held] = (s[held] < model.X_min_) | (s[held] > model.X_max_)
        calibrators[f] = model
    used = {g: assignment[g] for g in sorted(set(group_arr.tolist()), key=str)}
    return OofIsotonic(
        p=np.clip(p, 0.0, 1.0),
        fold=fold,
        out_of_range=out_of_range,
        fold_of_group=used,
        calibrators=calibrators,
        single_class_folds=tuple(single_class),
    )


def _merge_duplicate_x(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Collapse knots that share one x into a single knot carrying their mean y.

    scikit-learn already returns unique thresholds; this keeps the export valid if a
    future version does not. The caller's dense-grid check decides whether the collapsed
    map is still the fitted one.
    """
    unique_x, inverse = np.unique(x, return_inverse=True)
    if unique_x.size == x.size:
        return x, y
    sums = np.bincount(inverse, weights=y, minlength=unique_x.size)
    return unique_x, sums / np.bincount(inverse, minlength=unique_x.size)


def to_calibrator(fitted: IsotonicRegression) -> IsotonicCalibrator:
    """Export a fitted isotonic regression as the knots of a bundle calibrator.

    A fitted ``IsotonicRegression`` predicts by linear interpolation between
    ``(X_thresholds_, y_thresholds_)`` after clipping the input to
    ``[X_min_, X_max_]``. The inference code does ``numpy.interp`` on the stored knots,
    which interpolates linearly and returns the end values outside the knot range, so
    storing the thresholds reproduces the fitted map without scikit-learn.

    A fit with one unique score has a single threshold and predicts a constant. The
    contract needs two strictly increasing knots, so the knot is widened to
    ``[x0, nextafter(x0, +inf)]`` with the same y: the map stays constant, and
    ``out_of_calibration_range`` still fires for every score other than ``x0`` (and its
    immediate float neighbour).

    Before returning, the exported knots are evaluated through ``predict.score.calibrate``
    on a dense grid (knots, midpoints, and points beyond both ends) and compared with
    ``fitted.predict``; a difference above 1e-12 raises ``ValueError``.
    """
    if getattr(fitted, "out_of_bounds", None) != "clip":
        raise ValueError('the registered setting is out_of_bounds="clip"; refit with it')
    if not hasattr(fitted, "X_thresholds_"):
        raise ValueError("the isotonic regression is not fitted")
    if not fitted.increasing_:
        raise ValueError("a bundle calibrator must be non-decreasing")
    x = np.asarray(fitted.X_thresholds_)
    y = np.asarray(fitted.y_thresholds_)
    if x.dtype != np.float64 or y.dtype != np.float64:
        raise ValueError("the isotonic regression was fitted in float32; refit on float64 scores")

    x, y = _merge_duplicate_x(x, y)
    if x.size == 1:
        x = np.array([x[0], np.nextafter(x[0], np.inf)])
        y = np.array([y[0], y[0]])
    y = np.clip(y, 0.0, 1.0)
    calibrator = IsotonicCalibrator(x=x.tolist(), y=y.tolist())

    lo, hi = float(x[0]), float(x[-1])
    pad = max(1.0, hi - lo)
    grid = np.concatenate(
        [np.linspace(lo - pad, hi + pad, 4001), x, (x[:-1] + x[1:]) / 2.0, [lo - pad, hi + pad]]
    )
    exported, _ = calibrate(grid, calibrator)
    worst = float(np.max(np.abs(exported - fitted.predict(grid))))
    if not worst <= EXPORT_TOLERANCE:
        raise ValueError(
            f"exported knots differ from the fitted calibrator by {worst:.3e} "
            f"(tolerance {EXPORT_TOLERANCE:.0e})"
        )
    return calibrator
