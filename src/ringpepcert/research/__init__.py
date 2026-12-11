"""Research path: DEV-only loading, evaluation metrics, calibration and bundle building.

This package may import the inference path and the research extra (scikit-learn, scipy,
pandas, pyarrow). The inference path must never import it; ``ruff`` (TID251) and the
import-boundary test enforce that.

Nothing is imported eagerly here, so ``import ringpepcert.research`` works even when the
research extra is not installed; the submodules need it.

Submodules
----------
splits          the frozen DEV/TEST split and the guard that stops on anything but DEV
metrics         hierarchical Brier score, paired group bootstrap, reliability table
calibration     out-of-fold isotonic calibration with group-wise folds, calibrator export
bundle_builder  the calibrated ``k_label / 5`` baseline (B2) as a model bundle
"""

from __future__ import annotations
