"""B2 baseline bundle: build, write, load through the inference path, score k_label 0..5.

The script tests run on synthetic identifiers and synthetic labels only. Their split files
are written by the test, so they are not the frozen split file; they either pass
``--allow-unfrozen-split`` or point the script at freeze files written by the test.
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
from types import ModuleType

import numpy as np
import pandas as pd
import pytest

from ringpepcert.contracts import Bundle
from ringpepcert.errors import RingpepCertError
from ringpepcert.predict.bundle import get_bundle, load_bundle
from ringpepcert.predict.score import score_pairs
from ringpepcert.research.bundle_builder import (
    build_b2_bundle,
    check_unique_pairs,
    table_c_star_source,
    write_bundle,
)
from ringpepcert.research.calibration import fit_isotonic
from ringpepcert.research.metrics import hierarchical_base_rate, hierarchical_weights
from ringpepcert.research.splits import (
    SplitFileCheck,
    SplitRow,
    SplitTable,
    SplitViolation,
    case_key,
)
from ringpepcert.settings import load_settings
from ringpepcert.types import PairTable

pytestmark = pytest.mark.research

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "research" / "build_b2_bundle.py"

# rows and positives per k_label level; positive rates 0, 0.25, 0.75, 0.25, 0.75, 1.
# Levels 2 and 3 violate monotonicity and are pooled: (3 + 1) / (4 + 4) = 0.5.
COUNTS = {0: (10, 0), 1: (4, 1), 2: (4, 3), 3: (4, 1), 4: (4, 3), 5: (5, 5)}
EXPECTED = [0.0, 0.25, 0.5, 0.5, 0.75, 1.0]
# Squared error of one case under EXPECTED, summed over its 31 rows:
#   k=0: 10 rows, p=0, y=0                               -> 0
#   k=1: p=0.25; 1 positive (0.75^2) + 3 negatives (0.25^2) = 0.5625 + 0.1875 -> 0.75
#   k=2,3: p=0.5; 8 rows * 0.25                          -> 2.0
#   k=4: p=0.75; 3 positives (0.0625) + 1 negative (0.5625) -> 0.75
#   k=5: 5 rows, p=1, y=1                                -> 0
CASE_SQUARED_ERROR = 3.5


def _pairs(
    case: tuple[str, str] = ("9AAA", "A"), group: str = "1", *, levels: tuple[int, ...] = ()
) -> pd.DataFrame:
    """One synthetic case: the rows of ``COUNTS`` (only ``levels`` if given), unique pair ids."""
    k_label: list[int] = []
    y: list[int] = []
    for k, (n, positives) in COUNTS.items():
        if levels and k not in levels:
            continue
        k_label += [k] * n
        y += [1] * positives + [0] * (n - positives)
    return pd.DataFrame(
        {
            "case_pdb": case[0],
            "case_chain": case[1],
            "group_id": group,
            "peptide_residue_id": "P:1:ALA",
            "receptor_residue_id": [f"R:{j + 1}:GLY" for j in range(len(k_label))],
            "k_label": k_label,
            "y": y,
        }
    )


def _split_table(pairs: pd.DataFrame, split: str = "DEV") -> SplitTable:
    """A synthetic split table that lists every case of ``pairs`` under its ``group_id``."""
    table: SplitTable = {}
    rows = pairs[["case_pdb", "case_chain", "group_id"]].drop_duplicates()
    for pdb, chain, group in rows.itertuples(index=False, name=None):
        key = case_key(pdb, chain)
        table[key] = SplitRow(key[0], key[1], str(group), split, "synthetic")
    return table


def _build(pairs: pd.DataFrame, **overrides: object) -> Bundle:
    arguments: dict[str, object] = {
        "bundle_id": "b2-test-synthetic",
        "label_basis": "not_applicable",
        "label_basis_detail": {"note": "synthetic test table"},
        "engines": ["synthetic-fixture"],
        "conditions": ["*"],
        "c_star_A": 4.5,
        "created": "2026-12-08",
        "training": {"source": "synthetic"},
        "weighting": "uniform",
        "split_table": _split_table(pairs),
    }
    arguments.update(overrides)
    return build_b2_bundle(pairs, **arguments)  # type: ignore[arg-type]


def _k_table(c_star_A: float) -> PairTable:
    k = np.arange(6)
    return PairTable(
        peptide_ids=[f"B:{i + 1}:ALA" for i in k],
        receptor_ids=["A:10:GLY"] * 6,
        distances=np.full((6, 5), 4.0),
        k_label=k,
        k8=np.full(6, 5),
        features={"k_label_frac": k / 5},
        status=["ok"] * 6,
        reason_codes=[[] for _ in k],
        c_star_A=c_star_A,
        candidate_radius_A=8.0,
        n_poses=5,
    )


def _two_group_table() -> pd.DataFrame:
    """Group 1: one case, one pair (k=1, y=1). Group 2: one case, three pairs (k=1, y=0)."""
    return pd.DataFrame(
        {
            "case_pdb": ["9AAA", "9BBB", "9BBB", "9BBB"],
            "case_chain": ["A", "B", "B", "B"],
            "group_id": ["1", "2", "2", "2"],
            "peptide_residue_id": "P:1:ALA",
            "receptor_residue_id": ["R:1:GLY", "R:1:GLY", "R:2:GLY", "R:3:GLY"],
            "k_label": [1, 1, 1, 1],
            "y": [1, 0, 0, 0],
        }
    )


def test_b2_bundle_scores_k_levels_through_the_inference_path(tmp_path: Path) -> None:
    bundle = _build(_pairs())
    assert bundle.bundle_kind == "baseline_b2_dev"
    assert bundle.features == ["k_label_frac"] and len(bundle.members) == 1
    assert bundle.training["n_pairs"] == 31 and bundle.training["n_positive_pairs"] == 13

    out = tmp_path / "café bundles" / "with space"
    path = write_bundle(bundle, out)
    assert path.name == "b2-test-synthetic.bundle.json"
    loaded, digest = load_bundle(path)
    assert loaded == bundle

    settings = load_settings(
        restrict_paths=False, state_dir=str(tmp_path / "state"), bundle_dirs=[str(out)], env={}
    )
    assert get_bundle(settings, "b2-test-synthetic") == (bundle, digest)

    p, out_of_range = score_pairs(_k_table(bundle.c_star_A), loaded)
    np.testing.assert_allclose(p, EXPECTED, atol=1e-12)
    assert not out_of_range.any()


def test_hierarchical_weighting_hand_value() -> None:
    # Group 1: one case, one pair, k_label=1, y=1.  Group 2: one case, three pairs, k_label=1, y=0.
    # Uniform: 1/4 = 0.25.  Hierarchical: each group weighs 1/2 -> 0.5 * 1 + 0.5 * 0 = 0.5.
    pairs = _two_group_table()
    table = _k_table(4.5)
    p_uniform, _ = score_pairs(table, _build(pairs, weighting="uniform"))
    p_hier, out_of_range = score_pairs(table, _build(pairs, weighting="hierarchical"))
    assert p_uniform[1] == pytest.approx(0.25, abs=1e-12)
    assert p_hier[1] == pytest.approx(0.5, abs=1e-12)
    # Only k_label=1 was seen in calibration; every other level is clipped and flagged.
    assert out_of_range.tolist() == [True, False, True, True, True, True]


def test_write_bundle_registers_digest_and_tampering_is_detected(tmp_path: Path) -> None:
    out = tmp_path / "bundles"
    out.mkdir()
    other = "0" * 64 + "  other.bundle.json\n"
    (out / "SHA256SUMS").write_text(other, encoding="utf-8", newline="\n")

    path = write_bundle(_build(_pairs()), out)
    raw = path.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"}\n")
    sums = (out / "SHA256SUMS").read_text(encoding="utf-8")
    assert sums.startswith(other) and sums.count("\n") == 2
    assert sums.splitlines()[1].split() == [load_bundle(path)[1], path.name]

    with pytest.raises(FileExistsError):
        write_bundle(_build(_pairs()), out)
    write_bundle(_build(_pairs()), out, overwrite=True)
    assert (out / "SHA256SUMS").read_text(encoding="utf-8").count(path.name) == 1

    path.write_bytes(raw.replace(b'"not_applicable"', b'"confirmed"'))
    with pytest.raises(RingpepCertError) as caught:
        load_bundle(path)
    assert caught.value.item.code == "bundle_invalid"


def test_build_refuses_bad_input_and_has_no_default_label_basis() -> None:
    parameter = inspect.signature(build_b2_bundle).parameters["label_basis"]
    assert parameter.default is inspect.Parameter.empty

    pairs = _pairs()
    with pytest.raises(ValueError, match="between 0 and 5"):
        _build(pairs.assign(k_label=6))
    with pytest.raises(ValueError, match="between 0 and 5"):
        _build(pairs.assign(k_label=2.5))
    with pytest.raises(ValueError, match="NaN"):
        _build(pairs.assign(y=np.nan))
    with pytest.raises(ValueError, match="0 or 1"):
        _build(pairs.assign(y=2))
    with pytest.raises(ValueError, match="computed key"):
        _build(pairs, training={"n_pairs": 1})
    with pytest.raises(ValueError, match="computed key"):
        _build(pairs, training={"split": "DEV"})  # only the builder may state what it checked
    with pytest.raises(ValueError, match="computed key"):
        _build(pairs, training={"split_sha256": "a" * 64})  # reserved without a split_check too


def test_build_b2_bundle_requires_split_table_and_refuses_a_non_dev_case() -> None:
    """research-guard-1: the DEV guard runs on every call; it cannot be left out.

    The frame holds case 9AAA_A (DEV) and case 9TTT_T, which the split table marks TEST.
    Before the fix the call without ``split_table`` returned a bundle with n_cases = 2
    whose notice said "fitted on DEV cases only".
    """
    parameter = inspect.signature(build_b2_bundle).parameters["split_table"]
    assert parameter.default is inspect.Parameter.empty
    assert parameter.kind is inspect.Parameter.KEYWORD_ONLY

    dev = _pairs(("9AAA", "A"), "1")
    other = _pairs(("9TTT", "T"), "99")
    mixed = pd.concat([dev, other], ignore_index=True)
    with pytest.raises(TypeError, match="split_table"):
        _build_without_split(mixed)

    table = {**_split_table(dev), **_split_table(other, split="TEST")}
    with pytest.raises(SplitViolation, match=r"9TTT_T \(TEST\)"):
        _build(mixed, split_table=table)
    with pytest.raises(SplitViolation, match="not in the split file"):
        _build(mixed, split_table=_split_table(dev))  # 9TTT_T is unknown to this table
    # A group_id column that contradicts the split table is refused, not overwritten.
    with pytest.raises(ValueError, match="disagrees with the split file"):
        _build(dev.assign(group_id="7"), split_table=_split_table(dev))
    assert _build(dev, split_table=table).training["n_cases"] == 1


def _build_without_split(pairs: pd.DataFrame) -> Bundle:
    return build_b2_bundle(  # type: ignore[call-arg]
        pairs,
        bundle_id="b2-test-synthetic",
        label_basis="not_applicable",
        label_basis_detail={},
        engines=["synthetic-fixture"],
        conditions=["*"],
        c_star_A=4.5,
        created="2026-12-08",
        training={},
    )


def test_notice_states_only_what_was_checked() -> None:
    """rules-7: the notice claims a check only if that check ran, and names who ran it.

    Three situations, same table (31 pairs, 1 case, 1 group):
    no statement about the split file; a file whose digest equals the registered one;
    a file whose digest differs. "DEV cases only" in absolute terms is never written.
    """
    pairs = _pairs()
    sha, other = "a" * 64, "b" * 64

    silent = _build(pairs)
    assert "fitted on 31 labelled candidate pairs (1 cases, 1 groups)" in silent.notice
    assert "marked DEV in the split table it was given" in silent.notice
    assert "not stated to the builder" in silent.notice
    assert "DEV cases only" not in silent.notice and "registered" not in silent.notice
    assert silent.training["split"] == "DEV" and silent.training["split_frozen"] == "not stated"
    assert "split_sha256" not in silent.training

    frozen = _build(pairs, split_check=SplitFileCheck("split_v1.csv", sha, sha))
    assert "split_v1.csv (SHA-256 aaaaaaaaaaaa...)" in frozen.notice
    assert "has the digest registered in the project's freeze files" in frozen.notice
    assert "NOT" not in frozen.notice
    assert frozen.training["split_frozen"] == "yes"
    assert frozen.training["split_sha256"] == sha and frozen.training["frozen_split_sha256"] == sha

    edited = _build(pairs, split_check=SplitFileCheck("my_split.csv", other, sha))
    assert "is NOT the frozen split file" in edited.notice
    assert "DEV here means what that file says" in edited.notice
    assert edited.training["split_frozen"] == "no"
    assert edited.training["split_file"] == "my_split.csv"

    unknown = _build(pairs, split_check=SplitFileCheck("s.csv", other, None, "unreadable"))
    assert "no registered digest was available" in unknown.notice
    assert unknown.training["split_frozen"] == "no"
    assert "frozen_split_sha256" not in unknown.training


@pytest.mark.parametrize("label", [0, 1])
def test_build_refuses_labels_of_one_class(label: int) -> None:
    """research-degenerate-1: with y = c on every row the fit is the constant c.

    The calibrator would have the knots y = [c, c], p_contact = c for every k_label, and
    the Brier score of those predictions on these labels is (c - c)^2 = 0 exactly: a
    perfect-looking number that shows nothing. Before the fix the bundle was returned.
    """
    with pytest.raises(ValueError, match=f"one class only \\(y = {label} on all 31 rows\\)"):
        _build(_pairs().assign(y=label))


def test_build_refuses_another_cutoff_than_the_fixed_one() -> None:
    """rules-2 / research-cstar-1: c* is 4.5 A; a table at another cutoff is not usable.

    ``table_c_star_source``: no column -> "flag only" (nothing checked); a column holding
    4.5 on every row -> "table column"; 6.0 on every row, or 4.5 and 6.0 mixed -> refused.
    """
    pairs = _pairs()
    with pytest.raises(ValueError, match="fixed at 4.5 A"):
        _build(pairs, c_star_A=6.0)

    assert table_c_star_source(pairs, 4.5) == "flag only"
    assert table_c_star_source(pairs.assign(c_star_A=4.5), 4.5) == "table column"
    assert table_c_star_source(pairs.assign(c_star_A="4.50"), 4.5) == "table column"
    with pytest.raises(ValueError, match=r"computed at c_star_A = 6 .* c_star_A = 4.5 was stated"):
        table_c_star_source(pairs.assign(c_star_A=6.0), 4.5)
    mixed = pairs.assign(c_star_A=[4.5, 6.0] * 15 + [4.5])
    with pytest.raises(ValueError, match="one finite value on every row"):
        table_c_star_source(mixed, 4.5)
    with pytest.raises(ValueError, match="one finite value on every row"):
        table_c_star_source(pairs.assign(c_star_A=np.nan), 4.5)
    with pytest.raises(ValueError, match="must be numeric"):
        table_c_star_source(pairs.assign(c_star_A="four and a half"), 4.5)

    assert _build(pairs).training["c_star_A_source"] == "flag only"
    assert _build(pairs.assign(c_star_A=4.5)).training["c_star_A_source"] == "table column"
    with pytest.raises(ValueError, match="computed at c_star_A = 6"):
        _build(pairs.assign(c_star_A=6.0))


def test_repeated_pair_row_moves_weights_and_fit_hand_value() -> None:
    """research-input-1: why a repeated row is refused, with the numbers worked out.

    Clean table: G1 / case A has the pairs a1 (k=1, y=1) and a2 (k=1, y=0); G2 / case B has
    b1 (k=1, y=0). S = 2 groups, one case each, n_A = 2, n_B = 1, so the hierarchical
    weights 1 / (S * m_g * n_i) are 1/4, 1/4, 1/2. All rows have the score 1/5, so the
    isotonic fit is the weighted positive rate: (1/4 * 1) / 1 = 0.25, which is also the
    hierarchical base rate.

    Row a1 present three times: n_A = 4, weights 1/8 on each of A's four rows and 1/2 on
    b1. Case A still weighs 1/2 in total, but a1 now holds 3/4 of it instead of 1/2. The
    weighted positive rate is 3 * 1/8 = 0.375: the fit moved from 0.25 to 0.375 and the
    row count from 3 to 5, with nothing wrong in any single row. Uniform weights move
    too: 1/3 -> 3/5.
    """
    clean = pd.DataFrame(
        {
            "case_pdb": ["9AAA", "9AAA", "9BBB"],
            "case_chain": ["A", "A", "B"],
            "group_id": ["G1", "G1", "G2"],
            "peptide_residue_id": ["P:1:ALA", "P:2:ALA", "P:1:ALA"],
            "receptor_residue_id": ["R:1:GLY", "R:1:GLY", "R:1:GLY"],
            "k_label": [1, 1, 1],
            "y": [1, 0, 0],
        }
    )
    repeated = pd.concat([clean, clean.iloc[[0, 0]]], ignore_index=True)
    score = np.full(5, 0.2)

    np.testing.assert_allclose(hierarchical_weights(clean), [0.25, 0.25, 0.5])
    np.testing.assert_allclose(hierarchical_weights(repeated), [0.125, 0.125, 0.5, 0.125, 0.125])
    assert hierarchical_base_rate(clean) == pytest.approx(0.25, abs=1e-15)
    assert hierarchical_base_rate(repeated) == pytest.approx(0.375, abs=1e-15)
    fit_clean = fit_isotonic(score[:3], clean["y"], hierarchical_weights(clean))
    fit_repeated = fit_isotonic(score, repeated["y"], hierarchical_weights(repeated))
    assert fit_clean.predict([0.2])[0] == pytest.approx(0.25, abs=1e-15)
    assert fit_repeated.predict([0.2])[0] == pytest.approx(0.375, abs=1e-15)
    assert fit_isotonic(score, repeated["y"]).predict([0.2])[0] == pytest.approx(0.6, abs=1e-15)

    check_unique_pairs(clean)  # same pair ids in two different cases are not a repeat
    with pytest.raises(ValueError, match=r"3 row\(s\) repeat .* in 1 case\(s\): 9AAA_A"):
        check_unique_pairs(repeated)
    with pytest.raises(ValueError, match="repeat"):
        _build(repeated)
    # White space around an id does not make a second pair.
    spaced = pd.concat([clean, clean.iloc[[0]].assign(peptide_residue_id=" P:1:ALA ")])
    with pytest.raises(ValueError, match=r"2 row\(s\) repeat"):
        check_unique_pairs(spaced)
    with pytest.raises(ValueError, match="lacks column"):
        check_unique_pairs(clean.drop(columns="receptor_residue_id"))
    with pytest.raises(ValueError, match="empty id"):
        check_unique_pairs(clean.assign(receptor_residue_id=["R:1:GLY", "", "R:1:GLY"]))


# --------------------------------------------------------------------------- the script

CASES = [("1E10", "NA"), ("9AAB", "B"), ("9AAC", "C"), ("9AAD", "D"), ("9AAE", "E"), ("9AAF", "F")]
TEST_ROW = pd.DataFrame(
    {
        "case_pdb": ["9TTT"],
        "case_chain": ["T"],
        "peptide_residue_id": ["P:1:ALA"],
        "receptor_residue_id": ["R:1:GLY"],
        "k_label": [5],
        "y": [1],
    }
)


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_b2_bundle_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_split(path: Path, rows: list[tuple[str, str, str, str]]) -> Path:
    lines = ["pdb,chain,group_id,split,paper"]
    for i, (pdb, chain, group, split) in enumerate(rows):
        lines.append(f"{pdb},{chain},{group},{split},doi:10.1000/{i}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def _write_pairs(path: Path, frames: list[pd.DataFrame]) -> Path:
    table = pd.concat(frames, ignore_index=True)
    table.drop(columns="group_id", errors="ignore").to_csv(path, index=False, lineterminator="\n")
    return path


def _script_inputs(tmp_path: Path, *, with_test_row: bool) -> tuple[Path, Path]:
    """Six DEV cases with identical tables in six groups, and one TEST case in the split file."""
    rows = [(pdb, chain, str(i + 1), "DEV") for i, (pdb, chain) in enumerate(CASES)]
    split = _write_split(tmp_path / "split.csv", [*rows, ("9TTT", "T", "99", "TEST")])
    frames = [_pairs(case) for case in CASES] + ([TEST_ROW] if with_test_row else [])
    return split, _write_pairs(tmp_path / "pairs.csv", frames)


def _script_args(
    split: Path, pairs: Path, out: Path, *extra: str, frozen: bool = False
) -> list[str]:
    """Arguments of a run; ``frozen=True`` leaves out ``--allow-unfrozen-split``."""
    arguments = [
        "--pairs", str(pairs), "--split", str(split), "--out", str(out),
        "--bundle-id", "b2-script-test", "--label-basis", "not_applicable",
        "--c-star-A", "4.5", "--created", "2026-12-08", "--weighting", "uniform",
        "--engine", "synthetic-fixture", "--n-boot", "200",
    ]  # fmt: skip
    if "--c-star-A" in extra:  # a test that overrides the cutoff gives its own value
        position = arguments.index("--c-star-A")
        del arguments[position : position + 2]
    return [*arguments, *extra, *([] if frozen else ["--allow-unfrozen-split"])]


def _freeze_files(folder: Path, split: Path) -> tuple[Path, Path]:
    """Two freeze files, in the two layouts of the real ones, that register ``split``."""
    digest = hashlib.sha256(split.read_bytes()).hexdigest()
    first = folder / "FREEZE_a.sha256"
    first.write_text(
        f"# FREEZE a  (test)\n{'0' * 64}  config/gonogo.yaml\n{digest}  config/split_v1.csv\n",
        encoding="utf-8",
        newline="\n",
    )
    second = folder / "FREEZE_b.sha256"
    second.write_text(f"{digest}  config/split_v1.csv\n", encoding="utf-8", newline="\n")
    return first, second


def _refused(script: ModuleType, arguments: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    """Run the script, require exit code 2 with nothing on stdout, return stderr."""
    assert script.main(arguments) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    return captured.err


def test_regression_script_refuses_a_table_with_a_test_case(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _load_script()
    split, pairs = _script_inputs(tmp_path, with_test_row=True)
    out = tmp_path / "out"
    assert "9TTT_T" in _refused(script, _script_args(split, pairs, out), capsys)
    assert not out.exists()


def test_script_builds_a_loadable_bundle_from_dev_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    script = _load_script()
    split, pairs = _script_inputs(tmp_path, with_test_row=False)
    # Freeze files that register some other file, so the outcome does not depend on the
    # repository's own freeze files: this split is then "not the frozen one" by digest.
    script.FREEZE_FILES = _freeze_files(tmp_path, pairs)
    out = tmp_path / "out"
    assert script.main(_script_args(split, pairs, out)) == 0
    captured = capsys.readouterr()
    assert "--allow-unfrozen-split" in captured.err  # the override is announced, not silent
    report = json.loads(captured.out)
    assert (report["n_cases"], report["n_groups"], report["n_pairs"]) == (6, 6, 186)
    assert [report["p_contact_by_k_label"][str(k)] for k in range(6)] == pytest.approx(EXPECTED)

    bundle, digest = load_bundle(Path(report["bundle_path"]))
    assert digest == report["bundle_sha256"]
    assert bundle.training["split"] == "DEV" and bundle.training["n_groups"] == 6
    assert bundle.training["split_frozen"] == "no" and report["split_frozen"] == "no"
    assert bundle.training["c_star_A_source"] == "flag only"
    assert "is NOT the frozen split file" in bundle.notice
    # Every case has the same table, so the out-of-fold calibrators equal the full one:
    # hierarchical Brier = pooled Brier of one case = sum over levels of n * r * (1 - r) / 31,
    # with pooled rates r: (4*0.25*0.75 + 8*0.5*0.5 + 4*0.75*0.25) / 31 = 3.5 / 31.
    assert report["b2_oof_hierarchical_brier"] == pytest.approx(3.5 / 31, abs=1e-12)
    assert report["b2_oof_brier_ci95"] == pytest.approx([3.5 / 31, 3.5 / 31], abs=1e-12)
    assert "not the score of the stored calibrator" in report["b2_oof_brier_is"]


def test_script_refuses_a_split_file_that_is_not_the_frozen_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """research-guard-1 / rules-7: the split file is compared with the registered digest.

    Scenario of the finding. The registered split marks 9TTT_T as TEST. An edited copy
    marks it DEV, and the pair table holds a row of 9TTT_T. Every case of the table is
    then "DEV" according to the file that is handed in, so the case guard passes; only the
    digest of the file shows that it is not the registered one. Before the fix the script
    exited 0 with n_cases = 7.

    Hand values of the last run: 6 cases of 31 rows + the single 9TTT_T row = 187 pairs,
    7 cases, 7 groups (9TTT_T is group 99).
    """
    script = _load_script()
    split, pairs = _script_inputs(tmp_path, with_test_row=False)
    out = tmp_path / "out"

    # (1) Against the repository's freeze files a synthetic split is never the frozen one.
    err = _refused(script, _script_args(split, pairs, out, frozen=True), capsys)
    assert "is not the frozen split file" in err and "--allow-unfrozen-split" in err
    assert not out.exists()

    # (2) Freeze files that register this split: accepted without the override.
    script.FREEZE_FILES = _freeze_files(tmp_path, split)
    assert script.main(_script_args(split, pairs, out, frozen=True)) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    bundle, _ = load_bundle(Path(json.loads(captured.out)["bundle_path"]))
    assert bundle.training["split_frozen"] == "yes"
    assert bundle.training["split_sha256"] == bundle.training["frozen_split_sha256"]
    assert "has the digest registered in the project's freeze files" in bundle.notice

    # (3) The edited copy with the TEST case relabelled DEV, and a table that holds the case.
    edited = tmp_path / "split_edited.csv"
    edited.write_text(
        split.read_text(encoding="utf-8").replace("9TTT,T,99,TEST", "9TTT,T,99,DEV"),
        encoding="utf-8",
        newline="\n",
    )
    leaky = _write_pairs(tmp_path / "leaky.csv", [*[_pairs(case) for case in CASES], TEST_ROW])
    out_edited = tmp_path / "out_edited"
    err = _refused(script, _script_args(edited, leaky, out_edited, frozen=True), capsys)
    assert err.startswith("split violation, nothing was written")
    assert "is not the frozen split file" in err
    assert not out_edited.exists()

    # (4) With the override the run goes on, and the bundle says what happened.
    assert script.main(_script_args(edited, leaky, out_edited)) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["n_pairs"], report["n_cases"], report["n_groups"]) == (187, 7, 7)
    bundle, _ = load_bundle(Path(report["bundle_path"]))
    assert bundle.training["split_frozen"] == "no"
    assert bundle.training["split_sha256"] != bundle.training["frozen_split_sha256"]
    assert "is NOT the frozen split file" in bundle.notice

    # (5) Freeze files that disagree register no digest at all: nothing counts as frozen.
    first, second = script.FREEZE_FILES
    second.write_text(f"{'1' * 64}  config/split_v1.csv\n", encoding="utf-8", newline="\n")
    err = _refused(script, _script_args(split, pairs, tmp_path / "out5", frozen=True), capsys)
    assert "no registered digest could be read" in err and "disagree" in err
    assert not (tmp_path / "out5").exists()


def test_script_refuses_other_c_star(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """rules-2: ``--c-star-A 6.0`` used to exit 0 and write a bundle with c_star_A 6.0."""
    script = _load_script()
    split, pairs = _script_inputs(tmp_path, with_test_row=False)
    out = tmp_path / "out"
    err = _refused(script, _script_args(split, pairs, out, "--c-star-A", "6.0"), capsys)
    assert "--c-star-A must be 4.5" in err
    assert not out.exists()


def test_script_refuses_a_cutoff_that_disagrees_with_the_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """research-cstar-1: the table's own ``c_star_A`` column is checked against the flag.

    Three tables with the flag 4.5: column 6.0 on every row (k_label and y were computed
    at another cutoff) and column alternating 4.5 / 6.0 are refused; column 4.5 on every
    row is accepted and recorded as checked.
    """
    script = _load_script()
    split, _ = _script_inputs(tmp_path, with_test_row=False)
    frames = [_pairs(case) for case in CASES]
    out = tmp_path / "out"

    wrong = _write_pairs(tmp_path / "wrong.csv", [f.assign(c_star_A=6.0) for f in frames])
    assert "computed at c_star_A = 6" in _refused(script, _script_args(split, wrong, out), capsys)
    mixed_frames = [f.assign(c_star_A=[4.5, 6.0] * 15 + [4.5]) for f in frames]
    mixed = _write_pairs(tmp_path / "mixed.csv", mixed_frames)
    assert "one finite value" in _refused(script, _script_args(split, mixed, out), capsys)
    assert not out.exists()

    right = _write_pairs(tmp_path / "right.csv", [f.assign(c_star_A=4.5) for f in frames])
    assert script.main(_script_args(split, right, out)) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["c_star_A_source"] == "table column"
    bundle, _ = load_bundle(Path(report["bundle_path"]))
    assert bundle.training["c_star_A_source"] == "table column" and bundle.c_star_A == 4.5


@pytest.mark.parametrize("label", [0, 1])
def test_script_stops_on_a_single_class_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], label: int
) -> None:
    """research-degenerate-1: y = c on all 186 rows (a join that filled the label column).

    Before the fix: exit 0, calibrator knots y = [c, c], and a stored out-of-fold Brier of
    exactly 0 with the interval [0, 0], because p = y = c on every row.
    """
    script = _load_script()
    split, _ = _script_inputs(tmp_path, with_test_row=False)
    pairs = _write_pairs(tmp_path / "one.csv", [_pairs(case).assign(y=label) for case in CASES])
    out = tmp_path / "out"
    err = _refused(script, _script_args(split, pairs, out), capsys)
    assert f"one class only (y = {label} on all 186 rows)" in err
    assert not out.exists()


def test_script_stops_when_a_fold_trains_on_one_class(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """research-degenerate-1: positives in one group only, so one fold trains on zeros.

    Case 1E10_NA keeps its labels (13 positives); the other five cases have y = 0 on every
    row. The table has both classes, so the first check passes. Whatever the fold
    assignment, the fold that holds 1E10_NA is fitted on rows of the other groups only,
    all of them y = 0: its calibrator is the constant 0 and its 13 positive rows are each
    predicted 0 (squared error 1) by label alone. Before the fix the script exited 0 and
    stored a Brier score that included this fold, with the flag on stdout only.
    """
    script = _load_script()
    split, _ = _script_inputs(tmp_path, with_test_row=False)
    frames = [_pairs(CASES[0]), *[_pairs(case).assign(y=0) for case in CASES[1:]]]
    pairs = _write_pairs(tmp_path / "lopsided.csv", frames)
    out = tmp_path / "out"
    err = _refused(script, _script_args(split, pairs, out), capsys)
    assert "all carry one label" in err and "undetermined" in err
    assert not out.exists()


@pytest.mark.parametrize("folds", ["gate-groupkfold", "seeded"])
def test_script_stores_oof_flags_in_training(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], folds: str
) -> None:
    """research-degenerate-1: the out-of-fold flags are stored in the bundle, not only printed.

    Only case 1E10_NA has k_label = 0 rows (10 of them, all y = 0); the other five cases
    hold levels 1..5 only (21 rows each). Out-of-range count: when the fold of 1E10_NA is
    held out, the training scores span [0.2, 1.0], so its ten rows with score 0 lie below
    the range and are predicted the clipped end value; in every other fold 1E10_NA is in
    the training rows and the range is [0, 1]. A case that shares the fold of 1E10_NA has
    no score-0 row. Hence exactly 10 rows are out of range, whatever the fold assignment.

    Out-of-fold Brier, by hand. All cases have the same rates at levels 1..5, so every
    training set gives 0.25, 0.5, 0.5, 0.75, 1 there (squared error 3.5 per case, see
    CASE_SQUARED_ERROR). The ten score-0 rows of 1E10_NA are clipped to the value at 0.2,
    which is 0.25, with y = 0: 10 * 0.0625 = 0.625. Case means: 1E10_NA (0.625 + 3.5) / 31,
    the others 3.5 / 21. Six groups of one case: B = ((4.125 / 31) + 5 * (3.5 / 21)) / 6.

    The stored calibrator is refitted on all rows and maps score 0 to 0, not to 0.25: the
    out-of-fold number describes the procedure on held-out groups, not that calibrator.
    Both fold methods give these values, because none of them depends on the assignment;
    only the seeded method uses the seed for its folds.
    """
    script = _load_script()
    split, _ = _script_inputs(tmp_path, with_test_row=False)
    upper = (1, 2, 3, 4, 5)
    frames = [_pairs(CASES[0]), *[_pairs(case, levels=upper) for case in CASES[1:]]]
    pairs = _write_pairs(tmp_path / "pairs_levels.csv", frames)
    out = tmp_path / "out"
    assert script.main(_script_args(split, pairs, out, "--folds", folds)) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["n_pairs"] == 31 + 5 * 21
    assert report["oof"] == {
        "method": folds,
        "n_splits": 5,
        "seed": 20261205 if folds == "seeded" else None,
        "single_class_folds": [],
        "rows_out_of_range": 10,
    }
    expected = ((0.625 + CASE_SQUARED_ERROR) / 31 + 5 * (CASE_SQUARED_ERROR / 21)) / 6
    assert report["b2_oof_hierarchical_brier"] == pytest.approx(expected, abs=1e-12)

    training = load_bundle(Path(report["bundle_path"]))[0].training
    assert training["dev_oof_single_class_folds"] == []
    assert training["dev_oof_rows_out_of_range"] == 10
    assert training["dev_oof_hierarchical_brier"] == pytest.approx(expected, abs=1e-12)
    assert report["p_contact_by_k_label"]["0"] == pytest.approx(0.0, abs=1e-12)


def test_script_reports_cases_and_groups_lost_to_undetermined_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """research-report-1: units that vanish through ``--drop-undetermined`` are counted.

    Split file: nine DEV cases. 1E10_NA and 9AAB_B share group 1; 9AAC_C .. 9AAH_H are
    groups 2..7 (one case each); 9AAI_I (group 8) is DEV but has no row in the table; one
    TEST case. Table: the eight cases, 31 rows each = 248 rows. y is empty on all rows of
    9AAB_B (group 1 keeps 1E10_NA, so m_1 goes from 2 to 1) and of 9AAH_H (group 7
    disappears, so S goes from 7 to 6).

    Expected: 62 rows dropped, 186 pairs left; 9 DEV cases in the split, 8 in the table,
    1 absent; 8 cases in 7 groups before the drop; 2 cases and 1 group without a
    determinable pair; 6 cases in 6 groups scored. The six remaining cases are identical
    one-case groups, so the Brier score is 3.5 / 31 as in the plain run.

    With ``--exclude-case 9AAC_C`` in addition: 31 rows excluded, 7 cases in 6 groups
    before the drop, 5 cases in 5 groups after it, and the accounting identity
    cases in table = excluded + before drop holds (8 = 1 + 7).
    """
    script = _load_script()
    cases = [*CASES, ("9AAG", "G"), ("9AAH", "H")]
    groups = ["1", "1", "2", "3", "4", "5", "6", "7"]
    rows = [(pdb, chain, group, "DEV") for (pdb, chain), group in zip(cases, groups, strict=True)]
    split = _write_split(
        tmp_path / "split.csv", [*rows, ("9AAI", "I", "8", "DEV"), ("9TTT", "T", "99", "TEST")]
    )
    frames = [_pairs(case).astype({"y": "float64"}) for case in cases]
    frames[1]["y"] = np.nan
    frames[7]["y"] = np.nan
    pairs = _write_pairs(tmp_path / "pairs.csv", frames)
    out = tmp_path / "out"

    assert "62 row(s) have no label" in _refused(script, _script_args(split, pairs, out), capsys)
    assert not out.exists()

    assert script.main(_script_args(split, pairs, out, "--drop-undetermined")) == 0
    report = json.loads(capsys.readouterr().out)
    expected = {
        "rows_read": 248,
        "rows_excluded_by_case": 0,
        "rows_dropped_undetermined": 62,
        "n_pairs": 186,
        "dev_cases_in_split": 9,
        "dev_cases_in_table": 8,
        "dev_cases_absent_from_table": 1,
        "cases_absent_from_table": ["9AAI_I"],
        "excluded_cases": [],
        "n_cases_before_drop": 8,
        "n_groups_before_drop": 7,
        "n_cases_without_determinable_pairs": 2,
        "cases_without_determinable_pairs": ["9AAB_B", "9AAH_H"],
        "n_groups_without_determinable_pairs": 1,
        "groups_without_determinable_pairs": ["7"],
        "n_cases": 6,
        "n_groups": 6,
    }
    assert {key: report[key] for key in expected} == expected
    assert report["b2_oof_hierarchical_brier"] == pytest.approx(3.5 / 31, abs=1e-12)
    training = load_bundle(Path(report["bundle_path"]))[0].training
    stored = {key: value for key, value in expected.items() if not key.startswith("rows_")}
    stored["rows_dropped_undetermined"] = 62
    del stored["n_pairs"]
    assert {key: training[key] for key in stored} == stored

    arguments = _script_args(
        split, pairs, tmp_path / "out2", "--drop-undetermined", "--exclude-case", "9AAC_C"
    )
    assert script.main(arguments) == 0
    second = json.loads(capsys.readouterr().out)
    assert (second["rows_excluded_by_case"], second["excluded_cases"]) == (31, ["9AAC_C"])
    assert (second["n_cases_before_drop"], second["n_groups_before_drop"]) == (7, 6)
    assert (second["n_cases"], second["n_groups"]) == (5, 5)
    assert second["dev_cases_in_table"] == len(second["excluded_cases"]) + 7
    assert second["groups_without_determinable_pairs"] == ["7"]


def test_script_refuses_a_repeated_pair_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """research-input-1: a table with a row present twice is not "one row per pair".

    The standard table (186 rows) with the first row of 1E10_NA appended once more: the
    two rows share (case, peptide residue, receptor residue). Before the fix the script
    exited 0 with n_pairs = 187; the mechanism by which such a row moves the fit is worked
    out in ``test_repeated_pair_row_moves_weights_and_fit_hand_value``. The same pair ids
    in different cases (every case of the standard table uses the same ids) are accepted,
    as the plain run shows.
    """
    script = _load_script()
    split, _ = _script_inputs(tmp_path, with_test_row=False)
    frames = [_pairs(case) for case in CASES]
    pairs = _write_pairs(tmp_path / "repeated.csv", [*frames, frames[0].iloc[[0]]])
    out = tmp_path / "out"
    err = _refused(script, _script_args(split, pairs, out), capsys)
    assert "2 row(s) repeat" in err and "1E10_NA" in err
    assert not out.exists()

    no_ids = _write_pairs(
        tmp_path / "no_ids.csv", [f.drop(columns="receptor_residue_id") for f in frames]
    )
    assert "receptor_residue_id" in _refused(script, _script_args(split, no_ids, out), capsys)
    assert not out.exists()
