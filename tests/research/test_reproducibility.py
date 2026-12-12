"""Synthetic controls for label reproducibility."""

import pandas as pd
import pytest

from ringpepcert.research.label_reproducibility import (
    align_index,
    blocks,
    kappa_from_table,
    seq_tokens,
)

pytestmark = pytest.mark.research


def test_kappa():
    """Observed agreement .8 and expected agreement .5 imply kappa .6."""
    assert kappa_from_table([40, 10, 10, 40]) == pytest.approx((0.6, 0.8, 0.5, 0.5))
    assert kappa_from_table([0, 0, 0, 100])[0] is None
    assert kappa_from_table([0] * 4)[0] is None


@pytest.mark.regression
def test_residue_tokens():
    a = seq_tokens("'A(MSE)T'")
    b = seq_tokens(";A\n(MSE)XT;")
    assert a == ["A", "(MSE)", "T"]
    assert align_index(a, b) == ([0, 1, 2], [0, 1, 3])
    assert align_index(a, seq_tokens("AMT")) == ([0, 2], [0, 2])


def test_transitive_blocks():
    df = pd.DataFrame(dict(group_id=[1, 2, 3, 4], eval_pdb=list("ABCD"), repeat_pdb=list("XXYZ")))
    assert blocks(df, {}) == [[1, 2], [3], [4]]
    assert blocks(df, {"B": {"doi"}, "C": {"doi"}}) == [[1, 2, 3], [4]]
