"""Group blocking, serialization, and fail-closed checks on invented IDs."""

from dataclasses import replace

import pytest

from ringpepcert.research.folds import (
    make_manifest,
    outer_folds_from_groupkfold,
    read_fold_manifest,
    validate_fold_manifest,
    write_fold_manifest,
)
from ringpepcert.research.splits import SplitRow

pytestmark = pytest.mark.research
SIZES = dict(zip("123456", [5, 4, 3, 2, 2, 1], strict=True))
SEEDS = [17, 23]


def _table():
    return {(g, "P"): SplitRow(g, "P", g, "DEV" if g != "7" else "TEST", "") for g in "1234567"}


def test_outer_order_and_ties():
    """Order 1,2,3,5,4,6. Loads 5/4/3 become 5/4/5, 5/6/5, then 6/6/5."""
    outer = outer_folds_from_groupkfold(SIZES, 3)
    assert outer == {"1": 0, "2": 1, "3": 2, "4": 1, "5": 2, "6": 0}
    assert outer == outer_folds_from_groupkfold(dict(reversed(SIZES.items())), 3)
    with pytest.raises(ValueError):
        outer_folds_from_groupkfold({**SIZES, "01": 1}, 3)


def test_roundtrip(tmp_path):
    """6 outer + 2 seeds times (3 times 4 inner + 6 final) = 42 records."""
    outer = outer_folds_from_groupkfold(SIZES, 3)
    rows = make_manifest(outer, SEEDS, 2)
    assert len(rows) == 42
    assert all(outer[r.group_id] != r.outer_fold for r in rows if r.scope == "inner")
    paths = [tmp_path / name for name in ("first.csv", "second.csv")]
    for path in paths:
        write_fold_manifest(path, make_manifest(outer, SEEDS, 2))
        assert read_fold_manifest(path) == rows
        assert validate_fold_manifest(rows, _table(), seeds=SEEDS, n_outer=3, n_inner=2) == outer
    assert paths[0].read_bytes() == paths[1].read_bytes()
    assert b"\r" not in paths[0].read_bytes()
    with pytest.raises(FileExistsError):
        write_fold_manifest(paths[0], rows)


@pytest.mark.parametrize(
    "mutation", ["missing", "duplicate", "test", "unknown", "leak", "seed", "fold"]
)
def test_malformed_manifest(mutation):
    rows = make_manifest(outer_folds_from_groupkfold(SIZES, 3), SEEDS, 2)
    i = next(i for i, r in enumerate(rows) if r.scope == "inner")
    if mutation == "missing":
        rows.pop()
    elif mutation == "duplicate":
        rows.insert(i, rows[i])
    elif mutation == "seed":
        rows[i] = replace(rows[i], seed=99)
    elif mutation == "fold":
        rows[i] = replace(rows[i], fold=9)
    else:
        rows[i] = replace(rows[i], group_id={"test": "7", "unknown": "8", "leak": "1"}[mutation])
    with pytest.raises(ValueError):
        validate_fold_manifest(rows, _table(), seeds=SEEDS, n_outer=3, n_inner=2)
