"""R-04: the DEV pair table built from per-case gate shards, with the TEST shard never opened.

The inputs are synthetic: a split file with three DEV cases in two groups and one TEST
case, a shard per case (the TEST shard included) and one unrelated file. Every count and
rate below is derived by hand from the rows written here.
"""

from __future__ import annotations

import builtins
import csv
import hashlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.research

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "make_dev_pairs.py"
HEADER = "pdb,chain,split,group_id,i_pep,j_rec,label,b1_score,b2_k45,b2_k80,b3_prob,rank1_pose"

# Case 1AAA_A (group 1): labels 1,0,0,0 -> case mean 1/4; k45 = 3,0,1,0.
# Case 1BBB_B (group 1): labels 1,1     -> case mean 1;   k45 = 5,4.
# Case 1CCC_C (group 2): labels 0,0,0,0,1 -> case mean 1/5; k45 = 0,0,1,2,5; no b3_prob.
SHARDS = {
    "1AAA_A": [
        "1AAA,A,DEV,1,0,0,1,-3.1,0.6,1.0,0.9,2",
        "1AAA,A,DEV,1,0,1,0,-6.0,0.0,0.4,0.1,2",
        "1AAA,A,DEV,1,1,0,0,-4.4,0.2,0.8,0.3,2",
        "1AAA,A,DEV,1,1,1,0,-20.0,0.0,0.2,0.05,2",
    ],
    "1BBB_B": [
        "1BBB,B,DEV,1,0,3,1,-2.5,1.0,1.0,0.99,0",
        "1BBB,B,DEV,1,2,3,1,-3.0,0.8,1.0,0.95,0",
    ],
    "1CCC_C": [
        "1CCC,C,DEV,2,0,0,0,-7.0,0.0,0.2,,1",
        "1CCC,C,DEV,2,0,1,0,-6.5,0.0,0.6,,1",
        "1CCC,C,DEV,2,1,0,0,-5.0,0.2,1.0,,1",
        "1CCC,C,DEV,2,1,1,0,-4.9,0.4,1.0,,1",
        "1CCC,C,DEV,2,2,2,1,-3.3,1.0,1.0,,1",
    ],
    # TEST: must never be opened. Its rows would change every count if they were read.
    "2TTT_T": ["2TTT,T,TEST,9,0,0,1,-1.0,1.0,1.0,1.0,0"],
}


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_dev_pairs_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolve string annotations through sys.modules[cls.__module__]
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _inputs(tmp_path: Path, shards: dict[str, list[str]] | None = None) -> tuple[Path, Path]:
    split = _write(
        tmp_path / "split.csv",
        [
            "pdb,chain,group_id,split,paper",
            "1AAA,A,1,DEV,doi:10.1000/a",
            "1BBB,B,1,DEV,doi:10.1000/a",
            "1CCC,C,2,DEV,doi:10.1000/c",
            "2TTT,T,9,TEST,doi:10.1000/t",
        ],
    )
    folder = tmp_path / "shards"
    folder.mkdir()
    for case, rows in (shards or SHARDS).items():
        _write(folder / f"{case}.csv", [HEADER, *rows])
    _write(folder / "b3_unreadable.log", ["something_full_data_sample_0.json"])
    return split, folder


def _args(split: Path, shards: Path, out: Path, *extra: str) -> list[str]:
    return [
        "--shards", str(shards), "--split", str(split), "--out", str(out),
        "--allow-unfrozen-split", *extra,
    ]  # fmt: skip


def _refused(script: ModuleType, arguments: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    assert script.main(arguments) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    return captured.err


def test_hand_values_outputs_and_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Counts and rates by hand.

    All three DEV cases: 11 pairs, 4 positives, 3 cases, 2 groups.
    Hierarchical rate: group 1 = (1/4 + 1) / 2 = 0.625, group 2 = 1/5, mean 0.4125.
    Pooled rate: 4 / 11.
    Comparison set (cases with any b3_prob): 1AAA_A and 1BBB_B, 6 pairs, 3 positives,
    1 group; hierarchical 0.625, pooled 0.5; 1CCC_C dropped.
    k_label levels: 0 -> 4 rows, 1 -> 2, 2 -> 1, 3 -> 1, 4 -> 1, 5 -> 2.
    """
    script = _load_script()
    split, shards = _inputs(tmp_path)
    out = tmp_path / "out"
    assert script.main(_args(split, shards, out)) == 0
    captured = capsys.readouterr()
    assert "--allow-unfrozen-split" in captured.err

    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    counts = manifest["counts_all_dev"]
    assert (counts["cases"], counts["groups"], counts["pairs"], counts["positives"]) == (
        3, 2, 11, 4,
    )  # fmt: skip
    assert counts["hierarchical_positive_rate"] == pytest.approx(0.4125, abs=1e-15)
    assert counts["pooled_positive_rate"] == pytest.approx(4 / 11, abs=1e-15)
    assert counts["k_label_levels"] == {"0": 4, "1": 2, "2": 1, "3": 1, "4": 1, "5": 2}
    assert counts["dev_cases_in_split"] == 3 and counts["dev_cases_without_rows"] == []
    comparison = manifest["counts_comparison_set"]
    assert (comparison["cases"], comparison["groups"], comparison["pairs"]) == (2, 1, 6)
    assert comparison["hierarchical_positive_rate"] == pytest.approx(0.625, abs=1e-15)
    assert comparison["pooled_positive_rate"] == pytest.approx(0.5, abs=1e-15)
    assert comparison["dropped_cases"] == ["1CCC_C"]
    assert manifest["per_case"]["1BBB_B"] == {"group_id": "1", "rows": 2, "positives": 2}
    assert manifest["not_opened"] == {
        "test_cases_in_split": 1,
        "test_shards_in_folder": 1,
        "other_files_in_folder": 1,
    }

    pairs_bytes = (out / "pairs_DEV.csv").read_bytes()
    assert manifest["output"]["sha256"] == hashlib.sha256(pairs_bytes).hexdigest()
    assert b"\r" not in pairs_bytes
    for name, digest in manifest["inputs"]["dev_shard_sha256"].items():
        assert digest == hashlib.sha256((shards / name).read_bytes()).hexdigest()
    assert sorted(manifest["inputs"]["dev_shard_sha256"]) == [
        "1AAA_A.csv", "1BBB_B.csv", "1CCC_C.csv",
    ]  # fmt: skip
    script_digest = hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
    assert manifest["script_sha256"] == script_digest

    rows = list(csv.DictReader(io.StringIO(pairs_bytes.decode("utf-8"))))
    assert list(rows[0]) == list(script.OUT_COLUMNS)
    assert len(rows) == 11
    assert rows[0] == {
        "case_pdb": "1AAA", "case_chain": "A", "peptide_residue_id": "0",
        "receptor_residue_id": "0", "k_label": "3", "y": "1", "c_star_A": "4.5",
        "group_id": "1", "b1_score": "-3.1", "b2_k80": "1.0", "b3_prob": "0.9",
        "rank1_pose": "2",
    }  # fmt: skip
    assert [r["k_label"] for r in rows] == ["3", "0", "1", "0", "5", "4", "0", "0", "1", "2", "5"]
    assert [r["b3_prob"] for r in rows[6:]] == [""] * 5  # copied unchanged, empty stays empty
    assert all(r["case_pdb"] != "2TTT" for r in rows)


def test_test_shard_is_never_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """open() spy: every file the run opens is recorded; the TEST shard is not among them.

    ``builtins.open`` and ``io.open`` are the same function; both names are replaced, so
    ``open(...)`` in the script and ``Path.open`` (which calls ``io.open``) are both seen.
    """
    script = _load_script()
    split, shards = _inputs(tmp_path)
    out = tmp_path / "out"
    opened: list[Path] = []
    real_open = builtins.open

    def spy(file: object, *args: object, **kwargs: object) -> object:
        if not isinstance(file, int):
            opened.append(Path(os.fspath(file)))  # type: ignore[arg-type]
        return real_open(file, *args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy)
    assert script.main(_args(split, shards, out)) == 0
    monkeypatch.undo()
    capsys.readouterr()

    in_folder = [p.name for p in opened if p.parent == shards]
    assert sorted(in_folder) == ["1AAA_A.csv", "1BBB_B.csv", "1CCC_C.csv"]  # once each
    assert "2TTT_T.csv" not in {p.name for p in opened}
    assert "b3_unreadable.log" not in {p.name for p in opened}
    assert split in opened  # the spy does see Path.open (load_split, check_split_file)


def test_missing_dev_shard_stops_before_reading(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _load_script()
    split, shards = _inputs(tmp_path)
    (shards / "1BBB_B.csv").unlink()
    out = tmp_path / "out"
    err = _refused(script, _args(split, shards, out), capsys)
    assert "1 DEV shard(s) missing: 1BBB_B.csv" in err
    assert not out.exists()


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("1AAA,A,TEST,1,0,0,1,-3.1,0.6,1.0,0.9,2", "split is 'TEST'"),
        ("1AAB,A,DEV,1,0,0,1,-3.1,0.6,1.0,0.9,2", "row names case 1AAB_A, file is 1AAA_A"),
        ("1AAA,A,DEV,7,0,0,1,-3.1,0.6,1.0,0.9,2", "group_id '7' differs from the split file"),
        ("1AAA,A,DEV,1,0,0,2,-3.1,0.6,1.0,0.9,2", "label '2' is not 0 or 1"),
        ("1AAA,A,DEV,1,0,0,1,-3.1,0.3,1.0,0.9,2", "b2_k45 '0.3' is not k/5"),
        # the count k instead of the fraction k/5: 5 * 3 = 15 is out of range
        ("1AAA,A,DEV,1,0,0,1,-3.1,3,1.0,0.9,2", "b2_k45 '3' is not k/5"),
        ("1AAA,A,DEV,1,0,0,1,-3.1,0.6,0.4,0.9,2", "b2_k80 '0.4' is not k/5 with 1 <= k80"),
        ("1AAA,A,DEV,1,0,1,1,-3.1,0.6,1.0,0.9,2", "pair (i_pep, j_rec) = (0, 1) repeats"),
        ("1AAA,A,DEV,1,0,0,1,-21.0,0.6,1.0,0.9,2", "b1_score '-21.0' is not in [-20, 0]"),
        ("1AAA,A,DEV,1,0,0,1,-3.1,0.6,1.0,1.5,2", "b3_prob '1.5' is not in [0, 1]"),
        ("1AAA,A,DEV,1,0,0,1,-3.1,0.6,1.0,0.9,3", "rank1_pose takes ['2', '3']"),
    ],
)
def test_bad_row_stops_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str, message: str
) -> None:
    script = _load_script()
    shards = {**SHARDS, "1AAA_A": [row, *SHARDS["1AAA_A"][1:]]}
    split, folder = _inputs(tmp_path, shards)
    out = tmp_path / "out"
    err = _refused(script, _args(split, folder, out), capsys)
    assert message in err and "nothing was written" in err
    assert not out.exists()


def test_wrong_header_and_existing_outputs_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _load_script()
    split, shards = _inputs(tmp_path)
    good = (shards / "1CCC_C.csv").read_text(encoding="utf-8")
    (shards / "1CCC_C.csv").write_text(
        good.replace("b2_k45", "k45"), encoding="utf-8", newline="\n"
    )
    out = tmp_path / "out"
    assert "is not the gate header" in _refused(script, _args(split, shards, out), capsys)
    assert not out.exists()

    (shards / "1CCC_C.csv").write_text(good, encoding="utf-8", newline="\n")
    assert script.main(_args(split, shards, out)) == 0
    capsys.readouterr()
    assert "already holds" in _refused(script, _args(split, shards, out), capsys)
    assert script.main(_args(split, shards, out, "--overwrite")) == 0


def test_split_file_must_be_the_frozen_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without the override a split file other than the registered one stops the run."""
    script = _load_script()
    split, shards = _inputs(tmp_path)
    out = tmp_path / "out"
    arguments = [a for a in _args(split, shards, out) if a != "--allow-unfrozen-split"]
    assert "is not the frozen split file" in _refused(script, arguments, capsys)
    assert not out.exists()


def test_output_feeds_the_b2_builder_hand_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """pairs_DEV.csv goes through build_b2_bundle.py unchanged (registered defaults, 2 folds).

    GroupKFold(2) on group 1 (6 rows) and group 2 (5 rows): group 1 -> fold 0, group 2 ->
    fold 1. Unweighted isotonic fits, knots after scikit-learn drops interior points whose
    y equals both neighbours:

    * held-out group 1, fitted on group 2 (k 0,0,1,2,5 / y 0,0,0,0,1): knots x 0, 0.4, 1 with
      y 0, 0, 1. Predictions: k=3 -> 1/3, k=4 -> 2/3, k=0,1 -> 0, k=5 -> 1.
      1AAA_A squared errors 4/9, 0, 0, 0 -> mean 1/9; 1BBB_B 0, 1/9 -> mean 1/18;
      group mean 1/12.
    * held-out group 2, fitted on group 1 (k 3,0,1,0,5,4 / y 1,0,0,0,1,1): knots x 0, 0.2,
      0.6, 1 with y 0, 0, 1, 1. Predictions: k=0,1 -> 0, k=2 -> 1/2, k=5 -> 1.
      1CCC_C squared errors 0, 0, 0, 1/4, 0 -> mean 1/20.

    Hierarchical Brier (1/12 + 1/20) / 2 = 1/15; pooled (4/9 + 1/9 + 1/4) / 11 = 29/396.
    """
    script = _load_script()
    split, shards = _inputs(tmp_path)
    out = tmp_path / "out"
    assert script.main(_args(split, shards, out)) == 0
    capsys.readouterr()

    builder_path = SCRIPT.parent / "build_b2_bundle.py"
    spec = importlib.util.spec_from_file_location("build_b2_bundle_from_r04", builder_path)
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    arguments = [
        "--pairs", str(out / "pairs_DEV.csv"), "--split", str(split),
        "--out", str(tmp_path / "bundle"), "--bundle-id", "b2-from-r04",
        "--label-basis", "not_applicable", "--c-star-A", "4.5", "--created", "2026-12-11",
        "--engine", "synthetic-fixture", "--n-splits", "2", "--n-boot", "200",
        "--allow-unfrozen-split",
    ]  # fmt: skip
    assert builder.main(arguments) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["n_pairs"], report["n_cases"], report["n_groups"]) == (11, 3, 2)
    assert report["c_star_A_source"] == "table column"
    assert report["folds"]["fold_of_group"] == ["1:0", "2:1"]
    assert report["b2_oof_hierarchical_brier"] == pytest.approx(1 / 15, abs=1e-12)
    assert report["b2_oof_pooled_brier"] == pytest.approx(29 / 396, abs=1e-12)
    assert report["hierarchical_base_rate"] == pytest.approx(0.4125, abs=1e-12)
