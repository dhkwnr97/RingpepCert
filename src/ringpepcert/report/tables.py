"""Write the machine-readable files of one run folder.

Files and their content::

    result.json            the whole CaseResult
    summary.json           the ResultHeader only
    contacts_scored.csv    one row per scored pair (has p_contact)
    contacts_withheld.csv  one row per withheld pair (no p_contact column, by design)
    pair_features.csv      one row per candidate pair: per-pose distances and all features

CSV format: UTF-8 without BOM, ``\\n`` line ends, missing value (None or NaN) = empty
cell, list values joined with ``;``. Fixed-point text: distances 3 decimals, probabilities
6 decimals, other non-integer values 4 decimals. Rounding is for the file only; counts
such as ``k_label`` were taken by the core on unrounded distances, so a distance shown as
equal to the cutoff does not by itself tell on which side of it the pose was counted.

``status`` in ``pair_features.csv`` is the outcome of the run for that pair: ``scored``,
or the withheld status (``unmapped``, ``unscorable``, ``withheld_by_policy``) with its
reason codes. It joins the three CSV files on the two residue id columns.
"""

from __future__ import annotations

import csv
import math
from collections.abc import Iterable, Sequence
from pathlib import Path

from ..contracts import CaseResult
from ..errors import RingpepCertError
from ..runs import write_json_atomic
from ..types import FEATURE_COLUMNS, PairTable

# Files written by ``write_tables``.
TABLE_FILES: tuple[str, ...] = (
    "result.json",
    "summary.json",
    "contacts_scored.csv",
    "contacts_withheld.csv",
    "pair_features.csv",
)
# Every file name a run folder can hold. ``report.html`` and ``run.json`` are written by the core.
RESULT_FILES: tuple[str, ...] = (*TABLE_FILES, "report.html", "run.json")

SCORED_COLUMNS: tuple[str, ...] = (
    "case_id",
    "peptide_residue_id",
    "receptor_residue_id",
    "c_star_A",
    "n_poses",
    "k_label",
    "k8",
    "min_distance_A",
    "median_distance_A",
    "rank1_distance_A",
    "p_contact",
    "flags",
    "bundle_id",
    "bundle_kind",
)

# No p_contact here: a withheld pair must not be readable as a probability of any value.
WITHHELD_COLUMNS: tuple[str, ...] = (
    "case_id",
    "peptide_residue_id",
    "receptor_residue_id",
    "c_star_A",
    "n_poses",
    "status",
    "reason_codes",
    "k_label",
    "k8",
    "median_distance_A",
)

STATUS_SCORED = "scored"
LIST_SEPARATOR = ";"

_DISTANCE_DECIMALS = 3
_PROBABILITY_DECIMALS = 6
_OTHER_DECIMALS = 4


def _fixed(value: float | int | None, decimals: int) -> str:
    """Fixed-point text; None and NaN give an empty cell."""
    if value is None:
        return ""
    number = float(value)
    if math.isnan(number):
        return ""
    return f"{number:.{decimals}f}"


def _count(value: int | None) -> str:
    return "" if value is None else str(int(value))


def _text(value: str | None) -> str:
    return "" if value is None else value


def _feature_decimals(name: str) -> int:
    """Feature columns whose name ends in ``_A`` are distances in angstrom."""
    return _DISTANCE_DECIMALS if name.endswith("_A") else _OTHER_DECIMALS


def pair_feature_columns(n_poses: int) -> list[str]:
    """Header of ``pair_features.csv`` for ``n_poses`` poses."""
    return [
        "peptide_residue_id",
        "receptor_residue_id",
        *[f"d_pose_{k}" for k in range(n_poses)],
        "k_label",
        "k8",
        "status",
        "reason_codes",
        *FEATURE_COLUMNS,
    ]


def _scored_rows(result: CaseResult) -> Iterable[list[str]]:
    h = result.header
    fixed = [h.case_id]
    shared = [_fixed(h.c_star_A, _DISTANCE_DECIMALS), _count(h.n_poses)]
    for row in result.scored:
        yield [
            *fixed,
            row.peptide_residue_id,
            row.receptor_residue_id,
            *shared,
            _count(row.k_label),
            _count(row.k8),
            _fixed(row.min_distance_A, _DISTANCE_DECIMALS),
            _fixed(row.median_distance_A, _DISTANCE_DECIMALS),
            _fixed(row.rank1_distance_A, _DISTANCE_DECIMALS),
            _fixed(row.p_contact, _PROBABILITY_DECIMALS),
            LIST_SEPARATOR.join(row.flags),
            _text(h.bundle_id),
            _text(h.bundle_kind),
        ]


def _withheld_rows(result: CaseResult) -> Iterable[list[str]]:
    h = result.header
    shared = [_fixed(h.c_star_A, _DISTANCE_DECIMALS), _count(h.n_poses)]
    for row in result.withheld:
        yield [
            h.case_id,
            row.peptide_residue_id,
            row.receptor_residue_id,
            *shared,
            row.status,
            LIST_SEPARATOR.join(row.reason_codes),
            _count(row.k_label),
            _count(row.k8),
            _fixed(row.median_distance_A, _DISTANCE_DECIMALS),
        ]


def _feature_rows(result: CaseResult, table: PairTable) -> Iterable[list[str]]:
    outcome: dict[tuple[str, str], tuple[str, list[str]]] = {}
    for scored in result.scored:
        outcome[(scored.peptide_residue_id, scored.receptor_residue_id)] = (STATUS_SCORED, [])
    for withheld in result.withheld:
        key = (withheld.peptide_residue_id, withheld.receptor_residue_id)
        outcome[key] = (withheld.status, list(withheld.reason_codes))

    n_poses = int(table.n_poses)
    for i in range(len(table)):
        pair = (table.peptide_ids[i], table.receptor_ids[i])
        # A pair missing from both lists would be a core defect; show the mapping status then.
        status, reasons = outcome.get(pair, (table.status[i], list(table.reason_codes[i])))
        distances = table.distances[i]
        cells = [
            pair[0],
            pair[1],
            *[
                _fixed(distances[k] if k < len(distances) else None, _DISTANCE_DECIMALS)
                for k in range(n_poses)
            ],
            _count(table.k_label[i]),
            _count(table.k8[i]),
            status,
            LIST_SEPARATOR.join(reasons),
        ]
        for name in FEATURE_COLUMNS:
            column = table.features.get(name)
            value = None if column is None else column[i]
            cells.append(_fixed(value, _feature_decimals(name)))
        yield cells


def _safe_cell(value: str) -> str:
    """Keep CR inside a quoted multiline cell and neutralize formula prefixes."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    trimmed = value.lstrip()
    if value.startswith(("\t", "\n")) or trimmed.startswith(
        ("=", "+", "-", "@", "＝", "＋", "－", "＠")
    ):
        return "'" + value
    return value


def _write_csv(path: Path, header: Sequence[str], rows: Iterable[Sequence[str]]) -> None:
    # newline="\n" switches off newline translation, so the csv line terminator is written as is.
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows([_safe_cell(value) for value in row] for row in rows)


def write_tables(result: CaseResult, table: PairTable, run_dir: Path) -> dict[str, str]:
    """Write the JSON and CSV files of a run and return ``{file name: absolute path}``.

    ``table`` must be the pair table the result was computed from. Raises
    ``RingpepCertError("output_not_writable")`` when a file cannot be written.
    """
    folder = Path(run_dir).absolute()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        write_json_atomic(folder / "result.json", result.model_dump(mode="json"))
        write_json_atomic(folder / "summary.json", result.header.model_dump(mode="json"))
        _write_csv(folder / "contacts_scored.csv", SCORED_COLUMNS, _scored_rows(result))
        _write_csv(folder / "contacts_withheld.csv", WITHHELD_COLUMNS, _withheld_rows(result))
        _write_csv(
            folder / "pair_features.csv",
            pair_feature_columns(int(table.n_poses)),
            _feature_rows(result, table),
        )
    except OSError as exc:
        raise RingpepCertError(
            "output_not_writable",
            f"cannot write the result files: {exc}",
            hint="Pass output_dir pointing to a writable folder with free space.",
            path=str(folder),
        ) from exc
    return {name: str(folder / name) for name in TABLE_FILES}
