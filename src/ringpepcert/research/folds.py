"""Reproducible group allocations. Only the archived comparison set determines the outer folds."""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..io.hashing import sha256_file
from ..names import C_STAR_A, N_POSES
from .calibration import gate_group_kfold, group_folds, oof_isotonic
from .metrics import brier, hierarchical_brier, hierarchical_weights
from .splits import (
    DEV,
    SplitTable,
    check_split_file,
    frozen_split_digest,
    load_split,
    read_dev_table,
)


@dataclass(frozen=True, order=True)
class FoldRow:
    scope: str
    seed: int | None
    outer_fold: int | None
    group_id: str
    fold: int


def outer_folds_from_groupkfold(rows_per_group: Mapping[str, int], n: int = 5) -> dict[str, int]:
    """Cross-check the library allocation with independent integer bin packing."""
    if (
        n < 2
        or len(rows_per_group) < n
        or any(type(k) is not int or k < 1 for k in rows_per_group.values())
    ):
        raise ValueError("Insufficient groups or invalid group sizes")
    if len({int(g) for g in rows_per_group}) != len(rows_per_group):
        raise ValueError("Multiple spellings of one integer group")
    groups = [g for g, size in rows_per_group.items() for _ in range(size)]
    observed = gate_group_kfold(groups, n_splits=n)
    totals = [0] * n
    expected = {}
    for g in sorted(rows_per_group, key=lambda g: (rows_per_group[g], int(g)), reverse=True):
        f = totals.index(min(totals))
        expected[g] = f
        totals[f] += rows_per_group[g]
    if observed != expected:
        raise ValueError("GroupKFold differs from the independent allocation")
    return expected


def inner_folds(groups: Iterable[str], seed: int, n: int = 5) -> dict[str, int]:
    return group_folds(list(groups), n_splits=n, seed=seed)


def make_manifest(
    outer: Mapping[str, int], seeds: Sequence[int], n_inner: int = 5
) -> list[FoldRow]:
    rows = [FoldRow("outer", None, f, g, f) for g, f in outer.items()]
    for seed in seeds:
        for f in sorted(set(outer.values())):
            training = [g for g, k in outer.items() if k != f]
            assignments = inner_folds(training, seed, n_inner)
            rows.extend(FoldRow("inner", seed, f, g, k) for g, k in assignments.items())
        final = inner_folds(outer, seed, n_inner)
        rows.extend(FoldRow("final", seed, None, g, k) for g, k in final.items())
    return sorted(rows)


def validate_fold_manifest(
    manifest: Sequence[FoldRow],
    split_table: SplitTable,
    *,
    seeds: Sequence[int],
    n_outer: int = 5,
    n_inner: int = 5,
) -> dict[str, int]:
    """Reject incomplete, duplicated, foreign, or incorrectly shuffled rows before use."""
    if (
        not seeds
        or len(seeds) != len(set(seeds))
        or any(type(s) is not int or s < 0 for s in seeds)
    ):
        raise ValueError("Invalid seeds")
    dev = {r.group_id for r in split_table.values() if r.split == DEV}
    forbidden = {r.group_id for r in split_table.values() if r.split != DEV}
    if any(r.group_id not in dev or r.group_id in forbidden for r in manifest):
        raise ValueError("Non-DEV group in manifest")
    outer = {r.group_id: r.fold for r in manifest if r.scope == "outer"}
    if set(outer) != dev or set(outer.values()) != set(range(n_outer)):
        raise ValueError("Missing DEV group or invalid outer fold")
    if list(manifest) != make_manifest(outer, seeds, n_inner):
        raise ValueError("Manifest scope, order, group membership or seed allocation mismatch")
    return outer


_COLUMNS = tuple(f.name for f in fields(FoldRow))


def write_fold_manifest(path: Path, rows: Sequence[FoldRow]) -> None:
    with path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(asdict(r) for r in rows)


def read_fold_manifest(path: Path) -> list[FoldRow]:
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file, strict=True)
        if tuple(next(reader, ())) != _COLUMNS:
            raise ValueError("Invalid fold header")
        return [
            FoldRow(scope, int(s) if s else None, int(f) if f else None, g, int(k))
            for scope, s, f, g, k in reader
        ]


def reproduce_folds(split: Path, pairs: Path, spec: dict, targets: dict, freeze: Path):
    """Check the frozen inputs and reproduce all deterministic comparison scores before export."""
    if not check_split_file(split, [freeze]).frozen:
        raise ValueError("Unverified split")
    if sha256_file(pairs) != frozen_split_digest([freeze], file_name="pairs_DEV.csv"):
        raise ValueError("Unverified DEV pairs")
    table = load_split(split)
    frame = read_dev_table(pairs, table)
    full, cmp = targets["dev"], targets["comparison"]
    n = spec["n_outer_folds"]
    if (
        spec["c_star_A"] != C_STAR_A
        or spec["n_poses"] != N_POSES
        or not frame.c_star_A.eq(C_STAR_A).all()
        or spec["excluded_gate_case"] != cmp["excluded_case"]
    ):
        raise ValueError("Invalid protocol or comparison exclusion")

    def check_population(df, target):
        actual = (
            len(df),
            len(df[["case_pdb", "case_chain"]].drop_duplicates()),
            df.group_id.nunique(),
        )
        if actual != (target["rows"], target["cases"], target["groups"]):
            raise ValueError(f"Population mismatch: {actual}")
        rate = float(hierarchical_weights(df) @ df.y.to_numpy())
        if (
            round(rate, 6) != target["hierarchical_rate"]
            or round(float(df.y.mean()), 6) != target["pooled_rate"]
        ):
            raise ValueError(f"Prevalence regression: {rate}, {df.y.mean()}")

    check_population(frame, full)
    if int(frame.y.sum()) != full["positives"] or frame.case_pdb.nunique() != full["entries"]:
        raise ValueError("DEV counts differ")
    chosen = frame.loc[
        (frame.case_pdb + "_" + frame.case_chain) != cmp["excluded_case"]
    ].reset_index(drop=True)
    check_population(chosen, cmp)
    counts = Counter(chosen.group_id)
    outer = outer_folds_from_groupkfold(counts, n)
    groups = [sum(k == f for k in outer.values()) for f in range(n)]
    sizes = [sum(counts[g] for g, k in outer.items() if k == f) for f in range(n)]
    if groups != cmp["group_counts"] or sizes != cmp["row_counts"]:
        raise ValueError(f"Unexpected fold sizes: {groups}, {sizes}")
    rows = make_manifest(outer, spec["seeds"], spec["n_inner_folds"])
    validate_fold_manifest(
        rows, table, seeds=spec["seeds"], n_outer=n, n_inner=spec["n_inner_folds"]
    )
    if len(rows) != cmp["manifest_rows"]:
        raise ValueError("Unexpected manifest size")
    scores = {}
    for name, score in {
        "B2": chosen.k_label / N_POSES,
        "B1": chosen.b1_score,
        "B3": chosen.b3_prob,
        "B2_8": chosen.b2_k80,
    }.items():
        result = oof_isotonic(
            score,
            chosen.y,
            chosen.group_id,
            n_splits=n,
            seed=spec["bootstrap_seed"],
            fold_of_group=outer,
            sample_weight=None,
        )
        if result.single_class_folds:
            raise ValueError(f"Single class: {result.single_class_folds}")
        scores[name] = hierarchical_brier(chosen.assign(p=result.p))
        if round(scores[name], 6) != cmp["brier"][name]:
            raise ValueError(f"{name} Brier regression: {scores[name]}")
        if name == "B2" and round(brier(result.p, chosen.y), 6) != cmp["pooled_b2"]:
            raise ValueError("Pooled B2 regression")
    return rows, {
        "rows_per_group": dict(counts),
        "group_counts": groups,
        "row_counts": sizes,
        "independent_allocation_match": True,
        "gate_oof_brier": scores,
    }
