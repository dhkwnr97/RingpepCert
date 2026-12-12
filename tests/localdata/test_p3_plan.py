"""Consistency checks for the owner-reviewed local analysis plan."""

import json
import math
from pathlib import Path

import pytest

from ringpepcert.io.hashing import sha256_file
from ringpepcert.names import C_STAR_A, CANDIDATE_RADIUS_A, N_POSES

pytestmark = [pytest.mark.localdata, pytest.mark.research]
ROOT = Path(__file__).resolve().parents[2]
CFG = ROOT / "configs"
SPEC = CFG / "p3_analysis_spec.json"
PLAN = ROOT / "docs/p3/model_analysis_plan.md"


def test_plan_matches_inputs_and_spec():
    if not SPEC.exists():
        pytest.skip("Private analysis plan unavailable")
    pytest.importorskip("sklearn")
    from ringpepcert.research import baselines, labels

    plan = PLAN.read_text(encoding="utf-8")
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    for file in [
        SPEC,
        CFG / "p3_regression_targets.json",
        CFG / "fold_manifest.csv",
        *(
            ROOT / "src/ringpepcert/research" / f"{module}.py"
            for module in ("reference", "labels", "baselines")
        ),
    ]:
        assert sha256_file(file) in plan
    assert spec["ccd_sha256"] in plan
    assert (spec["c_star_A"], spec["candidate_radius_A"], spec["n_poses"]) == (
        C_STAR_A,
        CANDIDATE_RADIUS_A,
        N_POSES,
    )
    assert spec["label_protocol"] == labels.LABEL_PROTOCOL
    assert spec["occupancy_min"] == labels.OCC_MIN
    assert spec["contact_search_A"] == labels.MAXC
    assert spec["arms"]["B1"]["cap_A"] == baselines.B1_CAP
    assert spec["arms"]["B1"]["search_A"] == CANDIDATE_RADIUS_A
    assert spec["primary_arm"] == "RING" and spec["primary_table"] == "service"
    assert spec["deploy_seed"] == spec["bootstrap_seed"] == spec["seeds"][0]
    assert spec["seeds"] == list(range(20261205, 20261215))
    assert spec["n_boot"] == 10000 and spec["ci"] == 0.95
    assert spec["n_outer_folds"] == spec["n_inner_folds"] == 5
    assert spec["tuning"]["method"] == "exclude_validation_and_calibration_folds"
    assert [math.log10(x) for x in spec["lambda_grid"]] == pytest.approx(
        [i / 2 for i in range(-10, 3)]
    )
    gen = spec["arms"]["GEN"]["features"]
    ring = spec["arms"]["RING"]["features"]
    assert ring[:9] == gen and len(set(ring)) == len(ring) == 14
    assert all(f"`{column}`" in plan for column in ring)
    assert spec["impute_columns"] == ring[9:12]
    assert spec["arms"]["TREE"]["features"] == ring
    assert spec["arms"]["TREE"]["dev_only"]
    assert spec["policy"]["probability_threshold"] is None
    assert spec["policy"]["min_poses_required"] == N_POSES
    assert "S-02 ·" in plan and "S-03 ·" in plan and "S-04 ·" in plan
