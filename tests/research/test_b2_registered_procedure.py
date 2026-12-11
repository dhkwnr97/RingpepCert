"""R-06: the registered gate procedure is the B2 builder's default and is reproducible.

The gate run (scripts/gates/g3_headroom.py) fitted B2 with an unweighted isotonic
regression in the folds of scikit-learn ``GroupKFold(5)`` (no shuffle). These tests check
the fold assignment against a hand derivation, the out-of-fold Brier scores of a toy table
against values worked out by hand under both weightings, the gate-report regression check,
the notice template, and the registered driver's population record and build provenance.
All identifiers and labels are synthetic.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import platform
from fractions import Fraction
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd
import pytest
import sklearn
from sklearn.model_selection import GroupKFold

from ringpepcert.predict.bundle import load_bundle
from ringpepcert.research.calibration import gate_group_kfold

pytestmark = pytest.mark.research

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "build_b2_bundle.py"

# Toy table: four groups of one case each, rows (k_label, y).
#   G1 1AAA_A: (0,0) (0,0) (5,1) (5,0)     4 rows
#   G2 1BBB_B: (0,1) (5,1) (5,1)           3 rows
#   G3 1CCC_C: (0,0) (5,0)                 2 rows
#   G4 1DDD_D: (5,1)                       1 row
# GroupKFold(2): counts 4, 3, 2, 1 -> order G1, G2, G3, G4; fold totals G1 -> 0 (4, 0),
# G2 -> 1 (4, 3), G3 -> 1 (4, 5), G4 -> 0 (5, 5). Folds {1: 0, 2: 1, 3: 1, 4: 0}.
TOY = {
    ("1AAA", "A", "1"): [(0, 0), (0, 0), (5, 1), (5, 0)],
    ("1BBB", "B", "2"): [(0, 1), (5, 1), (5, 1)],
    ("1CCC", "C", "3"): [(0, 0), (5, 0)],
    ("1DDD", "D", "4"): [(5, 1)],
}

# Unweighted (the gate). Fold 1 (G2, G3 held out) is fitted on G1 + G4: level 0 -> y 0, 0
# -> 0; level 1 -> y 1, 0, 1 -> 2/3. Fold 0 (G1, G4 held out) is fitted on G2 + G3: level 0
# -> y 1, 0 -> 1/2; level 1 -> y 1, 1, 0 -> 2/3. Squared errors per case:
#   G1: 1/4 + 1/4 + 1/9 + 4/9 = 19/18 over 4 rows -> 19/72
#   G4: (2/3 - 1)^2 = 1/9
#   G2: 1 + 1/9 + 1/9 = 11/9 over 3 rows -> 11/27
#   G3: 0 + 4/9 over 2 rows -> 2/9
# Hierarchical Brier (one case per group): (19/72 + 1/9 + 11/27 + 2/9) / 4 = 217/864.
# Pooled: (19/18 + 1/9 + 11/9 + 4/9) / 10 = 17/60.
B_NONE = Fraction(19, 72) + Fraction(1, 9) + Fraction(11, 27) + Fraction(2, 9)
B_NONE /= 4
POOLED_NONE = Fraction(17, 60)

# Hierarchical weights 1 / (S m_g n_i) with S = 4: G1 1/16, G2 1/12, G3 1/8, G4 1/4 per row.
# Fold 1 fit on G1 + G4: level 0 -> 0; level 1 -> (1/16 + 1/4) / (2/16 + 1/4) = 5/6.
# Fold 0 fit on G2 + G3: level 0 -> (1/12) / (1/12 + 1/8) = 2/5;
#                        level 1 -> (2/12) / (2/12 + 1/8) = 4/7.
#   G1: (2 * (2/5)^2 + (3/7)^2 + (4/7)^2) / 4 = (8/25 + 25/49) / 4 = 1017/4900
#   G4: (3/7)^2 = 9/49;  G2: (1 + 2 * (1/6)^2) / 3 = 19/54;  G3: (5/6)^2 / 2 = 25/72
B_HIER = (Fraction(1017, 4900) + Fraction(9, 49) + Fraction(19, 54) + Fraction(25, 72)) / 4


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_b2_bundle_registered", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _toy_inputs(tmp_path: Path) -> tuple[Path, Path]:
    split_lines = ["pdb,chain,group_id,split,paper"]
    pair_lines = ["case_pdb,case_chain,peptide_residue_id,receptor_residue_id,k_label,y,c_star_A"]
    for (pdb, chain, group), rows in TOY.items():
        split_lines.append(f"{pdb},{chain},{group},DEV,doi:10.1000/{group}")
        for j, (k, y) in enumerate(rows):
            pair_lines.append(f"{pdb},{chain},0,{j},{k},{y},4.5")
    split_lines.append("2TTT,T,9,TEST,doi:10.1000/9")
    split = tmp_path / "split.csv"
    split.write_text("\n".join(split_lines) + "\n", encoding="utf-8", newline="\n")
    pairs = tmp_path / "pairs.csv"
    pairs.write_text("\n".join(pair_lines) + "\n", encoding="utf-8", newline="\n")
    return split, pairs


def _args(split: Path, pairs: Path, out: Path, *extra: str) -> list[str]:
    return [
        "--pairs", str(pairs), "--split", str(split), "--out", str(out),
        "--bundle-id", "b2-registered-test", "--label-basis", "not_applicable",
        "--c-star-A", "4.5", "--created", "2026-12-11", "--engine", "synthetic-fixture",
        "--n-splits", "2", "--n-boot", "300", "--allow-unfrozen-split", *extra,
    ]  # fmt: skip


def _gate_report(path: Path, *, hierarchical: float, pooled: float) -> Path:
    report = {
        # A TEST aggregate as in the real file: it must not reach the bundle or the report.
        "G2": {"by_split_data_characterisation_only": {"TEST": {"median_recall": 0.123456}}},
        "G3": {
            "baselines": {
                "B2": {
                    "score_column": "b2_k45",
                    "pairs": 10,
                    "groups": 4,
                    "cases": 4,
                    "brier_hierarchical": hierarchical,
                    "brier_pooled": pooled,
                    "brier_ci95_group_bootstrap": [0.111111, 0.333333],
                }
            }
        },
        "G3_pi_prerecorded": {
            "pi_hierarchical_dev_candidates": 0.4,
            "dev_cases": 5,
            "dev_candidate_pairs": 12,
            "dev_groups": 4,
        },
    }
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- fold assignment


def test_gate_group_kfold_hand_example() -> None:
    """Groups 1..6 with 5, 4, 3, 2, 2, 1 rows, three folds (derivation in the docstring of
    ``gate_group_kfold``): {1: 0, 2: 1, 3: 2, 4: 1, 5: 2, 6: 0}. The row order does not
    matter and text ids get the same folds as integer ids."""
    counts = {1: 5, 2: 4, 3: 3, 4: 2, 5: 2, 6: 1}
    groups = [g for g, n in counts.items() for _ in range(n)]
    expected = {1: 0, 2: 1, 3: 2, 4: 1, 5: 2, 6: 0}
    assert gate_group_kfold(groups, n_splits=3) == expected
    shuffled = list(np.random.default_rng(3).permutation(groups))
    assert gate_group_kfold(shuffled, n_splits=3) == expected
    as_text = [str(g) for g in groups]
    assert gate_group_kfold(as_text, n_splits=3) == {str(g): f for g, f in expected.items()}


def test_gate_group_kfold_orders_ids_as_integers() -> None:
    """Groups 2 and 10 with three rows each, two folds.

    With integer ids ``numpy.unique`` gives [2, 10]; the reversed stable argsort puts 10
    first, so 10 -> fold 0 and 2 -> fold 1. Text ids sort as ["10", "2"] and the same call
    would swap them. ``gate_group_kfold`` converts first, so text ids get the gate's folds.
    """
    groups = ["2", "2", "2", "10", "10", "10"]
    assert gate_group_kfold(groups, n_splits=2) == {"2": 1, "10": 0}
    raw_text = {
        groups[test[0]]: k
        for k, (_, test) in enumerate(
            GroupKFold(n_splits=2).split(np.zeros((6, 1)), groups=np.array(groups))
        )
    }
    assert raw_text == {"2": 0, "10": 1}  # what the ids as text would have given


def test_gate_group_kfold_equals_sklearn_on_integer_ids() -> None:
    rng = np.random.default_rng(20261211)
    groups = rng.integers(1, 40, size=700)
    ours = gate_group_kfold(groups.tolist(), n_splits=5)
    direct = {}
    for k, (_, test) in enumerate(GroupKFold(n_splits=5).split(np.zeros((700, 1)), groups=groups)):
        direct.update({int(g): k for g in np.unique(groups[test])})
    assert ours == direct


def test_gate_group_kfold_refuses_what_the_gate_could_not_have_had() -> None:
    with pytest.raises(ValueError, match="is not an integer"):
        gate_group_kfold(["G1", "G2", "G3"], n_splits=2)
    with pytest.raises(ValueError, match="mixes integer and text"):
        gate_group_kfold(["1", 1, "2"], n_splits=2)
    with pytest.raises(ValueError, match="two spellings"):
        gate_group_kfold(["1", " 1", "2"], n_splits=2)
    with pytest.raises(ValueError, match="cannot fill 5 folds"):
        gate_group_kfold([1, 2, 3, 4], n_splits=5)


# --------------------------------------------------------------------------- the script


def test_default_is_the_registered_procedure_hand_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No --folds and no --weighting: GroupKFold folds and an unweighted fit (217/864)."""
    script = _load_script()
    split, pairs = _toy_inputs(tmp_path)
    assert script.main(_args(split, pairs, tmp_path / "default")) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["oof"]["method"] == "gate-groupkfold" and report["weighting"] == "none"
    assert report["registered_procedure"] == "no"  # n_splits 2, not the registered 5
    assert report["b2_oof_hierarchical_brier"] == pytest.approx(float(B_NONE), abs=1e-12)
    assert report["b2_oof_pooled_brier"] == pytest.approx(float(POOLED_NONE), abs=1e-12)
    assert report["folds"]["fold_of_group"] == ["1:0", "2:1", "3:1", "4:0"]
    assert [f["rows"] for f in report["folds"]["per_fold"]] == [5, 5]
    assert report["oof"]["rows_out_of_range"] == 0
    # The stored calibrator, refitted on all ten rows: level 0 -> y 0,0,1,0 -> 1/4;
    # level 1 -> y 1,0,1,1,0,1 -> 2/3; k = 1 interpolates: 1/4 + (1/5)(2/3 - 1/4) = 1/3.
    by_k = report["p_contact_by_k_label"]
    assert [by_k[k] for k in ("0", "1", "5")] == pytest.approx([0.25, 1 / 3, 2 / 3], abs=1e-12)

    training = load_bundle(Path(report["bundle_path"]))[0].training
    assert training["weighting"] == "none"
    assert training["dev_oof_fold_method"] == "gate-groupkfold"
    assert "dev_oof_seed" not in training  # the gate folds use no seed
    assert training["dev_oof_fold_of_group"] == ["1:0", "2:1", "3:1", "4:0"]
    assert training["dev_oof_groups_per_fold"] == ["2", "2"]
    assert training["dev_oof_pooled_brier"] == pytest.approx(float(POOLED_NONE), abs=1e-12)
    assert training["dev_bootstrap_seed"] == 20261205

    # Spelling the defaults out gives the same numbers; "uniform" weights fit the same.
    for extra in (
        ("--folds", "gate-groupkfold", "--weighting", "none"),
        ("--weighting", "uniform"),
    ):
        out = tmp_path / extra[-1]
        assert script.main(_args(split, pairs, out, *extra)) == 0
        again = json.loads(capsys.readouterr().out)
        assert again["b2_oof_hierarchical_brier"] == report["b2_oof_hierarchical_brier"]
        assert again["b2_oof_brier_ci95"] == report["b2_oof_brier_ci95"]


def test_hierarchical_weighting_hand_value(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Same folds, hierarchical weights: B = (1017/4900 + 9/49 + 19/54 + 25/72) / 4."""
    script = _load_script()
    split, pairs = _toy_inputs(tmp_path)
    assert script.main(_args(split, pairs, tmp_path / "h", "--weighting", "hierarchical")) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["b2_oof_hierarchical_brier"] == pytest.approx(float(B_HIER), abs=1e-12)
    assert float(B_HIER) != pytest.approx(float(B_NONE), abs=1e-3)


def test_gate_report_regression_and_ci_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """--gate-report: figures stored always, compared only under the registered procedure.

    The toy has four groups, too few for the registered five folds, so the registered fold
    count is set to the toy's two folds for steps 2 and 3 (``REGISTERED_N_SPLITS``).
    """
    script = _load_script()
    split, pairs = _toy_inputs(tmp_path)
    good = _gate_report(
        tmp_path / "gate_ok.json",
        hierarchical=round(float(B_NONE), 6),
        pooled=round(float(POOLED_NONE), 6),
    )

    # 1. Two folds are not the registered procedure: figures stored, not compared.
    assert script.main(_args(split, pairs, tmp_path / "a", "--gate-report", str(good))) == 0
    captured = capsys.readouterr().out
    report = json.loads(captured)
    assert report["gate"]["regression"].startswith("not compared")
    assert "0.123456" not in captured  # the TEST aggregate under G2 is never read out
    training = load_bundle(Path(report["bundle_path"]))[0].training
    assert training["gate_b2_brier_ci95_low_2000_draws"] == 0.111111
    assert training["gate_b2_brier_ci95_high_2000_draws"] == 0.333333
    assert "2,000 draws" in str(training["gate_b2_brier_ci95_2000_draws_source"])
    assert training["gate_pi_hierarchical_dev_candidates"] == 0.4
    assert training["gate_b2_brier_hierarchical"] == round(float(B_NONE), 6)
    assert "0.123456" not in json.dumps(training)

    # 2. Registered (fold count 2 for the toy): equal figures pass and say so.
    monkeypatch.setattr(script, "REGISTERED_N_SPLITS", 2)
    assert script.main(_args(split, pairs, tmp_path / "b", "--gate-report", str(good))) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["registered_procedure"] == "yes"
    assert report["gate"]["regression"].startswith("reproduced")

    # 3. A gate figure one unit off in the sixth decimal stops the run; nothing is written.
    bad = _gate_report(
        tmp_path / "gate_bad.json",
        hierarchical=round(float(B_NONE), 6) + 1e-6,
        pooled=round(float(POOLED_NONE), 6),
    )
    out = tmp_path / "c"
    assert script.main(_args(split, pairs, out, "--gate-report", str(bad))) == 2
    captured_bad = capsys.readouterr()
    assert captured_bad.out == ""
    assert "does not reproduce the gate's B2" in captured_bad.err
    assert not out.exists()

    # 4. Seeded folds are not the registered procedure: the bad report is only recorded.
    out = tmp_path / "d"
    extra = ("--gate-report", str(bad), "--folds", "seeded")
    assert script.main(_args(split, pairs, out, *extra)) == 0
    assert json.loads(capsys.readouterr().out)["gate"]["regression"].startswith("not compared")


def test_notice_template(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    script = _load_script()
    split, pairs = _toy_inputs(tmp_path)
    template = (
        "B2 {oof_brier:.4f} [{ci_low:.4f}, {ci_high:.4f}], {n_boot:,} draws; {engines}; "
        "{n_cases} cases; kappa {detail[kappa]}"
    )
    extra = ("--notice-template", template, "--label-basis-detail", "kappa=0.70")
    assert script.main(_args(split, pairs, tmp_path / "n", *extra)) == 0
    report = json.loads(capsys.readouterr().out)
    low, high = report["b2_oof_brier_ci95"]
    expected = (
        f"B2 {float(B_NONE):.4f} [{low:.4f}, {high:.4f}], 300 draws; synthetic-fixture; "
        "4 cases; kappa 0.70"
    )
    assert report["notice"] == expected
    assert report["notice_characters"] == len(expected)
    assert load_bundle(Path(report["bundle_path"]))[0].notice == expected

    out = tmp_path / "bad"
    assert script.main(_args(split, pairs, out, "--notice-template", "{nope}")) == 2
    assert "cannot be filled" in capsys.readouterr().err
    assert not out.exists()


def _load_driver() -> ModuleType:
    path = SCRIPT.parent / "build_b2_registered.py"
    spec = importlib.util.spec_from_file_location("build_b2_registered_driver", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SYNTHETIC_G5_REPORT = {
    "G3": {"dev_cases_dropped_no_b3": ["9XXX_A"]},
    "G5": {
        "status": "PROVISIONAL_PASS",
        "c_star": 4.5,
        "registered_threshold": 0.7,
        "provisional_pool": {
            "eval_pdbs": 31, "split_groups": 17, "comparisons": 301, "kappa": 0.7111,
            "ci95_selection_biased": [0.41, 0.85],
        },
        "confirmed_only_A2_strict": {
            "eval_pdbs": 19, "split_groups": 12, "comparisons": 111, "kappa": 0.7333,
            "ci95_selection_biased": [0.52, 0.88],
        },
        "denominator_criterion": {"registered_min_independent_complexes": 20},
    },
}  # fmt: skip


def test_registered_driver_fixes_the_registered_options() -> None:
    """The driver's command line: registered folds, weights, bootstrap, comparison set and the
    A5 record of both denominators, every figure taken from the (here synthetic) report."""
    driver = _load_driver()
    args = driver._parser().parse_args(
        ["--pairs", "p.csv", "--split", "s.csv", "--gate-report", "g.json", "--out", "o"]
        + ["--created", "2026-12-11", "--population-audit", "a.json"]
    )
    argv = driver.registered_arguments(args, SYNTHETIC_G5_REPORT)

    def value(flag: str) -> str:
        return argv[argv.index(flag) + 1]

    expected = {
        "--folds": "gate-groupkfold", "--weighting": "none", "--n-splits": "5",
        "--n-boot": "10000", "--seed": "20261205", "--label-basis": "provisional",
        "--bundle-kind": "baseline_b2_dev", "--engine": "protenix-v2",
        "--condition": "holo_receptor_template_given", "--exclude-case": "9XXX_A",
        "--bundle-id": "b2-dev-protenix-v2-v1", "--c-star-A": "4.5", "--gate-report": "g.json",
    }  # fmt: skip
    assert {flag: value(flag) for flag in expected} == expected
    detail = dict(
        argv[i + 1].split("=", 1) for i, a in enumerate(argv) if a == "--label-basis-detail"
    )
    assert detail["amendment"] == "A5"
    assert (detail["provisional_pool_eval_pdbs"], detail["strict_a2_eval_pdbs"]) == ("31", "19")
    assert (detail["provisional_pool_kappa"], detail["strict_a2_kappa"]) == ("0.7111", "0.7333")
    assert detail["provisional_pool_kappa_ci95_selection_biased"] == "0.41-0.85"
    assert detail["registered_min_eval_pdbs"] == "20"

    notice = value("--notice-template").format(
        c_star_A=4.5, engines="protenix-v2", conditions="holo_receptor_template_given",
        oof_brier=0.068094, ci_low=0.058101, ci_high=0.078738, n_boot=10000, detail=detail,
    )  # fmt: skip
    assert len(notice) <= 650
    for part in (
        "0.0681", "0.0581-0.0787", "10,000", "NOT evaluated on TEST", "PROVISIONAL",
        "p_contact is conditional on the pair being observable in an experimental structure.",
    ):  # fmt: skip
        assert part in notice
    assert "0.7111 on 31 PDBs/17 groups" in notice and "0.7333 on 19 PDBs/12 groups" in notice

    broken = {"G3": SYNTHETIC_G5_REPORT["G3"], "G5": {"status": "PROVISIONAL_PASS"}}
    with pytest.raises(ValueError, match="gate report lacks G5.c_star"):
        driver.registered_arguments(args, broken)


# --------------------------------------------------------------------------- population, provenance

# Five DEV groups of one case each (GroupKFold(5) puts each group in its own fold; every
# training set of four groups holds both classes) and a sixth case that the gate's
# comparison set leaves out, as 9DBN_B in the real build.
TOY5 = {
    ("1AAA", "A", "1"): [(0, 0), (0, 0), (5, 1), (3, 0)],
    ("1BBB", "B", "2"): [(0, 1), (5, 1), (5, 1), (1, 0)],
    ("1CCC", "C", "3"): [(0, 0), (5, 0), (2, 1)],
    ("1DDD", "D", "4"): [(5, 1), (0, 0)],
    ("1EEE", "E", "5"): [(4, 1), (0, 0), (1, 0)],
    ("9XXX", "A", "6"): [(0, 0), (5, 1)],
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _toy5(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Split file, freeze file registering its digest, and pair table of ``TOY5``."""
    split_lines = ["pdb,chain,group_id,split,paper"]
    pair_lines = ["case_pdb,case_chain,peptide_residue_id,receptor_residue_id,k_label,y,c_star_A"]
    for (pdb, chain, group), rows in TOY5.items():
        split_lines.append(f"{pdb},{chain},{group},DEV,doi:10.1000/{group}")
        for j, (k, y) in enumerate(rows):
            pair_lines.append(f"{pdb},{chain},0,{j},{k},{y},4.5")
    split_lines.append("2TTT,T,9,TEST,doi:10.1000/9")
    split = tmp_path / "split_toy.csv"
    split.write_text("\n".join(split_lines) + "\n", encoding="utf-8", newline="\n")
    pairs = tmp_path / "pairs_toy.csv"
    pairs.write_text("\n".join(pair_lines) + "\n", encoding="utf-8", newline="\n")
    freeze = tmp_path / "FREEZE_toy.sha256"
    freeze.write_text(f"{_sha(split)}  configs/split_v1.csv\n", encoding="utf-8")
    return split, pairs, freeze


def _audit(pairs: Path, **changes: object) -> dict[str, object]:
    section = {
        "cases": 5, "fit_rows": 16, "fit_rows_attached_component": 2,
        "cases_with_attached_component_rows": 1, "tool_candidates": 20,
        "tool_candidates_outside_fit": 6, "outside_fit_receptor_unobserved": 4,
        "outside_fit_peptide_unobserved": 0, "outside_fit_undetermined_label": 2,
        "max_abs_rate_difference_without_attached_components": 0.01,
    }  # fmt: skip
    audit: dict[str, object] = {
        "schema": "ringpepcert.research.population_audit.v1",
        "pairs_sha256": _sha(pairs),
        "comparison_set_excluded_cases": ["9XXX_A"],
        "comparison_set": section,
    }
    for key, value in changes.items():
        if key in section:
            section[key] = value
        else:
            audit[key] = value
    return audit


def _driver_with_toy_freeze(monkeypatch: pytest.MonkeyPatch, freeze: Path) -> ModuleType:
    """The driver, with its builder reading the toy freeze file instead of configs/."""
    driver = _load_driver()
    builder = driver._builder()
    monkeypatch.setattr(builder, "FREEZE_FILES", (freeze,))
    monkeypatch.setattr(driver, "_builder", lambda: builder)
    return driver


def test_population_training_checks_the_audit(tmp_path: Path) -> None:
    driver = _load_driver()
    _, pairs, _ = _toy5(tmp_path)
    good = _audit(pairs)
    kwargs = {
        "audit_path": tmp_path / "population_audit.json",
        "pairs_sha256": _sha(pairs),
        "audit_sha256": "0" * 64,
        "dropped": ["9XXX_A"],
        "table_counts": driver.table_counts(pairs, ["9XXX_A"]),
    }
    assert kwargs["table_counts"] == (16, 5)  # TOY5 without 9XXX_A: 4 + 4 + 3 + 2 + 3 rows
    fields = driver.population_training(good, **kwargs)
    assert fields["population_tool_candidates_5"] == 20
    assert fields["population_tool_candidates_outside_fit_5"] == 6
    assert fields["population_tool_candidates_outside_fit_5_receptor_unobserved"] == 4
    assert fields["population_tool_candidates_outside_fit_5_undetermined_label"] == 2
    assert fields["population_fit_rows_attached_component"] == 2
    assert fields["population_audit_file"] == "population_audit.json"
    assert "conditional on the pair being observed" in str(fields["p_contact_meaning"])
    assert "determinate" in str(fields["population"])

    for bad, message in (
        (_audit(pairs, schema="other"), "schema"),
        (_audit(pairs, pairs_sha256="1" * 64), "another pairs table"),
        (_audit(pairs, comparison_set_excluded_cases=[]), "leaves out"),
        (_audit(pairs, outside_fit_undetermined_label=3), "do not add up"),
        (_audit(pairs, tool_candidates_outside_fit=21), "do not add up"),
        (_audit(pairs, tool_candidates=-1), "is not a count"),
        (_audit(pairs, fit_rows=15), "the table without the left-out cases has 16 rows"),
        (_audit(pairs, cases=4), "in 5 cases"),
        (_audit(pairs, max_abs_rate_difference_without_attached_components=None), "rate"),
    ):
        with pytest.raises(ValueError, match=message):
            driver.population_training(bad, **kwargs)


def test_registered_driver_records_population_and_provenance(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end on a toy: the regression passes, and training and build_report.json carry
    the population record and the provenance (code digests of the files as they are now,
    library versions, the command line as given)."""
    split, pairs, freeze = _toy5(tmp_path)
    driver = _driver_with_toy_freeze(monkeypatch, freeze)

    # The toy's own out-of-fold figures, by the registered options without --gate-report.
    stub = {**SYNTHETIC_G5_REPORT, "G3": {"dev_cases_dropped_no_b3": ["9XXX_A"]}}
    base = [
        "--pairs", str(pairs), "--split", str(split), "--created", "2026-12-11",
        "--population-audit", str(tmp_path / "audit.json"),
    ]  # fmt: skip
    first = driver.registered_arguments(
        driver._parser().parse_args([*base, "--gate-report", "g.json", "--out", "pre"]), stub
    )
    at = first.index("--gate-report")
    first = first[:at] + first[at + 2 :]
    first[first.index("--out") + 1] = str(tmp_path / "pre")
    code, pre = driver._builder().execute(first)
    assert code == 0 and pre is not None
    capsys.readouterr()

    b2 = {
        "pairs": pre["n_pairs"], "cases": pre["n_cases"], "groups": pre["n_groups"],
        "brier_hierarchical": round(pre["b2_oof_hierarchical_brier"], 6),
        "brier_pooled": round(pre["b2_oof_pooled_brier"], 6),
        "brier_ci95_group_bootstrap": [0.1, 0.2],
    }  # fmt: skip
    gate = tmp_path / "gate.json"
    gate.write_text(
        json.dumps(
            {**stub, "G3": {**stub["G3"], "baselines": {"B2": b2}}, "G3_pi_prerecorded": {}}
        ),
        encoding="utf-8",
    )
    audit = tmp_path / "audit.json"
    audit.write_text(json.dumps(_audit(pairs)), encoding="utf-8")
    out = tmp_path / "bundle"
    argv = [*base, "--gate-report", str(gate), "--out", str(out)]

    assert driver.main(argv) == 0
    printed = json.loads(capsys.readouterr().out)
    written = json.loads((out / "build_report.json").read_text(encoding="utf-8"))
    assert printed == written
    assert written["registered_procedure"] == "yes"
    assert written["gate"]["regression"].startswith("reproduced")
    assert (pre["n_pairs"], pre["n_cases"], pre["n_groups"]) == (16, 5, 5)  # 9XXX_A left out

    training = load_bundle(Path(written["bundle_path"]))[0].training
    root = Path(__file__).resolve().parents[2]
    digests = [f"{_sha(root / path)}  {path}" for path in driver.BUILD_CODE]
    assert training["build_code_sha256"] == digests
    assert len(digests) == 8 and "scripts/research/build_b2_registered.py" in digests[3]
    assert training["build_command"] == ["python", "scripts/research/build_b2_registered.py", *argv]
    assert training["build_python"] == platform.python_version()
    assert training["build_numpy"] == np.__version__
    assert training["build_scikit_learn"] == sklearn.__version__
    assert training["build_pandas"] == pd.__version__
    for key in ("build_code_sha256", "build_command", "build_python", "build_scikit_learn"):
        assert written["provenance"][key] == training[key]
    assert training["population_tool_candidates_outside_fit_5"] == 6
    assert training["population_audit_sha256"] == _sha(audit)
    assert written["population"]["population_tool_candidates_5"] == 20
    assert "observable in an experimental structure" in written["notice"]

    # An existing report stops the run before anything is built; so does a stale audit.
    assert driver.main([*argv[:-1], str(out)]) == 2
    assert "build_report.json exists" in capsys.readouterr().err
    audit.write_text(json.dumps(_audit(pairs, pairs_sha256="2" * 64)), encoding="utf-8")
    other = tmp_path / "other"
    assert driver.main([*base, "--gate-report", str(gate), "--out", str(other)]) == 2
    assert "another pairs table" in capsys.readouterr().err
    assert not other.exists()
