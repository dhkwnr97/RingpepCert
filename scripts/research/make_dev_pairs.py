"""Build the DEV pair table for the B2 bundle from the gate's per-case pair shards (R-04).

Example::

    uv run --no-sync python scripts/research/make_dev_pairs.py \\
        --shards results/20261206_gates/g3_pair_shards_v2 --split configs/split_v1.csv \\
        --out results/20261211_r04_dev_pairs

Input. The gate run of 2026-12-06 (``scripts/gates/g3_build_pairs.py``) wrote one shard per
case, ``<PDB>_<CHAIN>.csv``, with the header ``pdb, chain, split, group_id, i_pep, j_rec,
label, b1_score, b2_k45, b2_k80, b3_prob, rank1_pose``: one row per candidate pair (any of
the five Protenix-v2 poses within 8.0 A) whose reference label at c* = 4.5 A is
determinate. The folder holds the TEST cases as well. This script never opens them.

What is opened, in this order:

1. the split file (identifiers only), compared with the SHA-256 that the freeze files
   register for it; a different file stops the run unless ``--allow-unfrozen-split``;
2. for every DEV case of the split file, and nothing else, the file
   ``<shards>/<PDB>_<CHAIN>.csv``. The file name is built from the split file, not taken
   from a directory listing. The folder is listed only to count the files that were
   left unopened (TEST shards and any other file); their names are not used further.

The run stops with exit code 2 and writes nothing when a DEV shard is missing, when a
shard does not have the gate header, or when any row disagrees with its file name and
the split file (``pdb``, ``chain``, ``split == "DEV"``, ``group_id``). It also stops on a
value that the B2 builder could not use or that contradicts the gate's definitions:

* ``label`` must be ``0`` or ``1`` (the gate keeps determinate labels only);
* ``b2_k45`` is ``k / 5`` (not ``k``): ``5 * b2_k45`` must be an integer in ``0..5``. The
  text is read as a decimal number, so ``0.6`` gives exactly ``k = 3``;
* ``b2_k80`` likewise, with ``k80 >= 1`` (a candidate has some pose within 8.0 A) and
  ``k80 >= k45`` (a pose within 4.5 A is also within 8.0 A);
* ``i_pep`` and ``j_rec`` are non-negative integers and no ``(i_pep, j_rec)`` repeats
  inside a case; ``rank1_pose`` is one integer in ``0..4`` per case; ``b1_score`` is a
  finite number in ``[-20, 0]`` (the negated rank-1 distance, censored at 20 A);
  ``b3_prob`` is empty or a number in ``[0, 1]``.

Output ``pairs_DEV.csv`` (UTF-8, ``\\n``), one row per shard row, cases in sorted order and
rows in shard order. Columns:

    case_pdb, case_chain   the case (from the file name, checked against every row)
    peptide_residue_id     str(i_pep)  - the GATE's positional index, not a tool residue id
    receptor_residue_id    str(j_rec)  - likewise
    k_label                5 * b2_k45 as an integer 0..5 (poses within 4.5 A)
    y                      label (0/1)
    c_star_A               4.5
    group_id               split group (equal to the split file)
    b1_score, b2_k80, b3_prob, rank1_pose   gate columns kept for P3, text copied unchanged

The residue columns are positions in the gate's correspondence lists (peptide segment
positions then attached ligands; receptor chains in chain-map order), so they identify a
pair only inside its case. The B2 builder uses them only to verify one row per pair; a
join with the tool's own tables needs the correspondence (see the R-06 notes).

``MANIFEST.json`` records the SHA-256 of this script, of the split file, of every shard
that was opened and of ``pairs_DEV.csv``, the counts (cases, groups, pairs, positives,
k_label levels, rows and positives per case), the hierarchical and pooled positive
rates, the same figures for the gate's comparison set (cases with any ``b3_prob``, as in
``scripts/gates/g3_headroom.py``) and the number of files in the folder that were not
opened. The hierarchical rate averages labels over pairs in a case, cases in a group and
groups (each group counts once); the pooled rate is the share of positive rows. They are
different quantities.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ringpepcert.names import C_STAR_A, N_POSES
from ringpepcert.research.splits import (
    DEV,
    SplitFileCheck,
    SplitTable,
    SplitViolation,
    case_id,
    check_split_file,
    dev_cases,
    group_key,
    load_split,
)

EXIT_INPUT = 2
SHARD_HEADER: tuple[str, ...] = (
    "pdb", "chain", "split", "group_id", "i_pep", "j_rec", "label",
    "b1_score", "b2_k45", "b2_k80", "b3_prob", "rank1_pose",
)  # fmt: skip
OUT_COLUMNS: tuple[str, ...] = (
    "case_pdb", "case_chain", "peptide_residue_id", "receptor_residue_id", "k_label", "y",
    "c_star_A", "group_id", "b1_score", "b2_k80", "b3_prob", "rank1_pose",
)  # fmt: skip
PAIRS_NAME = "pairs_DEV.csv"
MANIFEST_NAME = "MANIFEST.json"
# Rank-1 distances beyond the 8 A search radius were written as 20 A (amendment A4 section 4).
B1_CAP_A = 20.0
_UINT = re.compile(r"[0-9]+")
_MAX_LISTED = 20

_CONFIGS = Path(__file__).resolve().parents[2] / "configs"
FREEZE_FILES: tuple[Path, ...] = (_CONFIGS / "FREEZE_v2.sha256", _CONFIGS / "FREEZE_v1.sha256")


class InputProblem(ValueError):
    """The shards cannot be turned into the DEV table; nothing is written."""


@dataclass
class CaseRows:
    pdb: str
    chain: str
    group_id: str
    shard_name: str
    shard_sha256: str
    rows: list[list[str]] = field(default_factory=list)  # OUT_COLUMNS order
    labels: list[int] = field(default_factory=list)
    k45: list[int] = field(default_factory=list)
    has_b3: bool = False

    @property
    def case(self) -> str:
        return f"{self.pdb}_{self.chain}"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Write the DEV pair table (pairs_DEV.csv, MANIFEST.json) from the DEV "
        "shards of the 2026-12-06 gate run; TEST shards are never opened."
    )
    parser.add_argument("--shards", required=True, type=Path, help="folder of <PDB>_<CHAIN>.csv")
    parser.add_argument("--split", required=True, type=Path, help="split file (split_v1.csv)")
    parser.add_argument("--out", required=True, type=Path, help="output folder")
    parser.add_argument(
        "--allow-unfrozen-split",
        action="store_true",
        help="go on with a split file that does not have the registered SHA-256 (tests only)",
    )
    parser.add_argument("--overwrite", action="store_true", help="replace existing outputs")
    return parser


def _checked_split(path: Path, *, allow_unfrozen: bool) -> SplitFileCheck:
    check = check_split_file(path, FREEZE_FILES)
    if check.frozen:
        return check
    reason = (
        f"no registered digest could be read ({check.problem})"
        if check.frozen_sha256 is None
        else f"its SHA-256 is {check.sha256}, the freeze files register {check.frozen_sha256}"
    )
    if not allow_unfrozen:
        raise SplitViolation(
            f"{path} is not the frozen split file: {reason}. The DEV/TEST choice of shards "
            "follows this file, so only the registered one is accepted (tests: "
            "--allow-unfrozen-split)."
        )
    print(f"warning: --allow-unfrozen-split: {path}: {reason}", file=sys.stderr)
    return check


def _k_of(text: str) -> int | None:
    """``5 * value`` as an integer 0..5, or None when the text is not ``k / 5``."""
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    k = value * N_POSES
    if k != k.to_integral_value() or not 0 <= k <= N_POSES:
        return None
    return int(k)


def _finite(text: str) -> float | None:
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _read_case(path: Path, pdb: str, chain: str, group: str, problems: list[str]) -> CaseRows:
    """Read one DEV shard (one ``open``), check every row, return its output rows."""
    with open(path, "rb") as handle:  # the only place a shard is opened
        data = handle.read()
    result = CaseRows(pdb, chain, group, path.name, hashlib.sha256(data).hexdigest())
    name = path.name
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        problems.append(f"{name}: not UTF-8 ({exc})")
        return result
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header is None or tuple(header) != SHARD_HEADER:
        problems.append(f"{name}: header {header!r} is not the gate header {list(SHARD_HEADER)}")
        return result

    seen: set[tuple[int, int]] = set()
    rank1: set[str] = set()
    for line_no, row in enumerate(reader, start=2):
        where = f"{name} line {line_no}"
        if not row:
            continue
        if len(row) != len(SHARD_HEADER):
            problems.append(f"{where}: {len(row)} fields instead of {len(SHARD_HEADER)}")
            continue
        cell = dict(zip(SHARD_HEADER, row, strict=True))
        if cell["pdb"].strip().upper() != pdb or cell["chain"].strip() != chain:
            problems.append(
                f"{where}: row names case {cell['pdb']}_{cell['chain']}, file is {pdb}_{chain}"
            )
        if cell["split"].strip() != DEV:
            problems.append(f"{where}: split is {cell['split']!r}, not {DEV!r}")
        if group_key(cell["group_id"]) != group:
            problems.append(
                f"{where}: group_id {cell['group_id']!r} differs from the split file ({group!r})"
            )
        if not (_UINT.fullmatch(cell["i_pep"]) and _UINT.fullmatch(cell["j_rec"])):
            problems.append(f"{where}: i_pep/j_rec {cell['i_pep']!r}/{cell['j_rec']!r}")
            continue
        key = (int(cell["i_pep"]), int(cell["j_rec"]))
        if key in seen:
            problems.append(f"{where}: pair (i_pep, j_rec) = {key} repeats")
        seen.add(key)
        if cell["label"] not in ("0", "1"):
            problems.append(f"{where}: label {cell['label']!r} is not 0 or 1")
            continue
        k45, k80 = _k_of(cell["b2_k45"]), _k_of(cell["b2_k80"])
        if k45 is None:
            problems.append(f"{where}: b2_k45 {cell['b2_k45']!r} is not k/5 with k in 0..5")
            continue
        if k80 is None or k80 < 1 or k80 < k45:
            problems.append(
                f"{where}: b2_k80 {cell['b2_k80']!r} is not k/5 with 1 <= k80 and k45 <= k80"
            )
        b1 = _finite(cell["b1_score"])
        if b1 is None or not -B1_CAP_A <= b1 <= 0.0:
            problems.append(f"{where}: b1_score {cell['b1_score']!r} is not in [-20, 0]")
        if cell["b3_prob"].strip():
            b3 = _finite(cell["b3_prob"])
            if b3 is None or not 0.0 <= b3 <= 1.0:
                problems.append(f"{where}: b3_prob {cell['b3_prob']!r} is not in [0, 1]")
            result.has_b3 = True
        rank1.add(cell["rank1_pose"].strip())
        result.labels.append(int(cell["label"]))
        result.k45.append(k45)
        result.rows.append(
            [
                pdb,
                chain,
                str(key[0]),
                str(key[1]),
                str(k45),
                cell["label"],
                f"{C_STAR_A:g}",
                group,
                cell["b1_score"],
                cell["b2_k80"],
                cell["b3_prob"],
                cell["rank1_pose"],
            ]  # fmt: skip
        )
    if len(rank1) > 1 or not rank1 <= {str(k) for k in range(N_POSES)}:
        problems.append(f"{name}: rank1_pose takes {sorted(rank1)}, expected one value in 0..4")
    return result


def _rates(cases: list[CaseRows]) -> dict[str, object]:
    """Counts and positive rates of a set of cases with at least one row each.

    Hierarchical rate ``1/S sum_g 1/m_g sum_{i in g} 1/n_i sum_j y_ij``; pooled rate
    ``sum y / sum n``.
    """
    if not cases:
        return {
            "cases": 0,
            "groups": 0,
            "pairs": 0,
            "positives": 0,
            "hierarchical_positive_rate": None,
            "pooled_positive_rate": None,
        }
    by_group: dict[str, list[float]] = {}
    for c in cases:
        by_group.setdefault(c.group_id, []).append(math.fsum(c.labels) / len(c.labels))
    group_means = [math.fsum(v) / len(v) for v in by_group.values()]
    n_pairs = sum(len(c.labels) for c in cases)
    n_pos = sum(sum(c.labels) for c in cases)
    return {
        "cases": len(cases),
        "groups": len(by_group),
        "pairs": n_pairs,
        "positives": n_pos,
        "hierarchical_positive_rate": math.fsum(group_means) / len(group_means),
        "pooled_positive_rate": n_pos / n_pairs,
    }


def _listed(items: Sequence[str]) -> str:
    shown = "; ".join(items[:_MAX_LISTED])
    return shown + (f"; ... ({len(items)} in total)" if len(items) > _MAX_LISTED else "")


def _sha256_file(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as handle:
        handle.write(data)
    os.replace(tmp, path)


def build(args: argparse.Namespace) -> dict[str, object]:
    split_check = _checked_split(args.split, allow_unfrozen=args.allow_unfrozen_split)
    table: SplitTable = load_split(args.split)
    dev = dev_cases(table)
    not_dev = sorted(case_id(k) for k, row in table.items() if row.split != DEV)
    if not dev:
        raise InputProblem(f"{args.split} lists no DEV case")
    if not args.shards.is_dir():
        raise InputProblem(f"{args.shards} is not a folder")

    out_pairs, out_manifest = args.out / PAIRS_NAME, args.out / MANIFEST_NAME
    existing = [p.name for p in (out_pairs, out_manifest) if p.exists()]
    if existing and not args.overwrite:
        raise InputProblem(f"{args.out} already holds {existing}; pass --overwrite to replace")

    # File names come from the split file. A missing DEV shard stops the run before any
    # shard is read.
    wanted = [(key, args.shards / f"{case_id(key)}.csv") for key in dev]
    missing = [path.name for _, path in wanted if not path.is_file()]
    if missing:
        raise InputProblem(f"{len(missing)} DEV shard(s) missing: {_listed(missing)}")

    problems: list[str] = []
    cases = [
        _read_case(path, key[0], key[1], table[key].group_id, problems) for key, path in wanted
    ]
    if problems:
        raise InputProblem(
            f"{len(problems)} problem(s) in the DEV shards; nothing was written: "
            + _listed(problems)
        )
    with_rows = [c for c in cases if c.rows]
    if not with_rows:
        raise InputProblem("the DEV shards hold no rows")

    # Folder entries that were not opened, counted by name only.
    dev_names = {path.name for _, path in wanted}
    test_names = {f"{name}.csv" for name in not_dev}
    listing = sorted(p.name for p in args.shards.iterdir())
    unopened_test = [n for n in listing if n in test_names]
    unopened_other = [n for n in listing if n not in dev_names and n not in test_names]

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(OUT_COLUMNS)
    for c in cases:
        writer.writerows(c.rows)
    pairs_bytes = buffer.getvalue().encode("utf-8")

    levels = [0] * (N_POSES + 1)
    for c in cases:
        for k in c.k45:
            levels[k] += 1
    comparison = [c for c in with_rows if c.has_b3]
    script = Path(__file__).resolve()
    manifest: dict[str, object] = {
        "purpose": "R-04 DEV pair table for the B2 baseline bundle, from the DEV shards of the "
        "2026-12-06 gate run (scripts/gates/g3_build_pairs.py); TEST shards not opened",
        "script": "scripts/research/make_dev_pairs.py",
        "script_sha256": _sha256_file(script),
        "python": sys.version.split()[0],
        "c_star_A": C_STAR_A,
        "inputs": {
            "split_file": args.split.as_posix(),
            "split_sha256": split_check.sha256,
            "split_frozen": split_check.frozen,
            "frozen_split_sha256": split_check.frozen_sha256,
            "shards_folder": args.shards.as_posix(),
            "dev_shards_opened": len(cases),
            "dev_shard_sha256": {c.shard_name: c.shard_sha256 for c in cases},
        },
        "not_opened": {
            "test_cases_in_split": len(not_dev),
            "test_shards_in_folder": len(unopened_test),
            "other_files_in_folder": len(unopened_other),
        },
        "output": {
            "file": PAIRS_NAME,
            "sha256": hashlib.sha256(pairs_bytes).hexdigest(),
            "rows": sum(len(c.rows) for c in cases),
            "columns": list(OUT_COLUMNS),
            "row_order": "cases sorted by (PDB, chain); rows in shard order",
            "residue_id_columns": "str(i_pep) and str(j_rec): positions in the gate's "
            "correspondence lists, meaningful only inside a case; not tool residue ids",
            "k_label": "5 * b2_k45, read as a decimal number",
        },
        "counts_all_dev": {
            **_rates(with_rows),
            "dev_cases_in_split": len(dev),
            "dev_cases_without_rows": sorted(c.case for c in cases if not c.rows),
            "k_label_levels": {str(k): n for k, n in enumerate(levels)},
        },
        "counts_comparison_set": {
            "rule": "cases with any non-empty b3_prob (scripts/gates/g3_headroom.py)",
            **_rates(comparison),
            "dropped_cases": sorted(c.case for c in with_rows if not c.has_b3),
        },
        "per_case": {
            c.case: {"group_id": c.group_id, "rows": len(c.rows), "positives": sum(c.labels)}
            for c in cases
        },
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    args.out.mkdir(parents=True, exist_ok=True)
    _write_atomic(out_pairs, pairs_bytes)
    _write_atomic(out_manifest, manifest_bytes)
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        manifest = build(args)
    except SplitViolation as exc:
        print(f"split violation, nothing was written: {exc}", file=sys.stderr)
        return EXIT_INPUT
    except (InputProblem, ValueError, FileNotFoundError) as exc:
        print(f"input problem, nothing was written: {exc}", file=sys.stderr)
        return EXIT_INPUT
    summary = {key: manifest[key] for key in ("output", "counts_all_dev", "counts_comparison_set")}
    summary["not_opened"] = manifest["not_opened"]
    json.dump(summary, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
