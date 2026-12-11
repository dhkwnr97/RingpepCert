"""The frozen DEV/TEST split and the guard that keeps development code on DEV.

Hard constraint of the project (docs/03_model_v3.md section 9, docs/04_delivery_v3.md
section 5): every loading function of the development path stops when it meets a case
whose split is not ``"DEV"``. The functions here therefore *raise* on a TEST or unknown
case; they never drop it. Dropping would let a table that mixes DEV and TEST rows pass
unnoticed, which is how TEST cases entered the G2/G3 computation on 2026-12-06.

The split file (``configs/split_v1.csv``, columns ``pdb,chain,group_id,split,paper``) may
be read in full: it holds identifiers only. What must not be opened are the predictions,
labels and scores of TEST cases. ``read_dev_table`` reads the two key columns of a table
first and loads the remaining columns only after every case has been confirmed as DEV.

The guard is only as good as the split file it is given: a copy in which a TEST case is
relabelled DEV passes every check above. ``frozen_split_digest`` therefore reads the
SHA-256 that the freeze files (``configs/FREEZE_v*.sha256``) register for the split file,
so that a caller can compare the file it was handed with the registered one.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ..io.hashing import sha256_file

CaseKey = tuple[str, str]  # (pdb, chain) with chain = label_asym_id of the peptide

DEV = "DEV"
SPLIT_COLUMNS: tuple[str, ...] = ("pdb", "chain", "group_id", "split", "paper")

# Layout of the PRETZEL Protenix-v2 outputs (docs/01_data_v3.md, table row 1).
_PROTENIX_SUBDIR = ("cofold_outputs", "protenix")
_PROTENIX_VARIANT = "seq_Protenix"
_PROTENIX_SEED_DIR = "seed_101"

_MAX_LISTED = 10

# Name under which the freeze files register the split file. They write the path as
# ``config/split_v1.csv`` while the folder in the repository is ``configs/``, so an entry
# is matched by its last path component and not by the full path.
FROZEN_SPLIT_NAME = "split_v1.csv"
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


class SplitViolation(RuntimeError):
    """A development-path function met a case that is not in the DEV split."""


@dataclass(frozen=True)
class SplitRow:
    pdb: str
    chain: str
    group_id: str  # kept as text exactly as written in the split file
    split: str
    paper: str

    @property
    def key(self) -> CaseKey:
        return (self.pdb, self.chain)


SplitTable = dict[CaseKey, SplitRow]


def case_key(pdb: object, chain: object) -> CaseKey:
    """Normalise a case address: PDB id upper-cased, chain id kept case-sensitive."""
    return (str(pdb).strip().upper(), str(chain).strip())


def case_id(key: CaseKey) -> str:
    """``("9CDZ", "B") -> "9CDZ_B"``, the case name used in folder and file names."""
    pdb, chain = case_key(*key)
    return f"{pdb}_{chain}"


def load_split(path: Path | str) -> SplitTable:
    """Read the split file into ``{(pdb, chain): SplitRow}``.

    Raises ``ValueError`` when a column is missing, a field is empty, a case is listed
    twice, or one ``group_id`` appears under two different splits (that would be a leak
    in the split itself, because the group is the unit of independence).
    """
    path = Path(path)
    table: SplitTable = {}
    split_of_group: dict[str, str] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in SPLIT_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path}: split file lacks column(s) {missing}")
        for line_no, raw in enumerate(reader, start=2):
            values = {c: (raw.get(c) or "").strip() for c in SPLIT_COLUMNS}
            if not any(values.values()):
                continue  # blank line
            for column in ("pdb", "chain", "group_id", "split"):
                if not values[column]:
                    raise ValueError(f"{path}: empty {column!r} in data row at line {line_no}")
            key = case_key(values["pdb"], values["chain"])
            if key in table:
                raise ValueError(f"{path}: case {case_id(key)} is listed twice")
            row = SplitRow(key[0], key[1], values["group_id"], values["split"], values["paper"])
            seen = split_of_group.setdefault(row.group_id, row.split)
            if seen != row.split:
                raise ValueError(
                    f"{path}: group {row.group_id!r} appears in both {seen} and {row.split}"
                )
            table[key] = row
    if not table:
        raise ValueError(f"{path}: split file has no data rows")
    return table


def frozen_split_digest(
    freeze_files: Iterable[Path | str], *, file_name: str = FROZEN_SPLIT_NAME
) -> str:
    """The SHA-256 that the freeze files register for the split file.

    A freeze file is a ``sha256sum`` listing: one ``<64 hex digits>  <path>`` entry per
    line; blank lines and lines starting with ``#`` are skipped. The entry of the split
    file is the one whose path ends in ``file_name``.

    The answer is returned only when it is unambiguous: every file given must be readable
    and hold exactly one such entry, and all files must state the same digest. Anything
    else raises ``ValueError``, because a caller that compares a split file with "the"
    frozen digest must not be handed one of two candidates.
    """
    files = [Path(f) for f in freeze_files]
    if not files:
        raise ValueError("no freeze file was given")
    found: dict[str, str] = {}
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"{path}: cannot read the freeze file: {exc}") from exc
        digests = []
        for line in lines:
            fields = line.split()
            if not fields or fields[0].startswith("#") or len(fields) != 2:
                continue
            digest, name = fields[0].lower(), fields[1].lstrip("*").replace("\\", "/")
            if name.rsplit("/", 1)[-1] == file_name and _SHA256_HEX.fullmatch(digest):
                digests.append(digest)
        if len(digests) != 1:
            raise ValueError(
                f"{path}: expected one SHA-256 entry for {file_name}, found {len(digests)}"
            )
        found[str(path)] = digests[0]
    if len(set(found.values())) != 1:
        listed = "; ".join(f"{name}: {digest}" for name, digest in found.items())
        raise ValueError(f"the freeze files disagree on {file_name}: {listed}")
    return next(iter(found.values()))


@dataclass(frozen=True)
class SplitFileCheck:
    """What was established about the file a split table was read from.

    ``frozen`` is true only when a registered digest could be read and the file has it.
    The object records a comparison; it does not make a table trustworthy by itself, and
    whoever builds one by hand takes over the responsibility that ``check_split_file``
    otherwise carries.
    """

    file_name: str
    sha256: str
    frozen_sha256: str | None  # digest registered in the freeze files; None if unavailable
    problem: str | None = None  # why no registered digest is available

    @property
    def frozen(self) -> bool:
        return self.frozen_sha256 is not None and self.sha256 == self.frozen_sha256


def check_split_file(path: Path | str, freeze_files: Iterable[Path | str]) -> SplitFileCheck:
    """Compare the bytes of a split file with the digest registered in the freeze files.

    Nothing is raised for a mismatch or for freeze files that cannot be used: the result
    states what was found, and the caller decides whether to go on (the bundle script stops
    unless ``--allow-unfrozen-split`` is given, and records the outcome either way).
    ``FileNotFoundError`` for a missing split file is not caught.
    """
    path = Path(path)
    digest = sha256_file(path)  # the one hashing routine of the tool (io/hashing.py)
    try:
        registered = frozen_split_digest(freeze_files)
    except ValueError as exc:
        return SplitFileCheck(path.name, digest, None, str(exc))
    return SplitFileCheck(path.name, digest, registered, None)


def require_dev(key: CaseKey, table: SplitTable) -> SplitRow:
    """Return the split row of ``key``; raise ``SplitViolation`` unless it is a DEV case."""
    norm = case_key(*key)
    row = table.get(norm)
    if row is None:
        raise SplitViolation(
            f"case {case_id(norm)} is not in the split file; development code stops here"
        )
    if row.split != DEV:
        raise SplitViolation(
            f"case {case_id(norm)} belongs to split {row.split!r}, not {DEV!r}; "
            "development code must not read its predictions, labels or scores"
        )
    return row


def dev_cases(table: SplitTable) -> list[CaseKey]:
    """All DEV cases, sorted."""
    return sorted(key for key, row in table.items() if row.split == DEV)


def prediction_dir(root: Path | str, key: CaseKey, table: SplitTable) -> Path:
    """Folder that holds the five Protenix poses of a DEV case.

    ``root`` is the PRETZEL root (``data/raw/PRETZEL``). The path is built only after
    ``require_dev`` has passed, so a TEST folder name is never handed to a reader. The
    function does not touch the file system.
    """
    row = require_dev(key, table)
    name = f"{row.pdb}_{row.chain}_{_PROTENIX_VARIANT}"
    return Path(root).joinpath(*_PROTENIX_SUBDIR, name, _PROTENIX_SEED_DIR, "predictions")


def group_key(value: object) -> str:
    """Normalise a group id to the text form of the split file.

    The split file keeps ``group_id`` as text. A table read elsewhere may hold the same id
    as the integer ``1``, the float ``1.0`` or the text ``" 1"``; all of them name group
    ``"1"``. An integral float loses its ``.0``; every other value is ``str(value)``
    without surrounding white space. Text is not parsed, so ``"1.0"`` stays ``"1.0"``.
    """
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


_norm_group = group_key


def _listed(items: Iterable[str]) -> str:
    items = sorted(items)
    shown = ", ".join(items[:_MAX_LISTED])
    return shown + (f", ... ({len(items)} in total)" if len(items) > _MAX_LISTED else "")


def _check_keys(keys: Iterable[tuple[Hashable, Hashable]], table: SplitTable) -> None:
    unknown: set[str] = set()
    not_dev: set[str] = set()
    for pdb, chain in keys:
        if pd.isna(pdb) or pd.isna(chain):
            unknown.add("<missing case id>")
            continue
        key = case_key(pdb, chain)
        row = table.get(key)
        if row is None:
            unknown.add(case_id(key))
        elif row.split != DEV:
            not_dev.add(f"{case_id(key)} ({row.split})")
    if unknown or not_dev:
        parts = []
        if not_dev:
            parts.append(f"{len(not_dev)} case(s) outside DEV: {_listed(not_dev)}")
        if unknown:
            parts.append(f"{len(unknown)} case(s) not in the split file: {_listed(unknown)}")
        raise SplitViolation(
            "the table is not DEV-only; " + "; ".join(parts) + ". Nothing was dropped: remove "
            "these rows where the table is built, then run again."
        )


def filter_dev(
    df: pd.DataFrame,
    table: SplitTable,
    *,
    pdb_col: str = "case_pdb",
    chain_col: str = "case_chain",
    group_col: str = "group_id",
) -> pd.DataFrame:
    """Confirm that every row of ``df`` is a DEV case and attach the split group.

    Despite the name nothing is filtered out: a non-DEV or unknown case raises
    ``SplitViolation`` (silent dropping would hide a leak). The returned copy has the key
    columns normalised (``case_key``) and ``group_col`` filled from the split file. If
    ``df`` already carries ``group_col`` and it disagrees with the split file, that is a
    ``ValueError``: the table was built against another split.
    """
    for column in (pdb_col, chain_col):
        if column not in df.columns:
            raise ValueError(f"table lacks the case column {column!r}")
    pairs = list(zip(df[pdb_col].tolist(), df[chain_col].tolist(), strict=True))
    _check_keys(set(pairs), table)

    keys = [case_key(pdb, chain) for pdb, chain in pairs]
    groups = [table[key].group_id for key in keys]
    if group_col in df.columns:
        given = [_norm_group(v) for v in df[group_col].tolist()]
        wrong = {case_id(k) for k, g, h in zip(keys, groups, given, strict=True) if g != h}
        if wrong:
            raise ValueError(
                f"column {group_col!r} disagrees with the split file for case(s): {_listed(wrong)}"
            )
    out = df.copy()
    # Assigned by position (plain lists), so a frame with a repeated index is handled too.
    out[pdb_col] = [k[0] for k in keys]
    out[chain_col] = [k[1] for k in keys]
    out[group_col] = groups
    return out


def _numeric_or_text(values: list[object]) -> np.ndarray:
    """Convert text cells to numbers when every non-empty cell is a number.

    An empty cell becomes NaN. A column whose values are all integral (and none missing)
    is returned as int64, any other numeric column as float64. A column with at least one
    non-numeric cell is returned unchanged as text, so identifier columns survive.
    """
    try:
        numbers = np.array([np.nan if v == "" else float(str(v)) for v in values], dtype=np.float64)
    except ValueError:
        return np.array(values, dtype=object)
    integral = numbers.size > 0 and bool(np.isfinite(numbers).all())
    integral = integral and bool((numbers == np.round(numbers)).all())
    if integral and bool((np.abs(numbers) < 2**53).all()):
        return numbers.astype(np.int64)
    return numbers


def _read_table(path: Path, columns: list[str] | None, text_columns: list[str]) -> pd.DataFrame:
    if path.suffix.lower() == ".parquet":
        frame = pd.read_parquet(path, columns=columns)
    else:
        # Every CSV column is read as text first. Type inference would turn a PDB id such
        # as "1E10" into the float 1e10 and a chain named "NA" into a missing value.
        frame = pd.read_csv(
            path,
            usecols=columns,
            dtype=str,
            keep_default_na=False,
            na_filter=False,
            encoding="utf-8-sig",
        )
        for column in frame.columns:
            if column not in text_columns:
                frame[column] = _numeric_or_text(frame[column].tolist())
    return frame


def read_dev_table(
    path: Path | str,
    table: SplitTable,
    *,
    pdb_col: str = "case_pdb",
    chain_col: str = "case_chain",
    group_col: str = "group_id",
    text_columns: Iterable[str] = (),
) -> pd.DataFrame:
    """Load a pair-level table (CSV or parquet) that must hold DEV cases only.

    Two passes. The first reads only the two case columns and checks them against the
    split; on a violation the function raises before any label, score or feature column
    has been loaded. The second pass reads the full table and returns ``filter_dev`` of it.

    In a CSV, the case columns, ``group_col`` and ``text_columns`` stay text. Any other
    column becomes numeric when all its non-empty cells are numbers (an empty cell is
    NaN) and stays text otherwise.
    """
    path = Path(path)
    if path.suffix.lower() not in (".csv", ".parquet"):
        raise ValueError(f"{path}: unsupported table format (use .csv or .parquet)")
    keep_text = [pdb_col, chain_col, group_col, *text_columns]
    try:
        head = _read_table(path, [pdb_col, chain_col], keep_text)
    except (ValueError, KeyError) as exc:
        raise ValueError(
            f"{path}: cannot read the case columns {pdb_col!r} and {chain_col!r}: {exc}"
        ) from exc
    pairs = set(zip(head[pdb_col].tolist(), head[chain_col].tolist(), strict=True))
    _check_keys(pairs, table)
    full = _read_table(path, None, keep_text)
    return filter_dev(full, table, pdb_col=pdb_col, chain_col=chain_col, group_col=group_col)
