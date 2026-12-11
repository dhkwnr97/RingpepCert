"""Evaluation metrics of the research path: Brier scores and their group bootstrap.

Definitions are taken from docs/02_gates_statistics_v3.md section 5 and
``configs/gonogo.yaml`` (``brier: hierarchical_mean_pair_then_complex_then_group``,
``bootstrap: {unit: split_group, n: 10000, ci: 0.95}``).

Units. A *pair* is one candidate (peptide residue, receptor residue) of a case with a
determinable experimental label. A *case* is one complex ``(pdb, chain)``. A *group* is a
split group (source papers merged at 30 % receptor identity). Pairs of one case share
five poses and cases of one group share a receptor family, so neither is independent;
the group is the only unit treated as independent, both in the average and in the
bootstrap.

Hierarchical mean. For a per-pair value ``v`` (a squared error, or the label itself),
with ``n_i`` pairs in case ``i``, ``m_g`` cases in group ``g`` and ``S`` groups::

    H(v) = 1/S * sum_g  1/m_g * sum_{i in g}  1/n_i * sum_{j in i} v_ij

which is the weighted mean ``sum_ij w_ij v_ij`` with ``w_ij = 1 / (S * m_g * n_i)``; the
weights sum to one. A unit only exists if it has at least one row: a case without any
determinable candidate pair has no defined score and is absent from the table, so the
caller reports the number of such cases next to the score.

All functions refuse missing values instead of skipping them. A missing prediction on a
row that has a label means the common mask was not applied, and skipping it would change
the scored population without notice.

Identifiers. ``S``, ``m_g`` and ``n_i`` are counts of *distinct ids*, so the score is only
defined once "the same id" is. Two spellings of one unit (group ``1`` and ``"1"``, case
``9aaa`` and ``9AAA``) would be counted as two units and change all three counts without
any error. ``hierarchy`` therefore refuses a key column that mixes kinds of values and a
table in which two distinct ids have the same normalised spelling (``distinct_ids``); it
does not repair them, because the caller's other columns and fold assignments would still
use the unrepaired ids. ``splits.filter_dev`` returns a table that passes.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .splits import case_key, group_key

GROUP_COL = "group_id"
CASE_COLS: tuple[str, ...] = ("case_pdb", "case_chain")


# --------------------------------------------------------------------------- inputs


def _vector(values: object, name: str) -> np.ndarray:
    try:
        out = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be numeric: {exc}") from exc
    if out.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional")
    if not np.isfinite(out).all():
        raise ValueError(f"{name} holds NaN or infinite values")
    return out


def check_probabilities(p: object, name: str = "p") -> np.ndarray:
    out = _vector(p, name)
    if out.size and (out.min() < 0.0 or out.max() > 1.0):
        raise ValueError(f"{name} must lie in [0, 1]")
    return out


def check_labels(y: object, name: str = "y") -> np.ndarray:
    out = _vector(y, name)
    if not np.isin(out, (0.0, 1.0)).all():
        raise ValueError(f"{name} must be 0 or 1 (drop undeterminable pairs before scoring)")
    return out


def _p_y(p: object, y: object) -> tuple[np.ndarray, np.ndarray]:
    p_arr, y_arr = check_probabilities(p), check_labels(y)
    if p_arr.shape != y_arr.shape:
        raise ValueError("p and y must have the same length")
    if p_arr.size == 0:
        raise ValueError("the score of an empty set is undefined")
    return p_arr, y_arr


# --------------------------------------------------------------------------- identifiers


def _id_kind(value: object) -> str:
    if isinstance(value, str):
        return "text"
    if isinstance(value, bool | np.bool_):
        return "boolean"
    if isinstance(value, int | np.integer):
        return "integer"
    if isinstance(value, float | np.floating):
        return "float"
    return type(value).__name__


def distinct_ids(
    values: object, name: str, *, canonical: Callable[[object], Hashable] | None = None
) -> list[object]:
    """The distinct ids of one column, after the checks that make "distinct" meaningful.

    Counting units is counting distinct ids, and Python compares ids by value and type:
    ``1 == 1.0`` but ``1 != "1"`` and ``"9aaa" != "9AAA"``. Three things are refused with
    ``ValueError`` because each would change the number of units without notice:

    * a missing id;
    * a column that holds more than one kind of value (text, integer, float, ...), which
      is what a concatenation of a CSV table and a parquet table produces;
    * with ``canonical`` given, two distinct ids with the same canonical form (for
      example ``"1"`` and ``" 1"`` under ``splits.group_key``).

    Ids that are text in every row and differ in more than spelling (``"1"`` and
    ``"1.0"``) cannot be recognised as one unit and stay two. The order of the result is
    the order of first appearance.
    """
    column = pd.Series(values)
    if column.isna().any():
        raise ValueError(f"missing {name}")
    labels = column.drop_duplicates().tolist()
    kinds = sorted({_id_kind(v) for v in labels})
    if len(kinds) > 1:
        raise ValueError(
            f"{name} mixes {' and '.join(kinds)} values; ids of different kinds never compare "
            "equal, so one unit would be counted several times. Convert the column to one "
            "kind (splits.filter_dev does this for the case and group columns)."
        )
    if canonical is not None:
        first: dict[Hashable, object] = {}
        for label in labels:
            seen = first.setdefault(canonical(label), label)
            if seen is not label:  # labels are distinct, so this is a second spelling
                raise ValueError(
                    f"{name}: {seen!r} and {label!r} are two spellings of one id; they would "
                    "be counted as two units. Normalise the column first "
                    "(splits.filter_dev does this for the case and group columns)."
                )
    return labels


def _canonical_case(values: object) -> tuple[str, ...]:
    # With the two default case columns this is the rule of the split file (PDB id
    # upper-cased, chain id case-sensitive). For any other key only white space is ignored.
    parts = tuple(values)  # type: ignore[arg-type]
    if len(parts) == 2:
        return case_key(parts[0], parts[1])
    return tuple(str(v).strip() for v in parts)


# --------------------------------------------------------------------------- Brier


def brier(p: object, y: object) -> float:
    """Pooled Brier score ``mean((p - y)^2)`` over the given pairs.

    Every pair has the same weight, so a case with many candidate pairs dominates. Use it
    inside one case or as a diagnostic; the registered score is ``hierarchical_brier``.
    """
    p_arr, y_arr = _p_y(p, y)
    return float(np.mean((p_arr - y_arr) ** 2))


@dataclass(frozen=True)
class Hierarchy:
    """Row -> case -> group membership of a pair-level table, as integer codes."""

    case_of_row: np.ndarray  # (n_rows,)
    group_of_case: np.ndarray  # (n_cases,)
    pairs_per_case: np.ndarray  # (n_cases,)  n_i >= 1
    cases_per_group: np.ndarray  # (n_groups,) m_g >= 1
    group_labels: tuple[object, ...]  # (n_groups,) sorted

    @property
    def n_rows(self) -> int:
        return int(self.case_of_row.size)

    @property
    def n_cases(self) -> int:
        return int(self.group_of_case.size)

    @property
    def n_groups(self) -> int:
        return int(self.cases_per_group.size)


def hierarchy(
    df: pd.DataFrame, *, group_col: str = GROUP_COL, case_cols: Sequence[str] = CASE_COLS
) -> Hierarchy:
    """Read the group/case structure of a pair-level table.

    Raises ``ValueError`` for an empty table, a missing key, or a case that appears under
    more than one group (the case would then be counted in two independent units).

    Also raises when a key column mixes kinds of values or holds two spellings of one id
    (see ``distinct_ids``): group ids are compared under ``splits.group_key`` and, for the
    default case columns, case keys under ``splits.case_key``. Example of what is
    prevented, on the seven-row table of the tests (hierarchical Brier 0.21875 with three
    cases): writing one row of case ``9AAA`` as ``9aaa`` makes it a fourth case, group G1
    becomes the mean of three case means (0, 1, 0.25) instead of two (0.5, 0.25), and the
    score becomes (1.25 / 3 + 0.0625) / 2 = 0.23958 without any error.
    """
    columns = [group_col, *case_cols]
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"table lacks column(s) {missing}")
    if len(df) == 0:
        raise ValueError("the table has no rows; a hierarchical mean is undefined")
    if df[columns].isna().to_numpy().any():
        raise ValueError(f"missing value in {columns}")
    distinct_ids(df[group_col], f"column {group_col!r}", canonical=group_key)
    for column in case_cols:
        distinct_ids(df[column], f"column {column!r}")
    case_rows = df[list(case_cols)].drop_duplicates().itertuples(index=False, name=None)
    distinct_ids(list(case_rows), f"case key {tuple(case_cols)}", canonical=_canonical_case)

    group_of_row, labels = pd.factorize(df[group_col], sort=True)
    case_of_row = df.groupby(list(case_cols), sort=True).ngroup().to_numpy()
    n_cases = int(case_of_row.max()) + 1
    group_of_case = np.full(n_cases, -1, dtype=np.int64)
    group_of_case[case_of_row] = group_of_row
    if (group_of_case[case_of_row] != group_of_row).any():
        raise ValueError("a case appears under more than one group")
    return Hierarchy(
        case_of_row=case_of_row.astype(np.int64),
        group_of_case=group_of_case,
        pairs_per_case=np.bincount(case_of_row, minlength=n_cases),
        cases_per_group=np.bincount(group_of_case, minlength=len(labels)),
        group_labels=tuple(labels.tolist()),
    )


def group_means(values: np.ndarray, h: Hierarchy) -> np.ndarray:
    """Per-group value: pairs averaged within a case, then cases averaged within the group."""
    values = np.asarray(values, dtype=np.float64)
    if values.shape != (h.n_rows,):
        raise ValueError("values must have one entry per row")
    case_mean = np.bincount(h.case_of_row, weights=values, minlength=h.n_cases) / h.pairs_per_case
    group_sum = np.bincount(h.group_of_case, weights=case_mean, minlength=h.n_groups)
    return group_sum / h.cases_per_group


def hierarchical_weights(
    df: pd.DataFrame, *, group_col: str = GROUP_COL, case_cols: Sequence[str] = CASE_COLS
) -> np.ndarray:
    """Per-row weight ``1 / (S * m_g * n_i)``; the weights sum to one.

    ``sum(w * v)`` equals the hierarchical mean of ``v``. The same weights are used when a
    calibrator is fitted, so that the fitted and the evaluated distributions agree
    (docs/02_gates_statistics_v3.md section 5).
    """
    h = hierarchy(df, group_col=group_col, case_cols=case_cols)
    per_case = 1.0 / (h.n_groups * h.cases_per_group[h.group_of_case] * h.pairs_per_case)
    return per_case[h.case_of_row]


def hierarchical_brier(
    df: pd.DataFrame,
    *,
    p_col: str = "p",
    y_col: str = "y",
    group_col: str = GROUP_COL,
    case_cols: Sequence[str] = CASE_COLS,
) -> float:
    """Registered Brier score: squared error averaged pair -> case -> group.

    ``B = 1/S sum_g 1/m_g sum_{i in g} 1/n_i sum_j (p_ij - y_ij)^2``. Each group counts
    once whatever its number of cases or pairs. With the hierarchical base rate ``pi``
    (same weights), the constant prediction ``p = pi`` scores exactly ``pi * (1 - pi)``,
    because ``y^2 = y`` and the weights sum to one.
    """
    h = hierarchy(df, group_col=group_col, case_cols=case_cols)
    p, y = _p_y(df[p_col].to_numpy(), df[y_col].to_numpy())
    return float(group_means((p - y) ** 2, h).mean())


def hierarchical_base_rate(
    df: pd.DataFrame,
    *,
    y_col: str = "y",
    group_col: str = GROUP_COL,
    case_cols: Sequence[str] = CASE_COLS,
) -> float:
    """Positive rate ``pi`` with the weights of ``hierarchical_brier``.

    This is not the share of positive rows in the table; the two differ whenever cases or
    groups differ in size, and they must not be mixed.
    """
    h = hierarchy(df, group_col=group_col, case_cols=case_cols)
    y = check_labels(df[y_col].to_numpy())
    return float(group_means(y, h).mean())


# --------------------------------------------------------------------------- bootstrap


@dataclass(frozen=True)
class ScoreInterval:
    score: float
    ci: tuple[float, float]
    n_groups: int
    n_boot: int
    seed: int
    level: float


@dataclass(frozen=True)
class PairedBootstrap:
    """Result of ``paired_group_bootstrap``. ``diff`` is ``score_a - score_b``."""

    score_a: float
    score_b: float
    diff: float
    diff_ci: tuple[float, float]
    score_a_ci: tuple[float, float]
    score_b_ci: tuple[float, float]
    half_width: float  # half the width of diff_ci
    n_groups: int
    n_boot: int
    seed: int
    level: float


def _resample_group_means(
    per_group: np.ndarray, *, n_boot: int, seed: int, level: float
) -> np.ndarray:
    """Percentile interval of the mean over groups, groups drawn with replacement.

    ``per_group`` has shape ``(S, k)``: ``k`` statistics per group. All ``k`` columns use
    the same draws, which is what makes a comparison paired. Returns ``(k, 2)``.
    """
    n_groups = per_group.shape[0]
    if n_groups < 2:
        raise ValueError(
            "a group bootstrap needs at least 2 groups; with one group every resample is "
            "identical and the interval would have zero width without showing certainty"
        )
    if n_boot < 1:
        raise ValueError("n_boot must be positive")
    if not 0.0 < level < 1.0:
        raise ValueError("level must lie strictly between 0 and 1")
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, n_groups, size=(n_boot, n_groups))
    replicates = per_group[draws].mean(axis=1)  # (n_boot, k)
    tail = (1.0 - level) / 2.0
    return np.quantile(replicates, [tail, 1.0 - tail], axis=0).T


def paired_group_bootstrap(
    df: pd.DataFrame,
    p_a: str,
    p_b: str,
    *,
    n_boot: int = 10000,
    seed: int,
    level: float = 0.95,
    y_col: str = "y",
    group_col: str = GROUP_COL,
    case_cols: Sequence[str] = CASE_COLS,
) -> PairedBootstrap:
    """Difference of two hierarchical Brier scores with a paired group bootstrap.

    ``p_a`` and ``p_b`` are columns of ``df`` holding two predictions for the same rows
    (same pair mask, same groups). The reported difference is ``B_a - B_b``; for the
    registered comparison put the baseline B2 in ``p_a`` and the model in ``p_b``, so that
    a positive value means the model has the lower Brier score.

    Derivation. ``B = mean_g L_g`` where ``L_g`` is the group's loss (pairs averaged in
    each case, cases averaged in the group). One replicate draws ``S`` groups with
    replacement and recomputes the score with the same weighting rule; a group drawn
    twice counts as two groups, so the replicate is ``mean_{g*} L_g*``. Both predictions
    are evaluated on the same draw, hence ``diff* = mean_{g*} (L^a_g* - L^b_g*)``. The
    per-group losses are computed once and only group indices are resampled. The interval
    is the percentile interval of the replicates.

    What it shows: the spread of the score difference over resampled sets of groups, with
    the predictions held fixed. It does not include the variability of refitting a model
    or a calibrator, and with a few dozen groups a percentile interval can be too narrow.
    Pairs, cases and poses are never resampled on their own. Several training seeds are
    not handled here: average the per-group loss differences over seeds first, then
    resample groups.

    Edge cases: identical predictions give ``diff == 0`` and a zero-width interval; fewer
    than two groups raise ``ValueError``.
    """
    h = hierarchy(df, group_col=group_col, case_cols=case_cols)
    y = check_labels(df[y_col].to_numpy())
    pa, _ = _p_y(df[p_a].to_numpy(), y)
    pb, _ = _p_y(df[p_b].to_numpy(), y)
    loss_a = group_means((pa - y) ** 2, h)
    loss_b = group_means((pb - y) ** 2, h)
    delta = loss_a - loss_b
    ci = _resample_group_means(
        np.column_stack([delta, loss_a, loss_b]), n_boot=n_boot, seed=seed, level=level
    )
    return PairedBootstrap(
        score_a=float(loss_a.mean()),
        score_b=float(loss_b.mean()),
        diff=float(delta.mean()),
        diff_ci=(float(ci[0, 0]), float(ci[0, 1])),
        score_a_ci=(float(ci[1, 0]), float(ci[1, 1])),
        score_b_ci=(float(ci[2, 0]), float(ci[2, 1])),
        half_width=float((ci[0, 1] - ci[0, 0]) / 2.0),
        n_groups=h.n_groups,
        n_boot=n_boot,
        seed=seed,
        level=level,
    )


def group_bootstrap(
    df: pd.DataFrame,
    p: str,
    *,
    n_boot: int = 10000,
    seed: int,
    level: float = 0.95,
    y_col: str = "y",
    group_col: str = GROUP_COL,
    case_cols: Sequence[str] = CASE_COLS,
) -> ScoreInterval:
    """Hierarchical Brier score of one prediction with its group-bootstrap interval.

    Uses the same draws as ``paired_group_bootstrap`` for the same seed and table.
    """
    h = hierarchy(df, group_col=group_col, case_cols=case_cols)
    pred, y = _p_y(df[p].to_numpy(), df[y_col].to_numpy())
    loss = group_means((pred - y) ** 2, h)
    ci = _resample_group_means(loss[:, None], n_boot=n_boot, seed=seed, level=level)
    return ScoreInterval(
        score=float(loss.mean()),
        ci=(float(ci[0, 0]), float(ci[0, 1])),
        n_groups=h.n_groups,
        n_boot=n_boot,
        seed=seed,
        level=level,
    )


# --------------------------------------------------------------------------- reliability


def reliability_table(
    p: object,
    y: object,
    bins: int | Sequence[float] = 10,
    *,
    sample_weight: object | None = None,
) -> pd.DataFrame:
    """Binned comparison of predicted probability and observed frequency.

    ``bins`` is a number of equal-width bins on [0, 1] or an increasing list of edges that
    covers every prediction. Bin ``b`` is ``[edge_b, edge_{b+1})``; the last bin also
    contains its upper edge. Columns: ``bin_low, bin_high, n, weight, mean_p, frac_pos``.
    ``n`` is the row count; ``mean_p`` and ``frac_pos`` are weighted means (equal weights
    by default; pass ``hierarchical_weights`` to match the registered score). An empty bin
    has ``n = 0`` and NaN means.

    Edges of ``bins = B`` equal-width bins. Edge ``j`` is the float ``j / B``, one
    correctly rounded division, computed as ``numpy.arange(B + 1) / B``. The edges are
    strictly increasing from exactly 0.0 to exactly 1.0, and a prediction ``p`` belongs to
    the bin with the largest edge ``<= p`` (the last bin for ``p = 1``), so every
    prediction, including one that lies on an edge, has exactly one bin. A prediction that
    was itself computed as ``j / B`` (the raw B2 score ``k_label / 5`` with ``B = 5``, and
    with ``B = 10`` because ``k / 5`` and ``2k / 10`` are the same real number and hence
    the same float) is bit-for-bit equal to its edge and falls in the bin whose lower edge
    it is.

    ``numpy.linspace(0, 1, B + 1)`` must not be used for the edges: it computes
    ``j * (1 / B)``, two rounded operations. For ``B = 5`` that gives
    ``3 * 0.2 = 0.6000000000000001``, one unit in the last place above the float
    ``0.6 = 3 / 5``, so the score of ``k_label = 3`` was smaller than "its" edge and was
    counted in ``[0.4, 0.6)``; for ``B = 10`` the same happened to 0.3, 0.6 and 0.7. A
    prediction that reaches an edge value by another computation (``0.1 + 0.2``) is binned
    by the float it actually is.

    The table is a diagnostic. Rows are dependent within a case and a group, so the bin
    counts are not independent sample sizes and no binomial interval is attached.
    """
    p_arr, y_arr = _p_y(p, y)
    if sample_weight is None:
        weight = np.ones_like(p_arr)
    else:
        weight = _vector(sample_weight, "sample_weight")
        if weight.shape != p_arr.shape or (weight < 0).any():
            raise ValueError("sample_weight must be non-negative with one entry per row")

    if isinstance(bins, int):
        if bins < 1:
            raise ValueError("bins must be at least 1")
        edges = np.arange(bins + 1) / bins  # the float j / B; linspace gives j * (1 / B)
    else:
        edges = _vector(bins, "bins")
        if edges.size < 2 or (np.diff(edges) <= 0).any():
            raise ValueError("bin edges must be strictly increasing")
        if p_arr.min() < edges[0] or p_arr.max() > edges[-1]:
            raise ValueError("bin edges do not cover every prediction")
    n_bins = edges.size - 1
    index = np.clip(np.searchsorted(edges, p_arr, side="right") - 1, 0, n_bins - 1)

    count = np.bincount(index, minlength=n_bins)
    w_sum = np.bincount(index, weights=weight, minlength=n_bins)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_p = np.bincount(index, weights=weight * p_arr, minlength=n_bins) / w_sum
        frac_pos = np.bincount(index, weights=weight * y_arr, minlength=n_bins) / w_sum
    return pd.DataFrame(
        {
            "bin_low": edges[:-1],
            "bin_high": edges[1:],
            "n": count,
            "weight": w_sum,
            "mean_p": mean_p,
            "frac_pos": frac_pos,
        }
    )
