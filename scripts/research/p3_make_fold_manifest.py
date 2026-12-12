"""Reproduce DEV gate folds and write an immutable candidate manifest (no model fitting)."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import sklearn

from ringpepcert.io.hashing import sha256_file
from ringpepcert.research import folds

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("split", "dev-pairs", "spec", "targets", "out"):
        parser.add_argument("--" + flag, required=True, type=Path)
    args = parser.parse_args()
    freeze = ROOT / "configs" / "FREEZE_v3.sha256"
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    targets = json.loads(args.targets.read_text(encoding="utf-8"))
    rows, meta = folds.reproduce_folds(args.split, args.dev_pairs, spec, targets, freeze)
    output = args.out
    record = output.with_suffix(".meta.json")
    if output.exists() or record.exists():
        parser.error("Choose a fresh output path")
    folds.write_fold_manifest(output, rows)
    if rows != folds.read_fold_manifest(output):
        raise ValueError("CSV round trip failed")
    meta.update(
        created_utc=datetime.now(UTC).isoformat(),
        seeds=spec["seeds"],
        rows=len(rows),
        method="GroupKFold, integer IDs, shuffle=False; seeded group_folds inside outer training and final DEV",
        sklearn=sklearn.__version__,
        sha256={
            p.name: sha256_file(p)
            for p in [
                freeze,
                args.split,
                args.dev_pairs,
                args.spec,
                args.targets,
                Path(__file__),
                Path(folds.__file__),
                output,
            ]
        },
    )
    with record.open("x", encoding="utf-8", newline="\n") as file:
        json.dump(meta, file, indent=2, sort_keys=True, allow_nan=False)
        file.write("\n")
    print(meta["rows"], meta["sha256"][output.name], meta["gate_oof_brier"])


if __name__ == "__main__":
    main()
