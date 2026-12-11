"""Build the DEV-calibrated B2 baseline bundle from a pair-level table.

Example (every option shown is required; nothing is written inside ``src/`` by default)::

    uv run --no-sync python scripts/research/build_b2_bundle.py \\
        --pairs results/<run>/pairs_DEV.csv --split configs/split_v1.csv \\
        --out results/<run>/bundles --bundle-id b2-dev-protenix-v2-c45 \\
        --label-basis <decided by the project owner> --c-star-A 4.5 --created 2026-12-08

Input table (CSV or parquet), one row per candidate pair of a DEV case:

    case_pdb             PDB id of the case, e.g. 9CDZ
    case_chain           peptide chain (label_asym_id) of the case, e.g. B
    peptide_residue_id   peptide residue of the pair, as in the tool's tables (chain:number:name)
    receptor_residue_id  receptor residue of the pair
    k_label              number of the five poses with min heavy-atom distance <= c_star_A (0..5)
    y                    experimental label at c_star_A: 1 contact, 0 no contact, empty = undeterminable
    c_star_A             optional; if present it must equal --c-star-A on every row

Other columns are ignored. ``group_id`` is taken from the split file.

Steps, in this order; any failure ends with exit code 2 and nothing is written.

1. ``--c-star-A`` must be ``names.C_STAR_A`` (4.5). The cutoff is fixed by the
   preregistration and a bundle with another value cannot be loaded; the option exists so
   that the operator states the cutoff of the table.
2. The split file is hashed and compared with the digest that the freeze files
   (``configs/FREEZE_v2.sha256`` and ``FREEZE_v1.sha256``, read now, never written; they
   must agree) register for ``split_v1.csv``. A different file stops the run, because the
   DEV guard is only as good as the split file: a copy in which a TEST case is relabelled
   DEV would pass every later check. ``--allow-unfrozen-split`` goes on with another file
   (tests, synthetic tables); ``training.split_frozen`` and the bundle notice then say so.
3. Only the two case columns of the table are read; a case that is not a DEV case of the
   split file stops the run before any label is loaded.
4. The table is read and checked: required columns, the ``c_star_A`` column if present,
   one row per (case, peptide residue, receptor residue).
5. ``--exclude-case`` and ``--drop-undetermined`` are applied and what they remove is
   counted in cases and groups, not only in rows (see "Reported denominators").
6. The labels must hold both classes.
7. B2 is evaluated on DEV out of fold (see "What the score means").
8. The calibrator is fitted on all remaining rows, ``<bundle-id>.bundle.json`` is written
   and ``SHA256SUMS`` is updated. The report is printed to standard output as JSON.

What the score means. ``dev_oof_hierarchical_brier`` is computed from predictions made by
five calibrators, each fitted without the split groups of one fold and applied to those
groups (grouped 5-fold, hierarchical weights). It estimates how the *fitting procedure*
(isotonic calibration of ``k_label / 5`` on about four fifths of the DEV groups) scores on
groups it has not seen. It is not the score of the calibrator stored in the bundle: that
one is refitted on all DEV rows in step 8 and is never applied here to a row it has not
seen (its in-sample score would be optimistic and is not computed). The stored calibrator
is fitted on more groups and is usually no worse than the estimate, but that is not
guaranteed and the estimate is not a bound. The interval is a percentile bootstrap over
split groups with the predictions held fixed: it shows the spread over resampled groups,
not the variability of refitting, and not the dependence on the fold assignment (the
seed). Nothing here is evidence about TEST cases or about other engines or conditions.

A fold with one label class. If the rows outside a fold all carry the same label ``c``,
the calibrator fitted on them is the constant ``c`` whatever the scores are. The rows of
that fold are then all predicted ``c`` and their squared error is 0 or 1 by label alone,
so their part of the score is a count of labels and not a measurement of calibration: it
is undetermined as an out-of-fold result. The script then stops with exit code 2 and
writes nothing; it does not report a number, and it has no option to go on. (The same
holds for a table whose labels are all one class, where the Brier score would be exactly
0; that is caught in step 6.) The flags are stored in ``training`` so that a bundle shows
that the check ran: ``dev_oof_single_class_folds`` (always empty in a written bundle) and
``dev_oof_rows_out_of_range`` (held-out rows whose score lay outside the score range of
their training folds and whose prediction is therefore the clipped end value).

Reported denominators. The hierarchical score averages pairs in a case, cases in a group
and groups (``S`` groups, ``m_g`` cases, ``n_i`` pairs). A case all of whose rows are
dropped as undeterminable leaves the average, which lowers ``m_g`` or ``S`` without any
change in a row count. The report and ``training`` therefore state the DEV cases of the
split file, the cases present in the table and absent from it, the cases and groups
before the drop, and the ids of the cases and groups that lost every row.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import get_args

import numpy as np
import pandas as pd

from ringpepcert.contracts import BundleKind, LabelBasis
from ringpepcert.io.hashing import sha256_file
from ringpepcert.names import C_STAR_A, N_POSES
from ringpepcert.predict.score import calibrate
from ringpepcert.research.bundle_builder import (
    PAIR_COLS,
    WEIGHTINGS,
    b2_raw_score,
    build_b2_bundle,
    check_unique_pairs,
    require_two_classes,
    table_c_star_source,
    write_bundle,
)
from ringpepcert.research.calibration import oof_isotonic
from ringpepcert.research.metrics import (
    check_labels,
    group_bootstrap,
    hierarchical_base_rate,
    hierarchical_weights,
    hierarchy,
)
from ringpepcert.research.splits import (
    SplitFileCheck,
    SplitViolation,
    case_id,
    case_key,
    check_split_file,
    dev_cases,
    load_split,
    read_dev_table,
)

# Seed registered in configs/gonogo.yaml. How the gate run of 2026-12-06 used it to
# assign groups to folds is not documented, so the fold assignment here may differ.
REGISTERED_SEED = 20261205
EXIT_INPUT = 2

# The freeze files that register the SHA-256 of the split file. They are read at run time
# and never written. Both are consulted: if they disagree, or one cannot be read, there is
# no single registered digest and no split file counts as frozen.
_CONFIGS = Path(__file__).resolve().parents[2] / "configs"
FREEZE_FILES: tuple[Path, ...] = (_CONFIGS / "FREEZE_v2.sha256", _CONFIGS / "FREEZE_v1.sha256")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build the DEV-calibrated B2 baseline bundle (calibrated k_label / 5)."
    )
    parser.add_argument("--pairs", required=True, type=Path, help="pair table, .csv or .parquet")
    parser.add_argument("--split", required=True, type=Path, help="split file (split_v1.csv)")
    parser.add_argument("--out", required=True, type=Path, help="folder for the bundle file")
    parser.add_argument("--bundle-id", required=True)
    parser.add_argument("--label-basis", required=True, choices=get_args(LabelBasis))
    parser.add_argument(
        "--label-basis-detail",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="entry of label_basis_detail; repeat for several",
    )
    parser.add_argument(
        "--c-star-A",
        required=True,
        type=float,
        dest="c_star_A",
        help=(
            "label cutoff in angstrom with which k_label and y of the table were computed; "
            f"must be {C_STAR_A:g}, the value fixed by the preregistration"
        ),
    )
    parser.add_argument("--created", required=True, help="date or timestamp stored in the bundle")
    parser.add_argument("--bundle-kind", default="baseline_b2_dev", choices=get_args(BundleKind))
    parser.add_argument("--engine", action="append", default=[], help="default: protenix-v2")
    parser.add_argument(
        "--condition", action="append", default=[], help="default: holo_receptor_template_given"
    )
    parser.add_argument("--weighting", default="hierarchical", choices=WEIGHTINGS)
    parser.add_argument(
        "--exclude-case",
        action="append",
        default=[],
        metavar="PDB_CHAIN",
        help="leave a DEV case out (for the registered comparison set: cases without B3)",
    )
    parser.add_argument(
        "--drop-undetermined",
        action="store_true",
        help="drop rows with an empty y instead of stopping; rows, cases and groups are reported",
    )
    parser.add_argument(
        "--allow-unfrozen-split",
        action="store_true",
        help=(
            "go on although the split file does not have the SHA-256 registered in the freeze "
            "files (tests and synthetic tables only); recorded in the bundle"
        ),
    )
    parser.add_argument("--n-splits", type=int, default=5)
    parser.add_argument("--n-boot", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=REGISTERED_SEED)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def _detail(items: Sequence[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            raise ValueError(f"--label-basis-detail expects KEY=VALUE, got {item!r}")
        out[key.strip()] = value.strip()
    return out


def _excluded(items: Sequence[str]) -> list[tuple[str, str]]:
    keys = []
    for item in items:
        pdb, sep, chain = item.partition("_")
        if not sep or not pdb or not chain:
            raise ValueError(f"--exclude-case expects PDB_CHAIN (for example 9DBN_B), got {item!r}")
        keys.append(case_key(pdb, chain))
    return keys


def _checked_split(path: Path, *, allow_unfrozen: bool) -> SplitFileCheck:
    """Compare the split file with the registered digest; stop unless equal or overridden."""
    check = check_split_file(path, FREEZE_FILES)
    if check.frozen:
        return check
    if check.frozen_sha256 is None:
        reason = f"no registered digest could be read ({check.problem})"
    else:
        reason = (
            f"its SHA-256 is {check.sha256} but the freeze files register {check.frozen_sha256}"
        )
    if not allow_unfrozen:
        raise SplitViolation(
            f"{path} is not the frozen split file: {reason}. The DEV guard would follow "
            "whatever this file says. Use the registered split file, or pass "
            "--allow-unfrozen-split for a test or synthetic table (it is recorded in the bundle)."
        )
    print(f"warning: --allow-unfrozen-split: {path}: {reason}", file=sys.stderr)
    return check


def _cases(frame: pd.DataFrame) -> set[str]:
    keys = zip(frame["case_pdb"].tolist(), frame["case_chain"].tolist(), strict=True)
    return {case_id(key) for key in keys}


def _groups(frame: pd.DataFrame) -> set[str]:
    return {str(g) for g in frame["group_id"].tolist()}


def run(args: argparse.Namespace) -> dict[str, object]:
    detail = _detail(args.label_basis_detail)
    excluded = _excluded(args.exclude_case)
    if args.c_star_A != C_STAR_A:
        raise ValueError(
            f"--c-star-A must be {C_STAR_A:g}: the label cutoff is fixed by the preregistration "
            f"and a bundle with another value cannot be loaded ({args.c_star_A!r} was given). "
            "A table computed at another cutoff cannot be used."
        )

    split_check = _checked_split(args.split, allow_unfrozen=args.allow_unfrozen_split)
    table = load_split(args.split)
    # Raises SplitViolation before any label is loaded. The pair ids stay text.
    pairs = read_dev_table(args.pairs, table, text_columns=PAIR_COLS)
    lacking = [c for c in (*PAIR_COLS, "k_label", "y") if c not in pairs.columns]
    if lacking:
        raise ValueError(f"{args.pairs}: column(s) {lacking} are missing")
    c_star_source = table_c_star_source(pairs, args.c_star_A)
    check_unique_pairs(pairs)  # on every row read, before anything is removed
    n_read = len(pairs)

    # Unit accounting (see "Reported denominators" in the module docstring).
    dev_in_split = {case_id(key) for key in dev_cases(table)}
    in_table = _cases(pairs)
    absent_from_table = sorted(dev_in_split - in_table)

    keys = list(zip(pairs["case_pdb"].tolist(), pairs["case_chain"].tolist(), strict=True))
    present = set(keys)
    absent = [f"{p}_{c}" for p, c in excluded if (p, c) not in present]
    if absent:
        raise ValueError(f"--exclude-case names case(s) that are not in the table: {absent}")
    if excluded:
        drop = set(excluded)
        pairs = pairs.loc[[k not in drop for k in keys]]
    n_excluded = n_read - len(pairs)
    if len(pairs) == 0:
        raise ValueError("no rows are left after --exclude-case")
    cases_before, groups_before = _cases(pairs), _groups(pairs)

    undetermined = pairs["y"].isna().to_numpy()
    if undetermined.any():
        if not args.drop_undetermined:
            raise ValueError(
                f"{int(undetermined.sum())} row(s) have no label (empty y). Remove them or pass "
                "--drop-undetermined; the scored population is the determinable pairs only."
            )
        pairs = pairs.loc[~undetermined]
    pairs = pairs.reset_index(drop=True)
    if len(pairs) == 0:
        raise ValueError("no labelled rows are left")
    lost_cases = sorted(cases_before - _cases(pairs))
    lost_groups = sorted(groups_before - _groups(pairs))

    score = b2_raw_score(pairs["k_label"].to_numpy())
    y = check_labels(pairs["y"].to_numpy())
    require_two_classes(y)
    shape = hierarchy(pairs)
    weight = hierarchical_weights(pairs) if args.weighting == "hierarchical" else None

    oof = oof_isotonic(
        score,
        y,
        pairs["group_id"].to_numpy(),
        n_splits=args.n_splits,
        seed=args.seed,
        sample_weight=weight,
    )
    if oof.single_class_folds:
        folds = ", ".join(str(f) for f in oof.single_class_folds)
        raise ValueError(
            f"fold(s) {folds}: the rows outside the fold all carry one label, so the calibrator "
            "for the fold is a constant and the out-of-fold score of its rows is undetermined "
            "(it would count labels, not measure calibration). All rows of one class sit in "
            "the groups of a single fold: the table is too small for a grouped "
            f"{args.n_splits}-fold or the label column is wrong."
        )
    scored = pairs.assign(p_b2_oof=oof.p)
    interval = group_bootstrap(scored, "p_b2_oof", n_boot=args.n_boot, seed=args.seed)
    pi = hierarchical_base_rate(pairs)
    rows_out_of_range = int(oof.out_of_range.sum())

    excluded_ids = sorted(f"{p}_{c}" for p, c in excluded)
    units: dict[str, int | list[str]] = {
        "dev_cases_in_split": len(dev_in_split),
        "dev_cases_in_table": len(in_table),
        "dev_cases_absent_from_table": len(absent_from_table),
        "cases_absent_from_table": absent_from_table,
        "excluded_cases": excluded_ids,
        "n_cases_before_drop": len(cases_before),
        "n_groups_before_drop": len(groups_before),
        "rows_dropped_undetermined": int(undetermined.sum()),
        "n_cases_without_determinable_pairs": len(lost_cases),
        "cases_without_determinable_pairs": lost_cases,
        "n_groups_without_determinable_pairs": len(lost_groups),
        "groups_without_determinable_pairs": lost_groups,
    }
    training: dict[str, str | int | float | list[str]] = {
        "pairs_file": args.pairs.name,
        "pairs_sha256": sha256_file(args.pairs),
        **units,
        # Out-of-fold evaluation of the fitting procedure; not the score of the stored
        # calibrator, which is refitted on all rows (module docstring, "What the score means").
        "dev_oof_hierarchical_brier": interval.score,
        "dev_oof_brier_ci95_low": interval.ci[0],
        "dev_oof_brier_ci95_high": interval.ci[1],
        "dev_oof_folds": args.n_splits,
        "dev_oof_seed": args.seed,
        "dev_oof_single_class_folds": [str(f) for f in oof.single_class_folds],
        "dev_oof_rows_out_of_range": rows_out_of_range,
        "dev_bootstrap_n": args.n_boot,
        "dev_hierarchical_base_rate": pi,
    }
    bundle = build_b2_bundle(
        pairs,
        bundle_id=args.bundle_id,
        label_basis=args.label_basis,
        label_basis_detail=detail,
        engines=args.engine or ["protenix-v2"],
        conditions=args.condition or ["holo_receptor_template_given"],
        c_star_A=args.c_star_A,
        created=args.created,
        training=training,
        bundle_kind=args.bundle_kind,
        weighting=args.weighting,
        split_table=table,
        split_check=split_check,
    )
    path = write_bundle(bundle, args.out, overwrite=args.overwrite)

    calibrator = bundle.members[0].calibrator
    by_level, _ = calibrate(np.arange(N_POSES + 1) / N_POSES, calibrator)
    return {
        "bundle_path": str(path),
        "bundle_id": bundle.bundle_id,
        "bundle_kind": bundle.bundle_kind,
        "label_basis": bundle.label_basis,
        "bundle_sha256": sha256_file(path),
        "c_star_A": bundle.c_star_A,
        "c_star_A_source": c_star_source,
        "split_file": split_check.file_name,
        "split_sha256": split_check.sha256,
        "split_frozen": "yes" if split_check.frozen else "no",
        "frozen_split_sha256": split_check.frozen_sha256,
        "weighting": args.weighting,
        "rows_read": n_read,
        "rows_excluded_by_case": n_excluded,
        **units,
        "n_pairs": shape.n_rows,
        "n_positive_pairs": int(y.sum()),
        "n_cases": shape.n_cases,
        "n_groups": shape.n_groups,
        "hierarchical_base_rate": pi,
        "uninformative_brier": pi * (1.0 - pi),
        "b2_oof_hierarchical_brier": interval.score,
        "b2_oof_brier_ci95": list(interval.ci),
        "b2_oof_brier_is": (
            "out-of-fold estimate for the fitting procedure on held-out groups; "
            "not the score of the stored calibrator, which is refitted on all rows"
        ),
        "oof": {
            "n_splits": args.n_splits,
            "seed": args.seed,
            "single_class_folds": list(oof.single_class_folds),
            "rows_out_of_range": rows_out_of_range,
        },
        "bootstrap": {"unit": "split_group", "n_boot": args.n_boot, "seed": args.seed},
        "calibrator_knots": {"x": calibrator.x, "y": calibrator.y},
        "p_contact_by_k_label": {str(k): float(v) for k, v in enumerate(by_level.tolist())},
    }


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        report = run(args)
    except SplitViolation as exc:
        print(f"split violation, nothing was written: {exc}", file=sys.stderr)
        return EXIT_INPUT
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"input problem, nothing was written: {exc}", file=sys.stderr)
        return EXIT_INPUT
    json.dump(report, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
