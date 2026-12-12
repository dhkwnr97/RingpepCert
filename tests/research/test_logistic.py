"""Hand solutions and an independent implementation for the regularized loss."""

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

from ringpepcert.research.logistic import fit, objective, preprocess, weighted_median

pytestmark = pytest.mark.research


def test_newton_residual():
    """Zero covariate, balanced responses. Intercept and slope must converge to zero."""
    from ringpepcert.research.logistic import polish

    z = np.zeros((2, 1))
    y = np.array([1, 0])
    theta, norm = polish(np.array([1e-6, 1e-7]), z, y, np.array([0.5, 0.5]), 10.0, 1e-8)
    np.testing.assert_allclose(theta, [0.0, 0.0], atol=1e-12)
    assert norm < 1e-12


def test_line_search_stop_requires_successful_polish(monkeypatch):
    from types import SimpleNamespace

    from ringpepcert.research import logistic

    z = np.zeros((2, 1))
    y = np.array([1, 0])
    result = SimpleNamespace(
        status=2,
        success=False,
        message="ABNORMAL: ",
        x=np.array([0.0, 4e-9]),
        jac=np.array([0.0, 4e-8]),
    )
    monkeypatch.setattr(logistic, "minimize", lambda *a, **kw: result)
    _, norm = fit(z, y, np.ones(2), 10.0, 1e-8)
    assert norm < 1e-12
    monkeypatch.setattr(logistic, "polish", lambda *a: (result.x, 4e-8))
    with pytest.raises(RuntimeError):
        fit(z, y, np.ones(2), 10.0, 1e-8)
    result.message = "other error"
    with pytest.raises(RuntimeError):
        fit(z, y, np.ones(2), 10.0, 1e-8)


def test_zero_slopes():
    """At logit 0, labels 0,1 with weights .75,.25 give intercept gradient .25."""
    z = np.array([[-1.0], [1.0]])
    value, gradient = objective(np.zeros(2), z, np.array([0.0, 1.0]), np.array([0.75, 0.25]), 0.2)
    assert value == pytest.approx(np.log(2))
    np.testing.assert_allclose(gradient, [0.25, -0.5])
    coef, _ = fit(z * 0, np.array([0.0, 1.0]), np.array([3.0, 1.0]), 0.2, 1e-8)
    np.testing.assert_allclose(coef, [np.log(1 / 3), 0.0], atol=1e-9)


def test_gradient_and_sklearn():
    """Normalized weights make the equivalent inverse penalty C=1/lambda."""
    z = np.array([[-1.0, 5.0], [2.0, -1.0], [1.0, 1.0], [0.0, -3.0], [2.0, 2.0]])
    y = np.array([0, 1, 1, 0, 0])
    w = np.array([1, 1, 2, 3, 3]) / 10
    beta, err = fit(z, y, w, 0.2, 1e-8)
    assert err < 1e-8
    independent = LogisticRegression(C=5.0, tol=1e-11, max_iter=500).fit(z, y, sample_weight=w)
    np.testing.assert_allclose(beta, np.r_[independent.intercept_, independent.coef_[0]], atol=1e-6)
    reverse, _ = fit(z[::-1], y[::-1], 100 * w[::-1], 0.2, 1e-8)
    np.testing.assert_allclose(beta, reverse, atol=1e-7)
    theta = np.array([0.1, 0.4, -0.2])
    h = 1e-5

    def value(t):
        return objective(t, z, y, w, 0.2)[0]

    fd = [(value(theta + h * d) - value(theta - h * d)) / (2 * h) for d in np.eye(3)]
    np.testing.assert_allclose(fd, objective(theta, z, y, w, 0.2)[1], atol=1e-8)


def test_median_and_scaling():
    """Tie uses lower value. The unknown is filled from complete rows before scaling."""
    assert weighted_median(np.array([3.0, 1.0]), [1, 1]) == 1
    assert weighted_median(np.array([3.0, 1.0]), [2, 1]) == 3
    x = np.array([[1.0, 0.0], [3.0, 0.0], [np.nan, 1.0]])
    spec = {"impute_columns": ["ring"], "tuning": {"scale_floor": 1e-12}}
    scaling = preprocess(x, [1, 1, 2], ["ring", "ring_feature_missing"], spec)
    assert scaling.fill == [1, None]
    np.testing.assert_allclose(scaling.mean, [1.5, 0.5])
    np.testing.assert_allclose(scaling.scale, [np.sqrt(0.75), 0.5])
    with pytest.raises(ValueError):
        scaling.apply(np.array([[np.inf, 0]]))
    with pytest.raises(ValueError):
        scaling.apply(np.array([[1, np.nan]]))
    with pytest.raises(ValueError):
        fit(np.ones((2, 1)), np.ones(2), [1, 1], 1.0, 1e-8)
