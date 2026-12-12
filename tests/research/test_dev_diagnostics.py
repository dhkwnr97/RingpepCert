import numpy as np
import pytest

from ringpepcert.research.dev_diagnostics import fitted_rmsd

pytestmark = pytest.mark.research


def test_fit_rejects_reflection_and_degenerate_sets():
    x = np.vstack([np.eye(3), np.zeros(3)])
    assert fitted_rmsd(x, x[:, [1, 2, 0]] + 3) < 1e-12
    assert fitted_rmsd(x, x[:, [1, 0, 2]]) > 0
    assert fitted_rmsd(x[:2], x[:2]) is None
