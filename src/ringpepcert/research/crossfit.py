"""Group cross-fitting for tabular predictors. No data access in the fitting functions."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

from .calibration import fit_isotonic, to_calibrator
from .logistic import fit, preprocess
from .metrics import hierarchical_weights


@dataclass
class Sample:
    x: np.ndarray
    y: np.ndarray
    w: np.ndarray
    fold: np.ndarray
    names: list[str]


def sample(frame, names, allocation):
    w = hierarchical_weights(frame)
    f = frame.group_id.map(allocation)
    if f.isna().any() or set(f) != set(allocation.values()):
        raise ValueError("Invalid allocation or missing fold")
    y = frame.y.to_numpy(dtype=float)
    return Sample(frame[names].to_numpy(dtype=float), y, w, f.to_numpy(dtype=int), names)


def calibrator(scores, y, w):
    if np.unique(y).size != 2:
        raise ValueError("Single class in calibration fold")
    return fit_isotonic(scores, y, w)


def tuning_predictions(data, spec):
    """Two disjoint held-out folds per fit. Swap calibration and validation to reuse the fit."""
    folds = range(spec["n_inner_folds"])
    grid = spec["lambda_grid"]
    predictions = np.zeros((len(grid), len(data.y)))
    max_gradient = 0.0
    for a, b in combinations(folds, 2):
        left, right = data.fold == a, data.fold == b
        train = ~(left | right)
        y, w = data.y[train], data.w[train]
        scaling = preprocess(data.x[train], w, data.names, spec)
        z = scaling.apply(data.x)
        xtrain = np.ascontiguousarray(z[train])
        xl, xr = z[left], z[right]
        for i, penalty in enumerate(grid):
            theta, residual = fit(xtrain, y, w, penalty, spec["tuning"]["gradient_inf_norm_lt"])
            max_gradient = max(max_gradient, residual)
            sl = theta[0] + xl @ theta[1:]
            sr = theta[0] + xr @ theta[1:]
            predictions[i, left] += calibrator(sr, data.y[right], data.w[right]).predict(sl)
            predictions[i, right] += calibrator(sl, data.y[left], data.w[left]).predict(sr)
    return predictions / (len(folds) - 1), max_gradient


def choose_penalty(data, spec):
    probs, gradient = tuning_predictions(data, spec)
    losses = (probs - data.y) ** 2 @ data.w
    grid = np.asarray(spec["lambda_grid"])
    best = float(grid[losses <= losses.min() + spec["tuning"]["tie_tolerance"]].max())
    return best, losses.tolist(), gradient


def member_scores(data, xvalid, arm, spec, penalty, k):
    """A single calibrated member. Only its own calibration subset is passed to isotonic."""
    cal = data.fold == k
    train = ~cal
    options = spec["arms"][arm]
    kind = options["kind"]
    record = {"member": int(k), "cal_rows": int(cal.sum()), "fit_rows": 0}
    if kind in ("logistic", "hist_gradient_boosting"):
        x, y, w = data.x[train], data.y[train], data.w[train]
        if np.unique(y).size != 2:
            raise ValueError("Single class in training fold")
        transform = preprocess(x, w, data.names, spec)
        record.update(
            fit_rows=len(x),
            fill=transform.fill,
            mean=transform.mean.tolist(),
            scale=transform.scale.tolist(),
        )
        fit_x = transform.apply(x)
        cal_x = transform.apply(data.x[cal])
        val_x = transform.apply(xvalid)
        if kind == "logistic":
            theta, resid = fit(fit_x, y, w, penalty, spec["tuning"]["gradient_inf_norm_lt"])
            record.update(intercept=float(theta[0]), coef=theta[1:].tolist(), gradient=resid)
            raw = theta[0] + val_x @ theta[1:]
            calibration = theta[0] + cal_x @ theta[1:]
        else:
            params = {
                p: options[p]
                for p in (
                    "max_depth",
                    "max_iter",
                    "learning_rate",
                    "early_stopping",
                    "random_state",
                )
            }
            tree = HistGradientBoostingClassifier(**params).fit(fit_x, y, sample_weight=w / w.sum())
            calibration = tree.decision_function(cal_x)
            raw = tree.decision_function(val_x)
    else:
        raw = xvalid[:, 0]
        calibration = data.x[cal, 0]
    model = calibrator(calibration, data.y[cal], data.w[cal])
    record["calibrator"] = to_calibrator(model).model_dump()
    return raw, model.predict(raw), (raw < model.X_min_) | (raw > model.X_max_), record


def fit_arm(train, valid, arm, spec, allocation, *, final=False):
    if not final and set(train.group_id) & set(valid.group_id):
        raise ValueError("Validation groups overlap training")
    opts = spec["arms"][arm]
    names = opts["features"]
    if arm == "B1":

        def b1(frame):
            d = frame.rank1_distance_A
            if not np.isfinite(d).all():
                raise ValueError("Missing rank-1 distance")
            return frame.assign(rank1_distance_A=-np.where(d <= opts["search_A"], d, opts["cap_A"]))

        train, valid = b1(train), b1(valid)
    if opts["calibration"] == "single":
        allocation = dict.fromkeys(train.group_id, 0)
    data = sample(train, names, allocation)
    xvalid = valid[names].to_numpy(dtype=float)
    selected = None
    tuning = []
    gradient = None
    if opts["kind"] == "logistic":
        selected, tuning, gradient = choose_penalty(data, spec)
    predictions = []
    models = []
    for k in sorted(set(allocation.values())):
        raw, p, clipped, record = member_scores(data, xvalid, arm, spec, selected, k)
        record["cal_groups"] = sorted(g for g, f in allocation.items() if f == k)
        record["fit_groups"] = sorted(g for g, f in allocation.items() if f != k)
        models.append(record)
        predictions.append(
            pd.DataFrame(
                dict(
                    row_id=valid.row_id.to_numpy(),
                    member=k,
                    raw_score=raw,
                    p_member=p,
                    clipped=clipped,
                )
            )
        )
    members = pd.concat(predictions, ignore_index=True)
    result = valid[["row_id", "case_pdb", "case_chain", "group_id"]].reset_index(drop=True)
    result["p"] = np.mean([frame.p_member.to_numpy() for frame in predictions], axis=0)
    result["out_of_range"] = np.any([frame.clipped.to_numpy() for frame in predictions], axis=0)
    result["n_members"] = len(models)
    if not result.p.between(0, 1).all():
        raise ValueError("Invalid prediction")
    return (
        result,
        members,
        dict(
            arm=arm,
            features=names,
            selected=selected,
            losses=tuning,
            max_tuning_gradient=gradient,
            models=models,
        ),
    )
