"""Fold-local preprocessing and L2 logistic regression with normalized weights."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit


def normalized_weights(weights):
    w = np.asarray(weights, dtype=float)
    if w.ndim != 1 or not len(w) or not np.isfinite(w).all() or (w <= 0).any():
        raise ValueError("Expected finite positive weights")
    return w / w.sum()


def weighted_median(x, weights):
    """First value reaching cumulative mass 1/2, including exact ties."""
    w = normalized_weights(weights)
    if not np.isfinite(x).all() or len(x) != len(w):
        raise ValueError("Invalid median inputs")
    order = np.argsort(x, kind="stable")
    return float(x[order[np.searchsorted(np.cumsum(w[order]), 0.5)]])


@dataclass(frozen=True)
class Scaling:
    fill: list[float | None]
    mean: np.ndarray
    scale: np.ndarray

    def apply(self, x):
        a = np.where(np.isnan(x), np.asarray(self.fill, dtype=float), x)
        if not np.isfinite(a).all():
            raise ValueError("Unsupported missing or infinite feature")
        return (a - self.mean) / self.scale


def preprocess(x, w, names, spec):
    weights = normalized_weights(w)
    data = np.array(x, dtype=float, copy=True)
    if data.shape != (len(w), len(names)) or np.isinf(data).any():
        raise ValueError("Invalid feature matrix")
    fill = [None] * len(names)
    if "ring_feature_missing" in names:
        known = data[:, names.index("ring_feature_missing")] == 0
        for col in spec["impute_columns"]:
            j = names.index(col)
            fill[j] = weighted_median(data[known, j], weights[known])
            data[np.isnan(data[:, j]), j] = fill[j]
    if not np.isfinite(data).all():
        raise ValueError("Non-imputable feature")
    mean = weights @ data
    scale = np.sqrt(weights @ ((data - mean) ** 2))
    scale[scale < spec["tuning"]["scale_floor"]] = 1
    return Scaling(fill, mean, scale)


def objective(theta, z, y, w, penalty):
    """Weighted logistic loss plus lambda/2 times squared slopes, with analytic gradient."""
    slopes = theta[1:]
    logits = z @ slopes + theta[0]
    loss = w @ (np.logaddexp(0, logits) - y * logits) + 0.5 * penalty * (slopes @ slopes)
    error = w * (expit(logits) - y)
    gradient = np.empty_like(theta)
    gradient[0] = error.sum()
    gradient[1:] = z.T @ error + penalty * slopes
    return loss, gradient


def polish(theta, z, y, w, penalty, gradient_tol):
    """Finish a nearly stationary L-BFGS-B solution with the exact Hessian.

    Only accept a step that reduces the infinity norm of the gradient and
    does not increase the loss beyond double precision rounding.
    """
    loss, grad = objective(theta, z, y, w, penalty)
    norm = float(np.max(np.abs(grad)))
    for _ in range(3):
        if norm < gradient_tol:
            break
        p = expit(z @ theta[1:] + theta[0])
        curvature = w * p * (1 - p)
        hessian = np.empty((len(theta), len(theta)))
        hessian[0, 0] = curvature.sum()
        hessian[1:, 0] = hessian[0, 1:] = z.T @ curvature
        hessian[1:, 1:] = z.T @ (curvature[:, None] * z) + penalty * np.eye(z.shape[1])
        new = theta - np.linalg.solve(hessian, grad)
        next_loss, next_grad = objective(new, z, y, w, penalty)
        next_norm = float(np.max(np.abs(next_grad)))
        if not (
            next_norm < norm and next_loss <= loss + 32 * np.finfo(float).eps * max(1, abs(loss))
        ):
            break
        theta, loss, grad, norm = new, next_loss, next_grad, next_norm
    return theta, norm


def fit(z, y, weights, penalty, gradient_tol):
    w = normalized_weights(weights)
    if z.ndim != 2 or y.shape != w.shape or len(z) != len(w) or not np.isfinite(z).all():
        raise ValueError("Invalid logistic inputs")
    if not np.isfinite(penalty) or penalty <= 0 or set(np.unique(y)) != {0, 1}:
        raise ValueError("Need a positive penalty and both classes")
    initial = np.zeros(z.shape[1] + 1)
    initial[0] = logit(w @ y)
    result = minimize(
        objective,
        initial,
        args=(z, y, w, penalty),
        jac=True,
        method="L-BFGS-B",
        options=dict(ftol=0.0, gtol=gradient_tol / 4, maxiter=1000, maxls=50),
    )
    residual = float(np.abs(result.jac).max())
    theta = result.x
    stalled = result.status == 2 and str(result.message).startswith("ABNORMAL")
    if stalled and 0 < residual <= 1e-5:
        # The first optimizer did not converge. Require an independently
        # accepted Newton step, even if its starting residual is small.
        initial_norm = residual
        theta, residual = polish(theta, z, y, w, penalty, min(initial_norm, gradient_tol))
        print(
            f"Newton after line search stop: lambda={penalty}, residual={initial_norm} -> {residual}",
            flush=True,
        )
        success = residual < initial_norm
    else:
        success = result.success
        if success and gradient_tol <= residual <= 1e-5:
            theta, residual = polish(theta, z, y, w, penalty, gradient_tol)
    if not success or not residual < gradient_tol:
        raise RuntimeError(
            f"Nonconvergence: {result.message}, gradient={residual}, lambda={penalty}"
        )
    return theta, residual
