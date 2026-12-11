"""Build the B2 baseline as a model bundle: calibrated ``k_label / 5``.

B2 (amendment A4, docs/02_gates_statistics_v3.md section 4). For a candidate pair,
``k_label`` is the number of the five poses whose minimum heavy-atom distance is
``<= c_star_A``. The raw score is ``k_label / 5`` and the probability is the isotonic
calibration of that score against the experimental label.

The bundle holds one member whose calibrator is fitted on all rows given (docs/03_model_v3.md
section 5: the baseline frozen for later use is fitted on the whole of DEV). Out-of-fold
calibration (``calibration.oof_isotonic``) is how the baseline is *evaluated* on DEV; it is
not what the bundle stores. An out-of-fold score stored next to the calibrator (the
``dev_oof_*`` entries the script writes into ``training``) therefore describes the fitting
procedure on held-out groups, not the stored calibrator; see ``calibration``.

What the builder checks, and what it only records. It always checks that every case of the
table is marked DEV in the split table it is given, and it stops otherwise. Whether that
split table is the frozen one is a fact about a file, which the builder cannot see; the
caller passes the result of ``splits.check_split_file`` and the notice states that result
(digest registered, digest different, no registered digest), or says that nothing was
stated. The notice never says "DEV" in absolute terms.

The raw score takes six values, so the calibrator is the weighted positive rate of each
``k_label`` level, with adjacent levels pooled where the rates are not monotone. ``k / 5``
counts five poses of one prediction run that share a receptor template; it is not a
binomial proportion of five independent trials, and no interval is attached to it.

The caller states ``label_basis``; this module has no default for it.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from ..contracts import (
    Bundle,
    BundleKind,
    BundleMember,
    BundlePolicy,
    FeatureScorer,
    LabelBasis,
)
from ..names import C_STAR_A, N_POSES
from ..predict.bundle import BUNDLE_SUFFIX, SUMS_NAME, load_bundle
from .calibration import fit_isotonic, to_calibrator
from .metrics import CASE_COLS, check_labels, hierarchical_weights, hierarchy
from .splits import SplitFileCheck, SplitTable, case_id, filter_dev

B2_FEATURE = "k_label_frac"
# "none": no sample_weight, which is how the registered gate run fitted B2
# (scripts/gates/g3_headroom.py). "uniform" weights every row 1; scikit-learn substitutes
# exactly those weights when none are given, so it fits the same calibrator as "none" and
# is kept for the tables and tests that name it. "hierarchical": 1 / (S * m_g * n_i).
WEIGHTINGS = ("none", "uniform", "hierarchical")
# Columns that identify a pair inside its case; the tool's own tables carry them.
PAIR_COLS: tuple[str, ...] = ("peptide_residue_id", "receptor_residue_id")
C_STAR_COL = "c_star_A"
_MAX_LISTED = 10
# ``training`` keys that only the builder writes, from a ``splits.SplitFileCheck``.
_SPLIT_FILE_KEYS = ("split_file", "split_sha256", "split_frozen", "frozen_split_sha256")

TrainingValue = str | int | float | list[str]


def b2_raw_score(k_label: object) -> np.ndarray:
    """``k_label / 5`` as float64, the same expression ``geometry.features`` uses.

    Raises ``ValueError`` unless every value is an integer in ``0..5``.
    """
    try:
        k = np.asarray(k_label, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"k_label must be numeric: {exc}") from exc
    if k.ndim != 1 or k.size == 0:
        raise ValueError("k_label must be a non-empty one-dimensional column")
    if not np.isfinite(k).all() or (k != np.round(k)).any() or k.min() < 0 or k.max() > N_POSES:
        raise ValueError(f"k_label must be an integer between 0 and {N_POSES} on every row")
    return k.astype(np.int64) / N_POSES


def require_two_classes(y: np.ndarray) -> None:
    """Stop when the labels hold one class only.

    With every label equal to ``c`` the isotonic fit is the constant ``c``: ``p_contact``
    would be ``c`` for every pair whatever its ``k_label``, and any Brier score computed on
    the same labels is exactly 0 because ``p = y`` on every row. That zero shows nothing
    about calibration; it is what a label column filled by a failed join looks like.
    """
    values = np.unique(y)
    if values.size < 2:
        raise ValueError(
            f"the labelled rows hold one class only (y = {values[0]:g} on all {y.size} rows); "
            "no calibrator can be fitted. Check how the label column was built."
        )


def check_unique_pairs(pairs: pd.DataFrame) -> None:
    """Stop unless every (case, peptide residue, receptor residue) occurs on one row.

    A pair table has one row per candidate pair. A row that occurs ``r`` times (a join
    that multiplies rows, a table concatenated with part of itself) changes two things.

    The weights. A row of case ``i`` in group ``g`` has the weight ``1 / (S * m_g * n_i)``.
    The repeats raise ``n_i`` to ``n_i + r - 1``, so the case keeps its total weight
    ``1 / (S * m_g)`` but the repeated pair now holds the share ``r / (n_i + r - 1)`` of
    it instead of ``1 / n_i``, and every other pair of the case holds less. With uniform
    weights the pair simply counts ``r`` times.

    The fit. The isotonic calibrator is the weighted positive rate of each ``k_label``
    level (pooled where the rates are not monotone), so shifted weights give other rates.
    Example: group G1 has one case with the pairs (k=1, y=1) and (k=1, y=0), group G2 one
    case with the pair (k=1, y=0). Weights 1/4, 1/4, 1/2: the rate at k=1 is 1/4. With
    the first row present three times the weights are 1/8 (four rows) and 1/2: the rate
    is 3/8. The row count reported as ``n_pairs`` is wrong as well (5 instead of 3).

    Ids are compared as text without surrounding white space. A missing or empty id is
    refused, because such rows cannot be told apart.
    """
    needed = [*CASE_COLS, *PAIR_COLS]
    missing = [c for c in needed if c not in pairs.columns]
    if missing:
        raise ValueError(
            f"pairs table lacks column(s) {missing}; the pair ids are needed to verify that "
            "the table has one row per candidate pair"
        )
    keys = pd.DataFrame(index=pairs.index)
    for column in needed:
        if pairs[column].isna().any():
            raise ValueError(f"missing value in column {column!r}")
        keys[column] = [str(v).strip() for v in pairs[column].tolist()]
        if column in PAIR_COLS and (keys[column] == "").any():
            raise ValueError(f"empty id in column {column!r}")
    repeated = keys.duplicated(needed, keep=False).to_numpy()
    if repeated.any():
        cases = sorted({case_id((p, c)) for p, c in keys.loc[repeated, list(CASE_COLS)].to_numpy()})
        shown = ", ".join(cases[:_MAX_LISTED]) + (" ..." if len(cases) > _MAX_LISTED else "")
        raise ValueError(
            f"{int(repeated.sum())} row(s) repeat a (case, peptide residue, receptor residue) "
            f"key in {len(cases)} case(s): {shown}. A pair table has one row per candidate "
            "pair; repeated rows change the weights, the calibrator and the row counts."
        )


def table_c_star_source(pairs: pd.DataFrame, c_star_A: float) -> str:
    """Check the table's own ``c_star_A`` column against ``c_star_A``; say what was checked.

    ``k_label`` and ``y`` are both defined by the cutoff, and at inference ``k_label`` is
    counted at the bundle's ``c_star_A``; a calibrator learned from counts at another
    cutoff would be applied to a different quantity. The tool's own tables carry the
    cutoff in a ``c_star_A`` column. If the column is present it must hold one finite value
    equal to ``c_star_A`` (``ValueError`` otherwise) and the result is ``"table column"``.
    If it is absent nothing can be checked and the result is ``"flag only"``: the cutoff
    of the table is then the caller's statement.
    """
    if C_STAR_COL not in pairs.columns:
        return "flag only"
    try:
        values = np.unique(np.asarray(pairs[C_STAR_COL].to_numpy(), dtype=np.float64))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"column {C_STAR_COL!r} must be numeric: {exc}") from exc
    if values.size != 1 or not np.isfinite(values).all():
        raise ValueError(
            f"column {C_STAR_COL!r} must hold one finite value on every row, found "
            f"{values[:_MAX_LISTED].tolist()}"
        )
    if not math.isclose(float(values[0]), c_star_A, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError(
            f"the table was computed at c_star_A = {float(values[0]):g} (column {C_STAR_COL!r}) "
            f"but c_star_A = {c_star_A:g} was stated"
        )
    return "table column"


def _split_sentence(check: SplitFileCheck | None) -> str:
    if check is None:
        return "Which file that table came from was not stated to the builder."
    file = f"That table was read from {check.file_name} (SHA-256 {check.sha256[:12]}...)"
    if check.frozen:
        return f"{file}, which has the digest registered in the project's freeze files."
    if check.frozen_sha256 is None:
        return f"{file}; no registered digest was available to compare it with."
    return (
        f"{file}, which is NOT the frozen split file (registered SHA-256 "
        f"{check.frozen_sha256[:12]}...), so DEV here means what that file says."
    )


def _default_notice(
    bundle_kind: str,
    label_basis: str,
    c_star_A: float,
    n_pairs: int,
    n_cases: int,
    n_groups: int,
    split_check: SplitFileCheck | None,
) -> str:
    # Each sentence states a check that ran, and who ran it. "DEV" is claimed relative to
    # the split table the builder was given, never in absolute terms.
    return (
        f"Baseline bundle B2 ({bundle_kind}): p_contact is the isotonic-calibrated fraction of "
        f"the five poses in which the residue pair is within {c_star_A:g} A (k_label/5). The "
        f"calibrator was fitted on {n_pairs} labelled candidate pairs ({n_cases} cases, "
        f"{n_groups} groups); the builder checked that every case is marked DEV in the split "
        f"table it was given. {_split_sentence(split_check)} It is a baseline, not a fitted "
        "RingpepCert model, and it has not been evaluated on the held-out TEST split. "
        f"Label basis: {label_basis}."
    )


def build_b2_bundle(
    pairs: pd.DataFrame,
    *,
    bundle_id: str,
    label_basis: LabelBasis,
    label_basis_detail: Mapping[str, str | int | float],
    engines: Sequence[str],
    conditions: Sequence[str],
    c_star_A: float,
    created: str,
    training: Mapping[str, TrainingValue],
    bundle_kind: BundleKind = "baseline_b2_dev",
    weighting: str = "none",
    notice: str | None = None,
    split_table: SplitTable,
    split_check: SplitFileCheck | None = None,
) -> Bundle:
    """Fit the B2 calibrator on ``pairs`` and return it as a ``contracts.Bundle``.

    ``pairs`` has one row per labelled candidate pair with the columns ``case_pdb``,
    ``case_chain``, ``peptide_residue_id``, ``receptor_residue_id``, ``k_label`` (integer
    0..5, computed at ``c_star_A``) and ``y`` (0 or 1, the experimental contact at
    ``c_star_A``). A ``c_star_A`` column, if present, must agree with the argument.

    The DEV guard is not optional. ``split_table`` is required and every case of ``pairs``
    must be a DEV case of it (``splits.filter_dev``; ``SplitViolation`` otherwise, nothing
    is dropped). ``group_id`` is taken from the split table; a ``group_id`` column that
    disagrees with it is refused. ``split_check`` is what ``splits.check_split_file``
    found about the file the table was read from; it only changes what is written down.
    The builder cannot verify that ``split_table`` and ``split_check`` describe the same
    file: pass the two that belong together (the script reads both from ``--split``).

    Refused with ``ValueError``: a ``c_star_A`` other than ``names.C_STAR_A`` (the cutoff
    is fixed by the preregistration and a bundle with another value cannot be loaded), a
    repeated pair row (``check_unique_pairs``), labels of one class only
    (``require_two_classes``).

    ``weighting="none"`` (the default) fits without sample weights, as the registered
    gate run fitted B2 (``scripts/gates/g3_headroom.py``): the shipped B2 is the baseline
    that P3/P4 compare against, so it is fitted by the registered procedure.
    ``"uniform"`` weights every row 1, which scikit-learn treats exactly as no weights.
    ``"hierarchical"`` fits with the weights ``1 / (S * m_g * n_i)`` of the registered
    Brier score, so each group counts equally (docs/02_gates_statistics_v3.md section 5,
    the setting for the P3 model's calibrator, not for B2). The choice is recorded in
    ``training``.

    ``training`` is caller-supplied provenance (input hashes, exclusions, evaluation).
    The keys this function writes itself must not be in it: ``raw_score``,
    ``calibration``, ``weighting``, ``n_pairs``, ``n_positive_pairs``, ``n_cases``,
    ``n_groups``, ``split`` (always ``"DEV"``: the check that ran here), ``c_star_A_source``
    and, from ``split_check``, ``split_file``, ``split_sha256``, ``split_frozen``
    (``"yes"``, ``"no"`` or ``"not stated"``) and ``frozen_split_sha256``.

    A ``notice`` given by the caller replaces the default text, and with it the sentences
    on what was checked; the ``training`` entries above are written either way.
    """
    if weighting not in WEIGHTINGS:
        raise ValueError(f"weighting must be one of {WEIGHTINGS}")
    if c_star_A != C_STAR_A:
        raise ValueError(
            f"c_star_A is fixed at {C_STAR_A:g} A by the preregistration; {c_star_A!r} was given"
        )
    needed = [*CASE_COLS, *PAIR_COLS, "k_label", "y"]
    missing = [c for c in needed if c not in pairs.columns]
    if missing:
        raise ValueError(f"pairs table lacks column(s) {missing}")
    pairs = filter_dev(pairs, split_table)  # raises SplitViolation; never drops a row
    c_star_source = table_c_star_source(pairs, c_star_A)
    check_unique_pairs(pairs)

    score = b2_raw_score(pairs["k_label"].to_numpy())
    y = check_labels(pairs["y"].to_numpy())
    require_two_classes(y)
    shape = hierarchy(pairs)
    weight = hierarchical_weights(pairs) if weighting == "hierarchical" else None
    calibrator = to_calibrator(fit_isotonic(score, y, weight))

    computed: dict[str, TrainingValue] = {
        "raw_score": f"k_label / {N_POSES}",
        "calibration": "isotonic, out_of_bounds=clip, y_min=0, y_max=1, fitted on all rows given",
        "weighting": weighting,
        "n_pairs": int(score.size),
        "n_positive_pairs": int(y.sum()),
        "n_cases": shape.n_cases,
        "n_groups": shape.n_groups,
        "split": "DEV",
        "c_star_A_source": c_star_source,
        "split_frozen": "not stated",
    }
    if split_check is not None:
        computed["split_file"] = split_check.file_name
        computed["split_sha256"] = split_check.sha256
        computed["split_frozen"] = "yes" if split_check.frozen else "no"
        if split_check.frozen_sha256 is not None:
            computed["frozen_split_sha256"] = split_check.frozen_sha256
    # The split-file keys are reserved even when no split_check was given: otherwise a
    # caller could write "split_sha256" by hand next to the builder's own statements.
    clash = sorted((set(computed) | set(_SPLIT_FILE_KEYS)) & set(training))
    if clash:
        raise ValueError(f"training must not set the computed key(s) {clash}")

    return Bundle(
        bundle_id=bundle_id,
        bundle_kind=bundle_kind,
        label_basis=label_basis,
        label_basis_detail=dict(label_basis_detail),
        notice=notice
        or _default_notice(
            bundle_kind,
            label_basis,
            c_star_A,
            int(score.size),
            shape.n_cases,
            shape.n_groups,
            split_check,
        ),
        engines=list(engines),
        conditions=list(conditions),
        c_star_A=c_star_A,
        features=[B2_FEATURE],
        required_inputs=["poses"],
        members=[BundleMember(scorer=FeatureScorer(feature=B2_FEATURE), calibrator=calibrator)],
        policy=BundlePolicy(),
        training={**dict(training), **computed},
        created=created,
    )


def _write_text_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def write_bundle(bundle: Bundle, out_dir: Path | str, *, overwrite: bool = False) -> Path:
    """Write ``<bundle_id>.bundle.json`` and register its digest in ``SHA256SUMS``.

    The JSON is UTF-8 with ``\\n`` newlines. The ``SHA256SUMS`` line has the form
    ``<sha256 hex>  <file name>``, which is what ``predict.bundle.load_bundle`` checks;
    lines of other files in the folder are kept. An existing bundle file is not replaced
    unless ``overwrite`` is true, because a registered bundle is not edited in place. The
    written file is read back through ``load_bundle`` before the path is returned.
    """
    folder = Path(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    name = bundle.bundle_id + BUNDLE_SUFFIX
    path = folder / name
    if path.exists() and not overwrite:
        raise FileExistsError(f"{path} exists; choose a new bundle_id or pass overwrite=True")

    text = json.dumps(bundle.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()

    sums = folder / SUMS_NAME
    lines = sums.read_text(encoding="utf-8").splitlines() if sums.is_file() else []
    kept = [
        line
        for line in lines
        if line.strip() and not (len(line.split()) == 2 and line.split()[1].lstrip("*") == name)
    ]
    kept.append(f"{digest}  {name}")

    _write_text_atomic(path, text)
    _write_text_atomic(sums, "\n".join(kept) + "\n")

    loaded, loaded_digest = load_bundle(path)
    if loaded != bundle or loaded_digest != digest:
        raise RuntimeError(f"{path} does not read back as the bundle that was written")
    return path
