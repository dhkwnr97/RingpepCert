"""Build the DEV-calibrated B2 baseline bundle from a pair-level table.

Example (every option shown is required; nothing is written inside ``src/`` by default)::

    uv run --no-sync python scripts/research/build_b2_bundle.py \\
        --pairs results/<run>/pairs_DEV.csv --split configs/split_v1.csv \\
        --out results/<run>/bundles --bundle-id b2-dev-protenix-v2-c45 \\
        --label-basis <decided by the project owner> --c-star-A 4.5 --created 2026-12-08

The registered build of the shipped B2 bundle, with every option and the A5 label-basis
record, is ``scripts/research/build_b2_registered.py``.

Why the registered gate procedure is the default. The B2 bundle is the baseline that the
model (P3) and the single TEST evaluation (P4) are compared against, and the
preregistration fixed that comparison against the B2 the gate run of 2026-12-06 measured
(``scripts/gates/g3_headroom.py``: hierarchical Brier 0.068094 on 142 DEV cases). That
number came from isotonic calibration fitted *without* sample weights in the folds of
scikit-learn ``GroupKFold(5)`` (no shuffle, no seed). The defaults ``--folds
gate-groupkfold`` and ``--weighting none`` therefore reproduce it; ``--gate-report``
checks that they do. The earlier defaults of this script (seeded round-robin folds,
hierarchical weights) remain available as ``--folds seeded`` and ``--weighting
hierarchical``; on the same rows they give 0.068127, a different baseline.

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
7. B2 is evaluated on DEV out of fold (see "What the score means"). With
   ``--gate-report`` the gate's own B2 figures are read and stored next to these; when
   the procedure is the registered one (``--folds gate-groupkfold --weighting none``) the
   out-of-fold hierarchical and pooled Brier scores must equal the gate's to 6 decimals,
   and the pair, case and group counts must be equal, or the run stops.
8. The calibrator is fitted on all remaining rows, ``<bundle-id>.bundle.json`` is written
   and ``SHA256SUMS`` is updated. The report is printed to standard output as JSON.

Folds (``--folds``). ``gate-groupkfold`` (default): ``calibration.gate_group_kfold``, the
gate's ``GroupKFold(n_splits)`` on integer group ids, which gives each group in turn,
largest first, to the fold with the fewest rows; no seed is used. ``seeded``:
``calibration.group_folds``, group ids shuffled with ``--seed`` and dealt round-robin
(equal numbers of groups per fold). The assignment is stored in ``training``
(``dev_oof_fold_of_group``) because P3-2 must state how its folds relate to it.

Weighting (``--weighting``). ``none`` (default): no sample weights, as the gate.
``uniform``: every row weight 1, the same fit. ``hierarchical``: ``1 / (S * m_g * n_i)``.

Bootstrap. The interval stored as ``dev_oof_brier_ci95_*`` is the percentile interval of
``--n-boot`` (registered: 10,000) resamples of split groups with seed ``--seed``
(registered: 20261205), drawn by ``metrics.group_bootstrap``. The gate reported a
2,000-draw interval drawn another way; with ``--gate-report`` it is stored separately as
``gate_b2_brier_ci95_*_2000_draws`` and is not the registered interval.

What the score means. ``dev_oof_hierarchical_brier`` is computed from predictions made by
five calibrators, each fitted without the split groups of one fold and applied to those
groups (grouped 5-fold). It estimates how the *fitting procedure* (isotonic calibration of
``k_label / 5`` on about four fifths of the DEV groups) scores on groups it has not seen. It is not the score of the calibrator stored in the bundle: that
one is refitted on all DEV rows in step 8 and is never applied here to a row it has not
seen (its in-sample score would be optimistic and is not computed). The stored calibrator
is fitted on more groups and is usually no worse than the estimate, but that is not
guaranteed and the estimate is not a bound. The interval is a percentile bootstrap over
split groups with the predictions held fixed: it shows the spread over resampled groups,
not the variability of refitting, and not the dependence on the fold assignment.
``dev_oof_pooled_brier`` (every pair weighted equally) is a diagnostic, not the registered
score. Nothing here is evidence about TEST cases or about other engines or conditions.

On which pairs. The calibrator and the score see only the rows of the table, and a row
needs a label: for the gate's table, a candidate pair whose two residues are observed in
the experimental structure and whose label is determinate. So the calibrator estimates
P(contact | k_label, label determinable), and the out-of-fold score describes it on that
population. The tool computes ``k_label`` the same way for every candidate, including
pairs whose label could not have been determined; for those the same map is applied as
an extrapolation that these rows cannot check. ``build_b2_registered.py`` records how
many such pairs there are (``population_*`` in ``training``).

Use from another script. ``execute(argv, extra_training=...)`` runs the steps above and
returns ``(exit code, report)``; the entries of ``extra_training`` are added to
``training`` (a key the script or the builder writes itself stops the run). ``main`` is
``execute`` followed by printing the report.

Notice (``--notice-template``). Without it the builder's default text is used. With it
the text is ``str.format``-ed with the fields ``bundle_kind``, ``label_basis``,
``engines``, ``conditions`` (comma-separated), ``c_star_A``, ``n_pairs``, ``n_cases``,
``n_groups``, ``n_splits``, ``n_boot``, ``oof_brier``, ``oof_pooled_brier``, ``ci_low``,
``ci_high`` (floats, so ``{oof_brier:.4f}`` works) and ``detail`` (the
``--label-basis-detail`` entries, ``{detail[key]}``). An unknown field stops the run.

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
from collections.abc import Mapping, Sequence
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
    TrainingValue,
    b2_raw_score,
    build_b2_bundle,
    check_unique_pairs,
    require_two_classes,
    table_c_star_source,
    write_bundle,
)
from ringpepcert.research.calibration import gate_group_kfold, group_folds, oof_isotonic
from ringpepcert.research.metrics import (
    brier,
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
    group_key,
    load_split,
    read_dev_table,
)

# Seed registered in configs/gonogo.yaml. The gate run of 2026-12-06 did not use it for
# the folds (GroupKFold without shuffle); it seeds the bootstrap, and the folds only
# under --folds seeded.
REGISTERED_SEED = 20261205
REGISTERED_N_BOOT = 10000  # configs/gonogo.yaml bootstrap n
REGISTERED_N_SPLITS = 5  # scripts/gates/g3_headroom.py N_FOLDS
EXIT_INPUT = 2
FOLD_METHODS = ("gate-groupkfold", "seeded")
_FOLD_TEXT = {
    "gate-groupkfold": "sklearn GroupKFold(n_splits) without shuffle on integer group ids, "
    "as scripts/gates/g3_headroom.py (calibration.gate_group_kfold); no seed",
    "seeded": "group ids shuffled with numpy default_rng(seed) and dealt round-robin "
    "(calibration.group_folds)",
}
# What --gate-report reads: G3.baselines.B2 of results/20261206_gates/gate_report.json.
_GATE_B2_KEYS = ("brier_hierarchical", "brier_pooled", "brier_ci95_group_bootstrap", "pairs")
_GATE_CI_NOTE = (
    "gate_report.json G3.baselines.B2.brier_ci95_group_bootstrap: 2,000 draws of "
    "numpy rng.choice over the sorted groups, seed 20261205 (scripts/gates/g3_headroom.py), "
    "reporting only; the registered interval (10,000 draws) is dev_oof_brier_ci95_*"
)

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
    parser.add_argument(
        "--weighting",
        default="none",
        choices=WEIGHTINGS,
        help="calibrator sample weights; default none, as the registered gate run",
    )
    parser.add_argument(
        "--folds",
        default="gate-groupkfold",
        choices=FOLD_METHODS,
        help="out-of-fold assignment; default gate-groupkfold (the registered gate folds)",
    )
    parser.add_argument(
        "--gate-report",
        type=Path,
        help="gate_report.json of the 2026-12-06 run: its B2 figures are stored and, for the "
        "registered procedure, must be reproduced to 6 decimals",
    )
    parser.add_argument(
        "--notice-template",
        help="notice text with str.format fields (see the module docstring); default: the "
        "builder's own notice",
    )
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
    parser.add_argument("--n-boot", type=int, default=REGISTERED_N_BOOT)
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


def _group_order(group: object) -> tuple[int, int, str]:
    """Integer ids in numeric order, then any other id as text."""
    text = group_key(group)
    return (0, int(text), "") if text.isdigit() else (1, 0, text)


def _fold_assignment(args: argparse.Namespace, groups: np.ndarray) -> dict[object, int]:
    if args.folds == "gate-groupkfold":
        return gate_group_kfold(groups, n_splits=args.n_splits)
    return group_folds(groups, n_splits=args.n_splits, seed=args.seed)


def _per_fold(pairs: pd.DataFrame, fold: np.ndarray, y: np.ndarray) -> list[dict[str, int]]:
    """Units and rows held out in each fold; intermediate k (1..4) is where calibration acts."""
    k = pairs["k_label"].to_numpy()
    out = []
    for f in sorted(set(fold.tolist())):
        held = fold == f
        part = pairs.loc[held]
        out.append(
            {
                "fold": int(f),
                "groups": int(part["group_id"].nunique()),
                "cases": len(_cases(part)),
                "rows": int(held.sum()),
                "positives": int(y[held].sum()),
                "rows_k_label_1_to_4": int(((k >= 1) & (k <= N_POSES - 1) & held).sum()),
            }
        )
    return out


def _read_gate_report(path: Path) -> dict[str, object]:
    """``G3.baselines.B2`` and ``G3_pi_prerecorded`` of the gate report; nothing else is used."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        b2 = report["G3"]["baselines"]["B2"]
        pi = report["G3_pi_prerecorded"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ValueError(
            f"{path}: cannot read G3.baselines.B2 and G3_pi_prerecorded: {exc!r}"
        ) from exc
    missing = [key for key in (*_GATE_B2_KEYS, "cases", "groups") if key not in b2]
    ci = b2.get("brier_ci95_group_bootstrap")
    if missing or not (isinstance(ci, list) and len(ci) == 2):
        raise ValueError(f"{path}: G3.baselines.B2 lacks {missing or ['a two-value CI']}")
    return {"b2": b2, "pi": pi}


def _gate_regression(gate: dict[str, object], measured: dict[str, float | int]) -> list[str]:
    """Differences between this run and the gate's B2 (6 decimals for scores, exact counts)."""
    b2 = gate["b2"]
    assert isinstance(b2, dict)
    problems = []
    for ours, theirs in (("hierarchical", "brier_hierarchical"), ("pooled", "brier_pooled")):
        if round(float(measured[ours]), 6) != float(b2[theirs]):
            problems.append(f"{ours} Brier {measured[ours]:.8f} vs gate {b2[theirs]}")
    for ours, theirs in (("n_pairs", "pairs"), ("n_cases", "cases"), ("n_groups", "groups")):
        if int(measured[ours]) != int(b2[theirs]):
            problems.append(f"{ours} {measured[ours]} vs gate {b2[theirs]}")
    return problems


def _notice(template: str, fields: dict[str, object]) -> str:
    try:
        text = template.format(**fields)
    except (KeyError, IndexError, ValueError, AttributeError) as exc:
        raise ValueError(
            f"--notice-template cannot be filled ({exc!r}); fields: {sorted(fields)}"
        ) from exc
    if not text.strip():
        raise ValueError("--notice-template gives an empty notice")
    return text


def run(
    args: argparse.Namespace, *, extra_training: Mapping[str, TrainingValue] | None = None
) -> dict[str, object]:
    """Steps 1-8 of the module docstring; returns the report.

    ``extra_training`` (used by ``build_b2_registered.py``: population and provenance) is
    added to ``training`` as given. A key that this script or the builder writes itself
    stops the run before anything is written.
    """
    detail = _detail(args.label_basis_detail)
    gate = _read_gate_report(args.gate_report) if args.gate_report is not None else None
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

    groups = pairs["group_id"].to_numpy()
    assignment = _fold_assignment(args, groups)
    oof = oof_isotonic(
        score,
        y,
        groups,
        n_splits=args.n_splits,
        seed=args.seed,
        sample_weight=weight,
        fold_of_group=assignment,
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
    pooled = brier(oof.p, y)
    pi = hierarchical_base_rate(pairs)
    rows_out_of_range = int(oof.out_of_range.sum())
    per_fold = _per_fold(pairs, oof.fold, y)
    fold_of_group = [
        f"{group_key(g)}:{f}"
        for g, f in sorted(oof.fold_of_group.items(), key=lambda t: _group_order(t[0]))
    ]
    registered = (
        args.folds == "gate-groupkfold"
        and args.weighting == "none"
        and args.n_splits == REGISTERED_N_SPLITS
    )
    registered_boot = args.n_boot == REGISTERED_N_BOOT and args.seed == REGISTERED_SEED

    gate_training: dict[str, str | int | float | list[str]] = {}
    gate_summary: dict[str, object] | None = None
    if gate is not None:
        b2, gate_pi = gate["b2"], gate["pi"]
        assert isinstance(b2, dict) and isinstance(gate_pi, dict)
        measured = {
            "hierarchical": interval.score,
            "pooled": pooled,
            "n_pairs": shape.n_rows,
            "n_cases": shape.n_cases,
            "n_groups": shape.n_groups,
        }
        problems = _gate_regression(gate, measured)
        if registered and problems:
            raise ValueError(
                "the registered procedure does not reproduce the gate's B2 ("
                + "; ".join(problems)
                + "). The comparison set of the gate is the DEV cases with B3 (it drops "
                "9DBN_B: --exclude-case 9DBN_B); check the table and the options."
            )
        regression = (
            "reproduced: out-of-fold hierarchical and pooled Brier equal the gate's to 6 "
            "decimals; pairs, cases and groups equal"
            if registered
            else "not compared: the procedure differs from the gate's ("
            + ("; ".join(problems) if problems else "same figures")
            + ")"
        )
        ci_low, ci_high = (float(v) for v in b2["brier_ci95_group_bootstrap"])
        gate_training = {
            "gate_report_file": args.gate_report.name,
            "gate_report_sha256": sha256_file(args.gate_report),
            "gate_b2_brier_hierarchical": float(b2["brier_hierarchical"]),
            "gate_b2_brier_pooled": float(b2["brier_pooled"]),
            "gate_b2_brier_ci95_low_2000_draws": ci_low,
            "gate_b2_brier_ci95_high_2000_draws": ci_high,
            "gate_b2_brier_ci95_2000_draws_source": _GATE_CI_NOTE,
            "gate_b2_regression": regression,
        }
        if "pi_hierarchical_dev_candidates" in gate_pi:
            gate_training["gate_pi_hierarchical_dev_candidates"] = float(
                gate_pi["pi_hierarchical_dev_candidates"]
            )
            gate_training["gate_pi_denominator"] = (
                f"{gate_pi.get('dev_cases')} DEV cases, {gate_pi.get('dev_candidate_pairs')} "
                f"pairs, {gate_pi.get('dev_groups')} groups (all DEV candidate pairs; the rate "
                "of the rows fitted here is dev_hierarchical_base_rate)"
            )
        gate_summary = {"b2": b2, "regression": regression, "differences": problems}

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
        "dev_oof_pooled_brier": pooled,
        "dev_oof_folds": args.n_splits,
        "dev_oof_fold_method": args.folds,
        "dev_oof_fold_rule": _FOLD_TEXT[args.folds],
        **({"dev_oof_seed": args.seed} if args.folds == "seeded" else {}),
        "dev_oof_fold_of_group": fold_of_group,
        "dev_oof_groups_per_fold": [str(f["groups"]) for f in per_fold],
        "dev_oof_rows_per_fold": [str(f["rows"]) for f in per_fold],
        "dev_oof_single_class_folds": [str(f) for f in oof.single_class_folds],
        "dev_oof_rows_out_of_range": rows_out_of_range,
        "dev_oof_registered_procedure": "yes" if registered else "no",
        "dev_bootstrap_n": args.n_boot,
        "dev_bootstrap_seed": args.seed,
        "dev_bootstrap_unit": "split_group",
        "dev_bootstrap_registered": "yes" if registered_boot else "no",
        "dev_hierarchical_base_rate": pi,
        **gate_training,
    }
    if extra_training:
        clash = sorted(set(extra_training) & set(training))
        if clash:
            raise ValueError(f"extra training entries would replace computed key(s) {clash}")
        training.update(extra_training)
    engines = args.engine or ["protenix-v2"]
    conditions = args.condition or ["holo_receptor_template_given"]
    notice = None
    if args.notice_template is not None:
        notice = _notice(
            args.notice_template,
            {
                "bundle_kind": args.bundle_kind,
                "label_basis": args.label_basis,
                "engines": ", ".join(engines),
                "conditions": ", ".join(conditions),
                "c_star_A": args.c_star_A,
                "n_pairs": shape.n_rows,
                "n_cases": shape.n_cases,
                "n_groups": shape.n_groups,
                "n_splits": args.n_splits,
                "n_boot": args.n_boot,
                "oof_brier": interval.score,
                "oof_pooled_brier": pooled,
                "ci_low": interval.ci[0],
                "ci_high": interval.ci[1],
                "detail": detail,
            },
        )
    bundle = build_b2_bundle(
        pairs,
        bundle_id=args.bundle_id,
        label_basis=args.label_basis,
        label_basis_detail=detail,
        engines=engines,
        conditions=conditions,
        c_star_A=args.c_star_A,
        created=args.created,
        training=training,
        bundle_kind=args.bundle_kind,
        weighting=args.weighting,
        notice=notice,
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
        "b2_oof_pooled_brier": pooled,
        "b2_oof_brier_is": (
            "out-of-fold estimate for the fitting procedure on held-out groups; "
            "not the score of the stored calibrator, which is refitted on all rows"
        ),
        "registered_procedure": "yes" if registered else "no",
        "oof": {
            "method": args.folds,
            "n_splits": args.n_splits,
            "seed": args.seed if args.folds == "seeded" else None,
            "single_class_folds": list(oof.single_class_folds),
            "rows_out_of_range": rows_out_of_range,
        },
        "folds": {
            "rule": _FOLD_TEXT[args.folds],
            "per_fold": per_fold,
            "fold_of_group": fold_of_group,
        },
        "bootstrap": {"unit": "split_group", "n_boot": args.n_boot, "seed": args.seed},
        "gate": gate_summary,
        "notice": bundle.notice,
        "notice_characters": len(bundle.notice),
        "calibrator_knots": {"x": calibrator.x, "y": calibrator.y},
        "p_contact_by_k_label": {str(k): float(v) for k, v in enumerate(by_level.tolist())},
    }


def execute(
    argv: Sequence[str] | None = None,
    *,
    extra_training: Mapping[str, TrainingValue] | None = None,
) -> tuple[int, dict[str, object] | None]:
    """Parse ``argv`` and run; ``(0, report)`` or ``(2, None)`` after printing the reason."""
    args = _parser().parse_args(argv)
    try:
        return 0, run(args, extra_training=extra_training)
    except SplitViolation as exc:
        print(f"split violation, nothing was written: {exc}", file=sys.stderr)
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"input problem, nothing was written: {exc}", file=sys.stderr)
    return EXIT_INPUT, None


def print_report(report: Mapping[str, object]) -> None:
    json.dump(report, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")


def main(argv: Sequence[str] | None = None) -> int:
    code, report = execute(argv)
    if report is not None:
        print_report(report)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
