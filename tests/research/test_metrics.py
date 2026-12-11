"""Brier scores, hierarchical averaging, paired group bootstrap, reliability table."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from ringpepcert.research.metrics import (
    brier,
    distinct_ids,
    group_bootstrap,
    hierarchical_base_rate,
    hierarchical_brier,
    hierarchical_weights,
    hierarchy,
    paired_group_bootstrap,
    reliability_table,
)
from ringpepcert.research.splits import group_key

pytestmark = pytest.mark.research


def _example() -> pd.DataFrame:
    """Two groups, three cases, seven pairs; all values are worked out by hand below.

    G1 / case A: (p, y) = (1.0, 1), (0.0, 1)       squared errors 0, 1      case mean 0.5
    G1 / case B: (0.5, 0)                          squared error  0.25      case mean 0.25
    G2 / case C: (0, 0), (0, 0), (0, 0), (0.5, 1)  errors 0, 0, 0, 0.25     case mean 0.0625
    group means: G1 = (0.5 + 0.25) / 2 = 0.375, G2 = 0.0625
    hierarchical Brier = (0.375 + 0.0625) / 2 = 0.21875; pooled = 1.5 / 7
    hierarchical base rate = ((1 + 0) / 2 + 0.25) / 2 = 0.375; pooled = 3 / 7
    """
    return pd.DataFrame(
        {
            "group_id": ["G1", "G1", "G1", "G2", "G2", "G2", "G2"],
            "case_pdb": ["9AAA", "9AAA", "9BBB", "9CCC", "9CCC", "9CCC", "9CCC"],
            "case_chain": ["A", "A", "B", "C", "C", "C", "C"],
            "p": [1.0, 0.0, 0.5, 0.0, 0.0, 0.0, 0.5],
            "y": [1, 1, 0, 0, 0, 0, 1],
        }
    )


def test_brier_hand_value_and_refusals() -> None:
    assert brier([0.5, 1.0, 0.0], [1, 1, 1]) == pytest.approx((0.25 + 0.0 + 1.0) / 3)
    assert brier([0.0, 1.0], [0, 1]) == 0.0
    with pytest.raises(ValueError, match="empty"):
        brier([], [])
    with pytest.raises(ValueError, match="NaN"):
        brier([np.nan, 0.5], [0, 1])
    with pytest.raises(ValueError, match="0 or 1"):
        brier([0.5], [0.5])


def test_hierarchical_brier_differs_from_pooled() -> None:
    df = _example()
    assert hierarchical_brier(df) == pytest.approx(0.21875, abs=1e-15)
    assert brier(df["p"], df["y"]) == pytest.approx(1.5 / 7, abs=1e-15)
    shuffled = df.sample(frac=1.0, random_state=3)  # row order must not matter
    assert hierarchical_brier(shuffled) == pytest.approx(0.21875, abs=1e-15)


def test_base_rate_weights_and_uninformative_identity() -> None:
    df = _example()
    pi = hierarchical_base_rate(df)
    assert pi == pytest.approx(0.375, abs=1e-15)
    weights = hierarchical_weights(df)
    np.testing.assert_allclose(weights, [0.125, 0.125, 0.25, 0.125, 0.125, 0.125, 0.125])
    assert weights.sum() == pytest.approx(1.0)
    # The constant prediction p = pi scores exactly pi * (1 - pi) under the same weights.
    assert hierarchical_brier(df.assign(p=pi)) == pytest.approx(0.375 * 0.625, abs=1e-15)


def test_hierarchy_refuses_ambiguous_or_missing_input() -> None:
    df = _example()
    two_groups = df.copy()
    two_groups.loc[0, "group_id"] = "G2"  # case A now sits in G1 and in G2
    with pytest.raises(ValueError, match="more than one group"):
        hierarchical_brier(two_groups)
    missing_p = df.copy()
    missing_p.loc[3, "p"] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        hierarchical_brier(missing_p)
    with pytest.raises(ValueError, match="no rows"):
        hierarchical_brier(df.iloc[0:0])


def test_bootstrap_is_deterministic_and_zero_for_identical_predictions() -> None:
    df = _example().assign(q=[0.9, 0.2, 0.4, 0.1, 0.0, 0.2, 0.7])
    first = paired_group_bootstrap(df, "p", "q", n_boot=500, seed=11)
    again = paired_group_bootstrap(df, "p", "q", n_boot=500, seed=11)
    assert first == again
    assert first.score_a == pytest.approx(hierarchical_brier(df))
    assert first.score_b == pytest.approx(hierarchical_brier(df, p_col="q"))
    assert first.diff == pytest.approx(first.score_a - first.score_b)

    same = paired_group_bootstrap(df, "p", "p", n_boot=500, seed=11)
    assert same.diff == 0.0
    assert same.diff_ci == (0.0, 0.0)
    assert same.half_width == 0.0
    assert group_bootstrap(df, "p", n_boot=500, seed=11).ci == first.score_a_ci


def test_bootstrap_two_groups_hand_interval() -> None:
    """With two groups a replicate is d1, (d1 + d2) / 2 or d2 with probability 1/4, 1/2, 1/4.

    Both tails exceed 2.5 %, so the 95 % percentile interval is exactly [min d, max d].
    Here d1 = 0.375 - 0 = 0.375 and d2 = 0.0625 - 0 = 0.0625 (model b predicts y itself).
    """
    df = _example()
    df["perfect"] = df["y"].astype(float)
    result = paired_group_bootstrap(df, "p", "perfect", n_boot=4000, seed=5)
    assert result.n_groups == 2
    assert result.diff == pytest.approx(0.21875)
    assert result.diff_ci == pytest.approx((0.0625, 0.375))
    assert result.half_width == pytest.approx((0.375 - 0.0625) / 2)


def test_bootstrap_unit_is_the_group_not_the_pair() -> None:
    """Pair-level differences vary (0.36, 0.04, 0.2, ...) but every group difference is 0.2.

    Resampling groups therefore gives a zero-width interval at 0.2; resampling pairs would not.
    """
    df = pd.DataFrame(
        {
            "group_id": ["G1", "G1", "G2", "G3", "G3"],
            "case_pdb": ["9AAA", "9AAA", "9BBB", "9CCC", "9CCC"],
            "case_chain": ["A"] * 5,
            "y": [0, 0, 0, 1, 1],
            "a": [0.6, 0.2, math.sqrt(0.2), 0.4, 0.8],
            "b": [0.0, 0.0, 0.0, 1.0, 1.0],
        }
    )
    result = paired_group_bootstrap(df, "a", "b", n_boot=300, seed=1)
    assert result.diff == pytest.approx(0.2, abs=1e-12)
    assert result.diff_ci == pytest.approx((0.2, 0.2), abs=1e-12)

    one_group = df[df["group_id"] == "G1"]
    with pytest.raises(ValueError, match="at least 2 groups"):
        paired_group_bootstrap(one_group, "a", "b", n_boot=10, seed=1)


def test_reliability_table_bins_and_boundaries() -> None:
    # Two bins: [0, 0.5) and [0.5, 1.0]. 0.5 belongs to the upper bin, 1.0 to the last bin.
    table = reliability_table([0.0, 0.1, 0.1, 0.5, 1.0], [0, 0, 1, 0, 1], bins=2)
    assert table["n"].tolist() == [3, 2]
    assert table["mean_p"].tolist() == pytest.approx([0.2 / 3, 0.75])
    assert table["frac_pos"].tolist() == pytest.approx([1 / 3, 0.5])

    weighted = reliability_table([0.2, 0.2], [0, 1], bins=[0.0, 0.5, 1.0], sample_weight=[1, 3])
    assert weighted["frac_pos"].iloc[0] == pytest.approx(0.75)
    assert weighted["n"].tolist() == [2, 0]
    assert np.isnan(weighted["mean_p"].iloc[1])  # empty bin: no value, not zero


def test_reliability_table_places_values_on_an_edge_in_the_upper_bin() -> None:
    """metrics-reliability-1: a score equal to an edge belongs to the bin that starts there.

    Rule: edge j of B equal bins is the float j / B; bin b is [edge_b, edge_{b+1}) and the
    last bin is closed. The six B2 scores k / 5 are exactly the six edges of B = 5, so
    k = 0, 1, 2, 3 fall in bins 0, 1, 2, 3 and k = 4 and k = 5 (the closed upper edge)
    both in bin 4: n = [1, 1, 1, 1, 2]. With labels [0, 0, 0, 1, 1, 1] the positive
    fractions are 0, 0, 0, 1, 1 and mean_p is 0, 0.2, 0.4, 0.6 and (0.8 + 1.0) / 2 = 0.9.

    The old edges came from numpy.linspace, which computes j * (1 / 5): edge 3 was
    3 * 0.2 = 0.6000000000000001 > 0.6, so the score 0.6 fell into bin 2 together with
    0.4 (n = [1, 1, 2, 0, 2]). For B = 10 the same happened at 0.3, 0.6 and 0.7.
    """
    assert 3 * (1 / 5) != 3 / 5 and 3 / 5 == 0.6  # the floating-point fact behind the finding

    scores = np.arange(6) / 5
    table = reliability_table(scores, [0, 0, 0, 1, 1, 1], bins=5)
    assert table["n"].tolist() == [1, 1, 1, 1, 2]
    assert table["bin_low"].tolist() == [0.0, 0.2, 0.4, 0.6, 0.8]  # exact floats, no 0.6000...1
    assert table["bin_high"].tolist() == [0.2, 0.4, 0.6, 0.8, 1.0]
    assert table["frac_pos"].tolist() == [0.0, 0.0, 0.0, 1.0, 1.0]
    assert table["mean_p"].tolist() == pytest.approx([0.0, 0.2, 0.4, 0.6, 0.9], abs=1e-15)

    # B = 10: each of 0.1 .. 0.9 alone lands in the bin of its own index.
    for j in range(1, 10):
        alone = reliability_table([j / 10], [1], bins=10)
        assert alone["n"].tolist() == [int(b == j) for b in range(10)], j
    # k / 5 is the same real number as 2k / 10, hence the same float and the same edge.
    tenths = reliability_table(scores, [0, 0, 0, 1, 1, 1], bins=10)
    assert tenths["n"].tolist() == [1, 0, 1, 0, 1, 0, 1, 0, 1, 1]

    # Every j / B sits on edge j for other bin counts too; j = B is the closed upper edge.
    for bins in (3, 7, 20, 100):
        values = np.arange(bins + 1) / bins
        counts = reliability_table(values, np.zeros(bins + 1), bins=bins)["n"].tolist()
        assert counts == [1] * (bins - 1) + [2], bins
    # A value below an edge by one unit in the last place stays in the lower bin.
    below = reliability_table([np.nextafter(0.6, 0.0), 0.6], [0, 1], bins=5)
    assert below["n"].tolist() == [0, 0, 1, 1, 0]


def test_hierarchy_refuses_mixed_type_or_unnormalised_keys() -> None:
    """research-ids-1: S, m_g and n_i count distinct ids, so one unit needs one spelling.

    Reference: the seven-row example has 3 cases in 2 groups and a hierarchical Brier
    score of 0.21875 (derivation in ``_example``).

    (a) Row 0 written with case_pdb "9aaa". Counted as given, "9aaa" would be a fourth
        case: G1 would average three case means, 0 for "9aaa" (p=1, y=1), 1 for "9AAA"
        (p=0, y=1) and 0.25 for 9BBB, giving 1.25 / 3, and the score would be
        (1.25 / 3 + 0.0625) / 2 = 0.2395833 instead of 0.21875. It is refused.
    (b) group_id 1, 1, 1 as integers and "1" on the other four rows (a concatenation of a
        parquet frame and a CSV frame): counted as given there would be two groups, 1 and
        "1". It is refused.
    (c) group ids "G1" and " G1": one group in two spellings. Refused.

    Ids of one kind are accepted whatever the kind: integer group ids 1 and 2 give the
    reference score.
    """
    df = _example()
    assert (hierarchy(df).n_cases, hierarchy(df).n_groups) == (3, 2)

    lower = df.copy()
    lower.loc[0, "case_pdb"] = "9aaa"
    with pytest.raises(ValueError, match="two spellings of one id"):
        hierarchical_brier(lower)
    with pytest.raises(ValueError, match="two spellings of one id"):
        hierarchical_weights(lower)

    mixed = df.assign(group_id=pd.Series([1, 1, 1, "1", "1", "1", "1"], dtype=object))
    with pytest.raises(ValueError, match="mixes integer and text values"):
        hierarchy(mixed)
    spaced = df.copy()
    spaced.loc[0, "group_id"] = " G1"
    with pytest.raises(ValueError, match="two spellings of one id"):
        hierarchy(spaced)
    mixed_case_column = df.assign(
        case_chain=pd.Series(["A", "A", 1, "C", "C", "C", "C"], dtype=object)
    )
    with pytest.raises(ValueError, match="column 'case_chain' mixes"):
        hierarchy(mixed_case_column)

    as_int = df.assign(group_id=[1, 1, 1, 2, 2, 2, 2])
    assert hierarchical_brier(as_int) == pytest.approx(0.21875, abs=1e-15)
    as_float = df.assign(group_id=[1.0, 1.0, 1.0, 2.0, 2.0, 2.0, 2.0])
    assert hierarchical_brier(as_float) == pytest.approx(0.21875, abs=1e-15)

    assert distinct_ids(["b", "a", "b"], "id") == ["b", "a"]
    assert distinct_ids([2, 1.0, 1], "id", canonical=group_key) == [2, 1.0]  # 1 == 1.0: one id
    with pytest.raises(ValueError, match="missing id"):
        distinct_ids(["a", None], "id")
