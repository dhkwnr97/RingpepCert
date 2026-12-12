"""Optional data regression. Never run a model fit or open a mixed pair table."""

import json
from pathlib import Path

import pytest

from ringpepcert.io.hashing import sha256_file

pytestmark = [pytest.mark.localdata, pytest.mark.research]
ROOT = Path(__file__).resolve().parents[2]
CFG = ROOT / "configs"
PAIRS = ROOT / "results" / "20261211_r04_dev_pairs" / "pairs_DEV.csv"


def test_manifest_matches_frozen_inputs(tmp_path):
    if not (CFG / "p3_regression_targets.json").exists() or not PAIRS.exists():
        pytest.skip("Private DEV data unavailable")
    pytest.importorskip("sklearn")
    pytest.importorskip("pandas")
    from ringpepcert.research import folds

    def config(name):
        return json.loads((CFG / name).read_text(encoding="utf-8"))

    spec = config("p3_analysis_spec.json")
    targets = config("p3_regression_targets.json")
    csv = CFG / "fold_manifest.csv"
    meta = config("fold_manifest.meta.json")
    for path in (
        csv,
        PAIRS,
        CFG / "p3_analysis_spec.json",
        CFG / "p3_regression_targets.json",
        CFG / "split_v1.csv",
        CFG / "FREEZE_v3.sha256",
        Path(folds.__file__),
        ROOT / "scripts" / "research" / "p3_make_fold_manifest.py",
    ):
        assert sha256_file(path) == meta["sha256"][path.name]
    rows, record = folds.reproduce_folds(
        CFG / "split_v1.csv", PAIRS, spec, targets, CFG / "FREEZE_v3.sha256"
    )
    for key, value in record.items():
        assert meta[key] == value
    repeat = tmp_path / "fold.csv"
    folds.write_fold_manifest(repeat, rows)
    assert repeat.read_bytes() == csv.read_bytes()
