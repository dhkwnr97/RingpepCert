"""DEV guard: development code stops on any case that is not in the DEV split."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ringpepcert.research import splits
from ringpepcert.research.splits import (
    SplitViolation,
    check_split_file,
    dev_cases,
    filter_dev,
    frozen_split_digest,
    group_key,
    load_split,
    prediction_dir,
    read_dev_table,
    require_dev,
)

pytestmark = pytest.mark.research

SPLIT_TEXT = (
    "pdb,chain,group_id,split,paper\n"
    "1E10,A,1,DEV,doi:10.1000/a\n"
    '9AAA,NA,1,DEV,"title: one, two"\n'
    "9BBB,C,2,TEST,doi:10.1000/b\n"
)


def _split_file(tmp_path: Path, text: str = SPLIT_TEXT) -> Path:
    path = tmp_path / "split.csv"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_load_split_keys_groups_and_quoted_paper(tmp_path: Path) -> None:
    table = load_split(_split_file(tmp_path))
    assert set(table) == {("1E10", "A"), ("9AAA", "NA"), ("9BBB", "C")}
    assert table[("9AAA", "NA")].group_id == "1"
    assert table[("9AAA", "NA")].paper == "title: one, two"
    assert dev_cases(table) == [("1E10", "A"), ("9AAA", "NA")]


def test_regression_dev_guard_blocks_test_split(tmp_path: Path) -> None:
    table = load_split(_split_file(tmp_path))

    assert require_dev(("1E10", "A"), table).split == "DEV"
    assert require_dev(("1e10", "A"), table).pdb == "1E10"  # PDB id is case-insensitive
    with pytest.raises(SplitViolation, match="TEST"):
        require_dev(("9BBB", "C"), table)
    with pytest.raises(SplitViolation, match="not in the split file"):
        require_dev(("9ZZZ", "A"), table)
    with pytest.raises(SplitViolation):
        require_dev(("1E10", "a"), table)  # chain ids are case-sensitive: unknown case

    root = tmp_path / "PRETZEL"
    expected = root / "cofold_outputs" / "protenix" / "1E10_A_seq_Protenix" / "seed_101"
    assert prediction_dir(root, ("1E10", "A"), table) == expected / "predictions"
    with pytest.raises(SplitViolation):
        prediction_dir(root, ("9BBB", "C"), table)


def test_filter_dev_raises_instead_of_dropping(tmp_path: Path) -> None:
    table = load_split(_split_file(tmp_path))
    dev_only = pd.DataFrame({"case_pdb": ["1e10", "9AAA"], "case_chain": ["A", "NA"], "y": [1, 0]})
    out = filter_dev(dev_only, table)
    assert out["case_pdb"].tolist() == ["1E10", "9AAA"]
    assert out["group_id"].tolist() == ["1", "1"]
    assert len(out) == len(dev_only)

    mixed = pd.concat(
        [dev_only, pd.DataFrame({"case_pdb": ["9BBB"], "case_chain": ["C"], "y": [1]})]
    )
    with pytest.raises(SplitViolation, match="9BBB_C"):
        filter_dev(mixed, table)
    unknown = pd.DataFrame({"case_pdb": ["9ZZZ"], "case_chain": ["A"], "y": [1]})
    with pytest.raises(SplitViolation, match="not in the split file"):
        filter_dev(unknown, table)
    wrong_group = dev_only.assign(group_id=[7, 7])
    with pytest.raises(ValueError, match="disagrees with the split file"):
        filter_dev(wrong_group, table)


def test_regression_group_in_two_splits_is_rejected(tmp_path: Path) -> None:
    text = SPLIT_TEXT + "9CCC,D,1,TEST,doi:10.1000/c\n"
    with pytest.raises(ValueError, match="both DEV and TEST"):
        load_split(_split_file(tmp_path, text))


def test_regression_csv_ids_stay_text(tmp_path: Path) -> None:
    """ "1E10" must not become 1e10 and chain "NA" must not become a missing value."""
    table = load_split(_split_file(tmp_path))
    pairs = tmp_path / "pairs.csv"
    pairs.write_text(
        "case_pdb,case_chain,pair,k_label,y\n1E10,A,A:1:GLY|B:2:ALA,5,1\n9AAA,NA,A:2:GLY|B:3:ALA,0,\n",
        encoding="utf-8",
        newline="\n",
    )
    frame = read_dev_table(pairs, table)
    assert frame["case_pdb"].tolist() == ["1E10", "9AAA"]
    assert frame["case_chain"].tolist() == ["A", "NA"]
    assert frame["k_label"].tolist() == [5, 0]
    assert frame["y"].iloc[0] == 1.0 and np.isnan(frame["y"].iloc[1])
    assert frame["pair"].iloc[0] == "A:1:GLY|B:2:ALA"


def test_regression_labels_not_loaded_when_a_test_case_is_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = load_split(_split_file(tmp_path))
    pairs = tmp_path / "pairs.csv"
    pairs.write_text(
        "case_pdb,case_chain,k_label,y\n1E10,A,5,1\n9BBB,C,5,1\n", encoding="utf-8", newline="\n"
    )
    requested: list[list[str] | None] = []
    original = splits._read_table

    def spy(path: Path, columns: list[str] | None, text_columns: list[str]) -> pd.DataFrame:
        requested.append(columns)
        return original(path, columns, text_columns)

    monkeypatch.setattr(splits, "_read_table", spy)
    with pytest.raises(SplitViolation):
        read_dev_table(pairs, table)
    assert requested == [["case_pdb", "case_chain"]]  # the label columns were never read


def _freeze(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path


def test_frozen_split_digest_needs_one_agreed_entry(tmp_path: Path) -> None:
    """rules-7: "the" registered digest exists only if every freeze file states the same one.

    The two layouts of the real freeze files are covered: a ``#`` header line, other
    entries around the split entry, and the path written as ``config/split_v1.csv``.
    """
    a, b = "a" * 64, "b" * 64
    one = _freeze(
        tmp_path / "v1.sha256",
        ["# FREEZE v1  2026-12-05", f"{b}  config/gonogo.yaml", f"{a}  config/split_v1.csv"],
    )
    two = _freeze(tmp_path / "v2.sha256", [f"{a.upper()} *configs\\split_v1.csv", "", f"{b}  x.py"])
    assert frozen_split_digest([one]) == a
    assert frozen_split_digest([two, one]) == a

    other = _freeze(tmp_path / "v3.sha256", [f"{b}  config/split_v1.csv"])
    with pytest.raises(ValueError, match="disagree on split_v1.csv"):
        frozen_split_digest([one, other])
    none = _freeze(tmp_path / "v4.sha256", [f"{b}  config/gonogo.yaml", f"{a}  old_split_v1.csv"])
    with pytest.raises(ValueError, match="expected one SHA-256 entry for split_v1.csv, found 0"):
        frozen_split_digest([none])
    twice = _freeze(tmp_path / "v5.sha256", [f"{a}  config/split_v1.csv", f"{b}  b/split_v1.csv"])
    with pytest.raises(ValueError, match="found 2"):
        frozen_split_digest([twice])
    with pytest.raises(ValueError, match="cannot read the freeze file"):
        frozen_split_digest([one, tmp_path / "absent.sha256"])
    with pytest.raises(ValueError, match="no freeze file"):
        frozen_split_digest([])


def test_check_split_file_states_what_was_found(tmp_path: Path) -> None:
    """rules-7: a relabelled copy of the split file passes the case guard but not the digest.

    The copy differs from the registered file in one word (TEST -> DEV for 9BBB_C), so
    ``require_dev`` accepts 9BBB_C under the copy. Only the SHA-256 of the file tells the
    two apart.
    """
    split = _split_file(tmp_path)
    digest = hashlib.sha256(split.read_bytes()).hexdigest()
    freeze = _freeze(tmp_path / "freeze.sha256", [f"{digest}  config/split_v1.csv"])

    check = check_split_file(split, [freeze])
    assert check.frozen and check.sha256 == digest == check.frozen_sha256
    assert check.file_name == "split.csv" and check.problem is None

    edited = tmp_path / "edited.csv"
    edited.write_text(SPLIT_TEXT.replace("2,TEST", "2,DEV"), encoding="utf-8", newline="\n")
    assert require_dev(("9BBB", "C"), load_split(edited)).split == "DEV"  # the guard is fooled
    check = check_split_file(edited, [freeze])
    assert not check.frozen and check.frozen_sha256 == digest and check.sha256 != digest

    check = check_split_file(split, [tmp_path / "absent.sha256"])
    assert not check.frozen and check.frozen_sha256 is None
    assert check.problem is not None and "cannot read" in check.problem
    with pytest.raises(FileNotFoundError):
        check_split_file(tmp_path / "no_such_split.csv", [freeze])


def test_repository_freeze_files_agree_on_the_split_file() -> None:
    """The two freeze files of the repository register one digest, that of configs/split_v1.csv.

    Read-only: the three files are opened for reading and nothing else. If this fails,
    either the split file or a freeze file was changed, and no bundle can be built with a
    split that counts as frozen until that is resolved.
    """
    configs = Path(__file__).resolve().parents[2] / "configs"
    freeze_files = [configs / "FREEZE_v2.sha256", configs / "FREEZE_v1.sha256"]
    split = configs / "split_v1.csv"
    if not all(path.is_file() for path in (*freeze_files, split)):
        pytest.skip("configs/ is not part of this checkout")
    assert frozen_split_digest(freeze_files[:1]) == frozen_split_digest(freeze_files[1:])
    assert check_split_file(split, freeze_files).frozen


def test_group_key_text_form() -> None:
    assert [group_key(v) for v in (1, 1.0, "1", " 1 ", np.int64(1), np.float64(1.0))] == ["1"] * 6
    assert group_key(1.5) == "1.5" and group_key("1.0") == "1.0"  # text is not parsed
