import numpy as np
import pandas as pd
import pytest

from ringpepcert.research.compare import (
    coverage_table,
    paired_seeds_bootstrap,
    per_group_losses,
    seed_averaged_paired_bootstrap,
    user_metrics,
)
from ringpepcert.research.metrics import paired_group_bootstrap

pytestmark = pytest.mark.research


def data():
    return pd.DataFrame(
        dict(
            case_pdb=["1AAA", "1AAA", "1BBB", "1CCC"],
            case_chain=["A"] * 4,
            group_id=["1", "1", "2", "3"],
            a=[0.0, 0.4, 0.2, 0.7],
            b=[0.1, 0.1, 0.1, 0.1],
            y=[0, 1, 0, 1],
            case=["A", "A", "B", "C"],
            common=[True, True, True, False],
            row_id=["2", "1", "3", "4"],
        )
    )


def test_constant_and_pairing():
    assert paired_seeds_bootstrap([[0.5, 0.5]], [[0.25, 0.25]], 100, 42)["ci95"] == [0.25, 0.25]
    v = paired_seeds_bootstrap([[0, 0, 1], [1, 1, 0]], [[0, 0, 0], [0, 0, 0]], 200, 33)
    assert v["point"] == 0.5 and v["ci95"] == [0.5, 0.5]
    with pytest.raises(ValueError):
        paired_seeds_bootstrap([[0.1, 0.1]], [[0.1, 0.1], [0.1, 0.1]], 100, 1)


def test_one_seed_matches_reference():
    df = data()
    result = paired_group_bootstrap(df, "a", "b", n_boot=300, seed=4)
    obs = seed_averaged_paired_bootstrap(
        per_group_losses(df, "a"), per_group_losses(df, "b")[None, :], 300, 4
    )
    np.testing.assert_allclose(obs["ci95"], result.diff_ci)
    assert obs["point"] == pytest.approx(result.diff)


def test_coverage_and_ties():
    audit = pd.DataFrame(
        dict(
            case=list("ABCD"),
            determinate=[2, 1, 1, 0],
            group_id=list("1234"),
            truth=[1, 0, 2, 0],
            recall=[1, np.nan, 0.5, np.nan],
        )
    )
    df = data()
    cov = coverage_table(audit, df, {"B3": np.array([[0.1, 0.2, 0.2, np.nan]])})
    assert cov.service.tolist() == [2, 1, 1, 0] and cov.B3.tolist() == [2, 1, 0, 0]
    values, cases = user_metrics(
        df,
        df.b.to_numpy(),
        cov,
        dict(precision_at=1, recall_threshold=0.5, coverage_thresholds=[0.5]),
    )
    assert cases.precision_at_5.iloc[0] == 1
    assert values["precision_coverage"][0]["precision"] is None
    assert values["ceiling"] == 0.75
