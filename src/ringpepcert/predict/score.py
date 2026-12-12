"""Turn pair features into calibrated probabilities with a model bundle.

Pure numpy: a bundle stores coefficients and isotonic knots as JSON arrays, so inference
needs neither scikit-learn nor pickles.
"""

from __future__ import annotations

import numpy as np

from ..contracts import Bundle, FeatureScorer, IsotonicCalibrator, LogisticScorer
from ..types import PairTable


def calibrate(raw: np.ndarray, cal: IsotonicCalibrator) -> tuple[np.ndarray, np.ndarray]:
    """Apply a piecewise-linear monotone map; return ``(p, out_of_range)``.

    Scores outside ``[x[0], x[-1]]`` are clipped to the end values (the registered
    isotonic setting ``out_of_bounds="clip"``) and flagged. NaN stays NaN.
    """
    x = np.asarray(cal.x, dtype=np.float64)
    y = np.asarray(cal.y, dtype=np.float64)
    raw = np.asarray(raw, dtype=np.float64)
    out_of_range = (raw < x[0]) | (raw > x[-1])  # False for NaN
    p = np.interp(raw, x, y)  # clips at both ends
    p = np.where(np.isnan(raw), np.nan, p)
    return np.clip(p, 0.0, 1.0), out_of_range


def _feature_matrix(table: PairTable, names: list[str]) -> np.ndarray:
    missing = [n for n in names if n not in table.features]
    if missing:
        raise KeyError(f"pair table lacks feature columns: {missing}")
    if not names:
        return np.zeros((len(table), 0))
    return np.column_stack([np.asarray(table.features[n], dtype=np.float64) for n in names])


def raw_scores(table: PairTable, bundle: Bundle, member_index: int) -> np.ndarray:
    scorer = bundle.members[member_index].scorer
    if isinstance(scorer, FeatureScorer):
        values = np.asarray(table.features[scorer.feature], dtype=np.float64)
        return np.where(np.isfinite(values), values, np.nan)
    assert isinstance(scorer, LogisticScorer)
    x = _feature_matrix(table, bundle.features)
    if scorer.fill is not None:
        # Match the column-major research design matrix at calibration endpoints.
        x = np.asfortranarray(np.where(np.isnan(x), np.asarray(scorer.fill, dtype=float), x))
    with np.errstate(invalid="ignore", over="ignore"):
        z = (x - np.asarray(scorer.mean)) / np.asarray(scorer.scale)
        raw = scorer.intercept + z @ np.asarray(scorer.coef)
    return np.where(np.isfinite(raw), raw, np.nan)


def score_pairs(table: PairTable, bundle: Bundle) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(p, out_of_range)`` for every row of ``table``.

    ``p`` is the mean over bundle members of each member's calibrated probability, so it
    stays in [0, 1]. A row is NaN when a required feature remains non-finite after imputation. ``out_of_range``
    is True when any member had to clip the row's raw score.
    """
    n = len(table)
    if n == 0:
        return np.zeros(0), np.zeros(0, dtype=bool)
    probs = np.empty((len(bundle.members), n))
    clipped = np.zeros(n, dtype=bool)
    for i, member in enumerate(bundle.members):
        p, oor = calibrate(raw_scores(table, bundle, i), member.calibrator)
        probs[i] = p
        clipped |= oor
    return probs.mean(axis=0), clipped  # mean propagates NaN: one missing member withholds the row
