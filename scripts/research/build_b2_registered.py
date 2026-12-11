"""Build the shipped DEV B2 baseline bundle by the registered procedure (R-06).

Example (the build of 2026-12-11)::

    uv run --no-sync python scripts/research/build_b2_registered.py \\
        --pairs results/20261211_r04_dev_pairs/pairs_DEV.csv --split configs/split_v1.csv \\
        --gate-report results/20261206_gates/gate_report.json \\
        --population-audit results/20261211_r06_b2/population_audit.json \\
        --out results/20261211_r06_b2 --created 2026-12-11

This script chooses the options of ``build_b2_bundle.py``, adds the population record and
the build provenance to ``training``, and runs it; it computes no score itself. What it
fixes, and why:

* the procedure the gate used for the registered B2 (hierarchical Brier 0.068094):
  ``--folds gate-groupkfold --weighting none --n-splits 5``, with ``--gate-report`` so
  that the run stops unless it reproduces the gate's figures to 6 decimals. The shipped
  B2 is the baseline that P3 and P4 are compared against, so it must be the registered
  one, not a refit by another procedure;
* the registered bootstrap: 10,000 resamples of split groups, seed 20261205
  (``configs/gonogo.yaml``);
* the registered comparison set: the DEV cases with all three baselines, i.e. without
  the cases listed in ``gate_report.json`` ``G3.dev_cases_dropped_no_b3`` (9DBN_B);
* scope: engine ``protenix-v2``, condition ``holo_receptor_template_given`` (the PRETZEL
  DEV predictions were made with the receptor template given), kind ``baseline_b2_dev``;
* label basis ``provisional`` by amendment A5 (item 5: outputs keep the PROVISIONAL mark;
  the tool's mark is ``label_basis``; both denominators are always stated). The G5
  figures of both denominators are read from ``gate_report.json`` ``G5`` here and stored
  in ``label_basis_detail``; none is typed by hand;
* a notice of about 650 characters at most (``NOTICE_TEMPLATE``); details stay in
  ``training``.

What ``p_contact`` means, and on which pairs. For a candidate pair of a DEV case (some
pose within 8 A) let

* ``k`` be the number of the five poses with the minimum heavy-atom distance <= 4.5 A.
  It depends on the poses only, and the tool and the gate compute it identically (the
  R-06 checks joined tool and gate rows in 13 DEV cases; ``population_audit.py`` checks
  every fit row of every DEV case and stops on a difference);
* ``Y`` be 1 if the pair is within 4.5 A in the experimental structure, else 0;
* ``D`` be 1 if ``Y`` is determinable: both residues observed in the reference and the
  amendment-A2 label not undetermined.

The gate's rows, and so the rows fitted here, are the pairs with ``D = 1`` (plus attached
ligand/cap rows, below). The fit is unweighted, so each knot is the share of ``Y = 1``
among the fitted pairs at that ``k``: it estimates ``m(k) = P(Y = 1 | k, D = 1)`` with every
DEV pair counted once (cases with many pairs count more; the registered Brier instead
weights groups equally). The out-of-fold Brier is computed on the same rows, so it
describes ``m`` on ``D = 1`` pairs of held-out groups and nothing else.

The tool applies the map ``k -> m(k)`` to every candidate. Mechanically that is right:
``k`` is the same quantity on both sides. What the output means depends on ``D``:

* ``D = 1``: ``p_contact`` estimates ``P(Y = 1 | k, D = 1)``, the quantity fitted and
  evaluated;
* ``D = 0`` (a receptor residue not modelled in the experimental structure, or an
  undetermined label): ``Y`` does not exist, ``P(Y = 1 | k, D = 0)`` cannot be estimated
  from these data, and ``p_contact`` is an extrapolation that assumes it equals
  ``P(Y = 1 | k, D = 1)``. That assumption is doubtful: residues missing from an
  experimental model are often disordered or flexible, and under A2 a residue with missing
  atoms is labelled only when a contact is seen (missing atoms and no contact is
  undetermined), so ``D`` is not independent of ``Y``.

For a new complex there is no experimental structure and ``D`` is unknown, so
``p_contact`` reads as the probability of contact *conditional on the pair being
observable, with a determinable label, in an experimental structure*. The notice says so
in one sentence; ``training`` holds the counts from ``--population-audit``
(``population_tool_candidates_<n>``, ``population_tool_candidates_outside_fit_<n>`` and
its parts by reason, where ``<n>`` is the number of comparison-set cases).

The other direction: the gate's peptide rows include attached ligand/cap components,
which the tool does not score (``io/roles.py`` ``INCLUDE_ATTACHED_COMPONENTS = False``).
``population_fit_rows_attached_component`` counts those fit rows, and
``population_fit_rate_max_abs_difference_without_attached_components`` how far the
per-level rates move without them. Both are descriptions of DEV, not validations.

Provenance. ``training`` and ``build_report.json`` record the SHA-256 of the build code
(``BUILD_CODE``) as read when this script runs, the versions of Python, numpy,
scikit-learn, pandas and ringpepcert, and the command line as this process received it
(``python <script> <arguments>``; a launcher such as ``uv run`` is not visible to the
process). Paths in it are relative to the working directory, which is recorded only as
"project root" or not, so that no local path enters a shipped file.

Output. The bundle file and its ``SHA256SUMS`` line are written by ``build_b2_bundle.py``;
this script then writes ``<out>/build_report.json`` (the builder's report plus
``population`` and ``provenance``) and prints the same JSON. An existing
``build_report.json`` stops the run before anything is built unless ``--overwrite``.
Exit codes are those of ``build_b2_bundle.py``.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import platform
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
BUNDLE_ID = "b2-dev-protenix-v2-v1"
ENGINE = "protenix-v2"
CONDITION = "holo_receptor_template_given"
AMENDMENT_FILE = "docs/preregistration_amendment_2026-12-07_A5.md"
REPORT_NAME = "build_report.json"
AUDIT_SCHEMA = "ringpepcert.research.population_audit.v1"
EXIT_INPUT = 2
# Code whose SHA-256 is recorded with the bundle (project-relative paths).
BUILD_CODE: tuple[str, ...] = (
    "scripts/research/make_dev_pairs.py",
    "scripts/research/population_audit.py",
    "scripts/research/build_b2_bundle.py",
    "scripts/research/build_b2_registered.py",
    "src/ringpepcert/research/calibration.py",
    "src/ringpepcert/research/bundle_builder.py",
    "src/ringpepcert/research/metrics.py",
    "src/ringpepcert/research/splits.py",
)

# Filled by build_b2_bundle.py (see its docstring for the fields). Kept short: it is shown
# on screen and in every report; everything else is in training and label_basis_detail.
NOTICE_TEMPLATE = (
    "DEV-calibrated B2 baseline, not a fitted RingpepCert model: p_contact is the isotonic "
    "calibration of k_label/5 (share of the 5 poses within {c_star_A:g} A). Scope: {engines}, "
    "{conditions}. p_contact is conditional on the pair being observable in an experimental "
    "structure. DEV out-of-fold hierarchical Brier {oof_brier:.4f} (95% CI "
    "{ci_low:.4f}-{ci_high:.4f}, {n_boot:,} group-bootstrap draws): the expected error of "
    "this fitting procedure on DEV groups left out of the fit. NOT evaluated on TEST. "
    "Labels PROVISIONAL (A5): reproducibility kappa {detail[provisional_pool_kappa]} on "
    "{detail[provisional_pool_eval_pdbs]} PDBs/{detail[provisional_pool_split_groups]} "
    "groups; strict pool {detail[strict_a2_kappa]} on {detail[strict_a2_eval_pdbs]} "
    "PDBs/{detail[strict_a2_split_groups]} groups (registered minimum "
    "{detail[registered_min_eval_pdbs]} PDBs)."
)

POPULATION_SENTENCE = (
    "Fit and evaluation rows: DEV candidate pairs of the 2026-12-06 gate run (some pose "
    "within 8 A) whose experimental label at 4.5 A is determinate, i.e. both residues "
    "observed in the reference structure and the A2 label not undetermined; their peptide "
    "rows include attached ligand/cap components, which the tool does not score."
)
P_CONTACT_MEANING = (
    "p_contact estimates the probability that the pair is within 4.5 A in the experimental "
    "structure given k_label, conditional on the pair being observed with a determinable "
    "label there; for a pair that would be unobserved or undetermined it is an extrapolation "
    "that these data cannot check."
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build the registered DEV B2 bundle.")
    parser.add_argument("--pairs", required=True, type=Path, help="R-04 pairs_DEV.csv")
    parser.add_argument("--split", required=True, type=Path, help="configs/split_v1.csv")
    parser.add_argument("--gate-report", required=True, type=Path, help="gate_report.json")
    parser.add_argument(
        "--population-audit",
        required=True,
        type=Path,
        help="population_audit.json of scripts/research/population_audit.py for these pairs",
    )
    parser.add_argument("--out", required=True, type=Path, help="folder for the bundle")
    parser.add_argument("--created", required=True, help="date stored in the bundle")
    parser.add_argument("--bundle-id", default=BUNDLE_ID)
    parser.add_argument("--overwrite", action="store_true")
    return parser


def _get(mapping: Mapping[str, object], *keys: str) -> object:
    value: object = mapping
    for key in keys:
        if not isinstance(value, Mapping) or key not in value:
            raise ValueError(f"gate report lacks {'.'.join(keys)}")
        value = value[key]
    return value


def _interval(values: object) -> str:
    if not (isinstance(values, list) and len(values) == 2):
        raise ValueError(f"expected a two-value interval, got {values!r}")
    return f"{values[0]}-{values[1]}"


def label_basis_detail(report: Mapping[str, object]) -> dict[str, str]:
    """A5 label-basis record from ``G5`` of the gate report: both denominators, both kappas."""
    pool = ("G5", "provisional_pool")
    strict = ("G5", "confirmed_only_A2_strict")
    return {
        "amendment": "A5",
        "amendment_file": AMENDMENT_FILE,
        "amendment_status": "confirmed 2026-12-11 (owner approved the draft as written)",
        "g5_status": str(_get(report, "G5", "status")),
        "g5_c_star_A": str(_get(report, "G5", "c_star")),
        "provisional_pool_eval_pdbs": str(_get(report, *pool, "eval_pdbs")),
        "provisional_pool_split_groups": str(_get(report, *pool, "split_groups")),
        "provisional_pool_comparisons": str(_get(report, *pool, "comparisons")),
        "provisional_pool_kappa": str(_get(report, *pool, "kappa")),
        "provisional_pool_kappa_ci95_selection_biased": _interval(
            _get(report, *pool, "ci95_selection_biased")
        ),
        "strict_a2_eval_pdbs": str(_get(report, *strict, "eval_pdbs")),
        "strict_a2_split_groups": str(_get(report, *strict, "split_groups")),
        "strict_a2_comparisons": str(_get(report, *strict, "comparisons")),
        "strict_a2_kappa": str(_get(report, *strict, "kappa")),
        "strict_a2_kappa_ci95_selection_biased": _interval(
            _get(report, *strict, "ci95_selection_biased")
        ),
        "registered_min_eval_pdbs": str(
            _get(report, "G5", "denominator_criterion", "registered_min_independent_complexes")
        ),
        "registered_kappa_threshold": str(_get(report, "G5", "registered_threshold")),
        "source": "results/20261206_gates/gate_report.json G5",
    }


def _dropped_cases(report: Mapping[str, object]) -> list[str]:
    dropped = _get(report, "G3", "dev_cases_dropped_no_b3")
    if not isinstance(dropped, list):
        raise ValueError("gate report G3.dev_cases_dropped_no_b3 is not a list")
    return [str(case) for case in dropped]


def registered_arguments(args: argparse.Namespace, report: Mapping[str, object]) -> list[str]:
    """The ``build_b2_bundle.py`` command line of the registered build."""
    arguments = [
        "--pairs", str(args.pairs), "--split", str(args.split), "--out", str(args.out),
        "--bundle-id", args.bundle_id, "--bundle-kind", "baseline_b2_dev",
        "--label-basis", "provisional", "--c-star-A", "4.5", "--created", args.created,
        "--engine", ENGINE, "--condition", CONDITION,
        "--folds", "gate-groupkfold", "--weighting", "none", "--n-splits", "5",
        "--n-boot", "10000", "--seed", "20261205",
        "--gate-report", str(args.gate_report), "--notice-template", NOTICE_TEMPLATE,
    ]  # fmt: skip
    for case in _dropped_cases(report):
        arguments += ["--exclude-case", case]
    for key, value in label_basis_detail(report).items():
        arguments += ["--label-basis-detail", f"{key}={value}"]
    if args.overwrite:
        arguments.append("--overwrite")
    return arguments


def _count(section: Mapping[str, object], key: str) -> int:
    value = section.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"population audit: {key!r} is not a count ({value!r})")
    return value


def population_training(
    audit: Mapping[str, object],
    *,
    audit_path: Path,
    pairs_sha256: str,
    audit_sha256: str,
    dropped: Sequence[str],
    table_counts: tuple[int, int],
) -> dict[str, str | int | float]:
    """The ``population_*`` and ``p_contact_meaning`` entries of ``training``.

    The audit must describe this build: its schema, the SHA-256 of the pairs table, the
    cases left out of the comparison set, and the rows and cases that remain
    (``table_counts``, counted from the table here) must agree, or ``ValueError``.
    """
    if audit.get("schema") != AUDIT_SCHEMA:
        raise ValueError(f"population audit: schema is {audit.get('schema')!r}, not {AUDIT_SCHEMA}")
    if audit.get("pairs_sha256") != pairs_sha256:
        raise ValueError(
            "population audit was computed on another pairs table "
            f"(SHA-256 {audit.get('pairs_sha256')!r}, this table {pairs_sha256})"
        )
    excluded = audit.get("comparison_set_excluded_cases")
    if not isinstance(excluded, list) or sorted(map(str, excluded)) != sorted(dropped):
        raise ValueError(
            f"population audit leaves out {excluded!r}, the gate's comparison set leaves out "
            f"{sorted(dropped)}"
        )
    section = audit.get("comparison_set")
    if not isinstance(section, Mapping):
        raise ValueError("population audit lacks comparison_set")
    n = _count(section, "cases")
    tool = _count(section, "tool_candidates")
    outside = _count(section, "tool_candidates_outside_fit")
    parts = {
        part: _count(section, f"outside_fit_{part}")
        for part in ("receptor_unobserved", "peptide_unobserved", "undetermined_label")
    }
    attached = _count(section, "fit_rows_attached_component")
    fit_rows = _count(section, "fit_rows")
    if (fit_rows, n) != tuple(table_counts):
        raise ValueError(
            f"population audit counts {fit_rows} rows in {n} cases, the table without the "
            f"left-out cases has {table_counts[0]} rows in {table_counts[1]} cases"
        )
    if outside > tool or sum(parts.values()) != outside or attached > fit_rows:
        raise ValueError("population audit: the counts of comparison_set do not add up")
    rate_shift = section.get("max_abs_rate_difference_without_attached_components")
    if not isinstance(rate_shift, float):
        raise ValueError("population audit lacks the per-level rate difference")
    return {
        "population": POPULATION_SENTENCE,
        "population_fit_rows_attached_component": attached,
        "population_fit_rows_attached_component_cases": _count(
            section, "cases_with_attached_component_rows"
        ),
        "population_fit_rate_max_abs_difference_without_attached_components": rate_shift,
        f"population_tool_candidates_{n}": tool,
        f"population_tool_candidates_outside_fit_{n}": outside,
        f"population_tool_candidates_outside_fit_{n}_receptor_unobserved": parts[
            "receptor_unobserved"
        ],
        f"population_tool_candidates_outside_fit_{n}_peptide_unobserved": parts[
            "peptide_unobserved"
        ],
        f"population_tool_candidates_outside_fit_{n}_undetermined_label": parts[
            "undetermined_label"
        ],
        "population_audit_file": audit_path.name,
        "population_audit_sha256": audit_sha256,
        "p_contact_meaning": P_CONTACT_MEANING,
    }


def table_counts(pairs: Path, dropped: Sequence[str]) -> tuple[int, int]:
    """Rows and cases of the pair table without the ``dropped`` cases (``PDB_CHAIN``)."""
    left_out = set(dropped)
    rows = 0
    cases: set[str] = set()
    with pairs.open("r", encoding="utf-8", newline="") as handle:
        for raw in csv.DictReader(handle):
            case = f"{raw['case_pdb'].strip().upper()}_{raw['case_chain'].strip()}"
            if case not in left_out:
                rows += 1
                cases.add(case)
    return rows, len(cases)


def _sha256(path: Path) -> str:
    from ringpepcert.io.hashing import sha256_file

    return sha256_file(path)


def provenance(argv: Sequence[str]) -> dict[str, str | list[str]]:
    """Build code digests, library versions and the command line of this run."""
    import numpy
    import pandas
    import sklearn

    import ringpepcert

    script = Path(__file__).resolve()
    try:
        cwd_is_root = Path.cwd().resolve() == ROOT
    except OSError:
        cwd_is_root = False
    return {
        "build_command": ["python", script.relative_to(ROOT).as_posix(), *argv],
        "build_working_directory": (
            "project root"
            if cwd_is_root
            else "not the project root (relative paths in build_command are relative to it)"
        ),
        "build_code_sha256": [f"{_sha256(ROOT / path)}  {path}" for path in BUILD_CODE],
        "build_python": platform.python_version(),
        "build_numpy": numpy.__version__,
        "build_scikit_learn": sklearn.__version__,
        "build_pandas": pandas.__version__,
        "build_ringpepcert": ringpepcert.__version__,
    }


def _builder() -> ModuleType:
    path = Path(__file__).resolve().parent / "build_b2_bundle.py"
    spec = importlib.util.spec_from_file_location("build_b2_bundle", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_report(path: Path, report: Mapping[str, object]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def main(argv: Sequence[str] | None = None) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    args = _parser().parse_args(given)
    report_path = args.out / REPORT_NAME
    try:
        if report_path.exists() and not args.overwrite:
            raise FileExistsError(f"{report_path} exists; pass --overwrite to replace it")
        report = json.loads(args.gate_report.read_text(encoding="utf-8"))
        arguments = registered_arguments(args, report)
        audit = json.loads(args.population_audit.read_text(encoding="utf-8"))
        population = population_training(
            audit,
            audit_path=args.population_audit,
            pairs_sha256=_sha256(args.pairs),
            audit_sha256=_sha256(args.population_audit),
            dropped=_dropped_cases(report),
            table_counts=table_counts(args.pairs, _dropped_cases(report)),
        )
        built = provenance(given)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, KeyError) as exc:
        print(f"input problem, nothing was written: {exc!s}", file=sys.stderr)
        return EXIT_INPUT
    builder = _builder()
    code, result = builder.execute(arguments, extra_training={**population, **built})
    if result is None:
        return int(code)
    clash = sorted({"population", "provenance"} & set(result))
    if clash:
        raise RuntimeError(f"the builder's report already has {clash}")
    full = {**result, "population": population, "provenance": built}
    _write_report(report_path, full)
    builder.print_report(full)
    return int(code)


if __name__ == "__main__":
    raise SystemExit(main())
