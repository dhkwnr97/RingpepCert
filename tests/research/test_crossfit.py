"""Synthetic fold isolation, including the indirect path through calibration."""

import numpy as np
import pandas as pd
import pytest

from ringpepcert.research.crossfit import fit_arm, sample, tuning_predictions

pytestmark = pytest.mark.research


def fixture():
    rng = np.random.default_rng(71)
    frame = pd.DataFrame(
        {
            "row_id": np.arange(120),
            "case_pdb": np.repeat([f"G{i}" for i in range(12)], 10),
            "case_chain": "C",
            "group_id": np.repeat([str(i) for i in range(12)], 10),
            "value": rng.normal(size=120),
            "y": np.tile([0, 1, 0, 1, 0], 24),
        }
    )
    train, valid = frame.iloc[:100].copy(), frame.iloc[100:].copy()
    alloc = {str(i): i % 5 for i in range(10)}
    spec = {
        "n_inner_folds": 5,
        "lambda_grid": [0.01, 1.0],
        "arms": {
            "GEN": {"features": ["value"], "kind": "logistic", "calibration": "five_member_mean"}
        },
        "tuning": {"tie_tolerance": 1e-9, "gradient_inf_norm_lt": 1e-8, "scale_floor": 1e-12},
    }
    return train, valid, spec, alloc


def test_each_inner_fold_is_isolated_for_every_penalty():
    """Reversing all labels in V must leave predictions for V unchanged at each lambda."""
    train, _, spec, alloc = fixture()
    data = sample(train, ["value"], alloc)
    original, _ = tuning_predictions(data, spec)
    for k in range(5):
        changed = train.copy()
        held = data.fold == k
        changed.loc[held, "y"] = 1 - changed.loc[held, "y"]
        new, _ = tuning_predictions(sample(changed, ["value"], alloc), spec)
        np.testing.assert_array_equal(original[:, held], new[:, held])


def test_outer_isolation_and_determinism():
    train, valid, spec, alloc = fixture()
    a, _, models = fit_arm(train, valid, "GEN", spec, alloc)
    b, _, other = fit_arm(train, valid.assign(y=1 - valid.y), "GEN", spec, alloc)
    assert models == other
    np.testing.assert_array_equal(a.p, b.p)
    for m in models["models"]:
        assert not set(m["fit_groups"]) & set(m["cal_groups"])
        assert set(m["fit_groups"] + m["cal_groups"]) == set(train.group_id)
    with pytest.raises(ValueError, match="overlap"):
        fit_arm(train, train, "GEN", spec, alloc)
