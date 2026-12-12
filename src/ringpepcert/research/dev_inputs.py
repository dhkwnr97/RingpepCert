"""Local DEV-only inputs. Verify file identity before reading any structural values."""

from __future__ import annotations

import csv
import json
import sys
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

from ..io.hashing import sha256_file
from .splits import case_key, check_split_file, dev_cases, load_split

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data/raw"
PRETZEL = RAW / "PRETZEL"
CFG = ROOT / "configs"
CCD = ROOT / "results/20261206_gates/ccd_heavy_atoms.json"


def verify_file(path: Path, digest: str):
    if sha256_file(path) != digest:
        raise ValueError(f"SHA-256 mismatch: {path}")


def verified_inputs():
    v3 = CFG / "FREEZE_v3.sha256"
    for number in (4, 3):
        freeze = CFG / f"FREEZE_v{number}.sha256"
        lines = freeze.read_text(encoding="utf-8").splitlines()
        for line in lines:
            if line and not line.startswith("#"):
                digest, name = line.split("  ")
                verify_file(ROOT / name, digest)
    split = CFG / "split_v1.csv"
    if not check_split_file(split, [v3]).frozen:
        raise ValueError("Invalid DEV split")
    table = load_split(split)
    spec = json.loads((CFG / "p3_analysis_spec.json").read_text(encoding="utf-8"))
    targets = json.loads((CFG / "p3_regression_targets.json").read_text(encoding="utf-8"))
    return table, spec, targets


def dev_declarations(table):
    allowed = set(dev_cases(table))
    selected = {}
    with (PRETZEL / "chain_map.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = case_key(row["pdb"], row["chain"])
            if key in allowed and row["model"] == "Protenix":
                if key in selected:
                    raise ValueError(f"Duplicate role declaration {key}")
                selected[key] = SimpleNamespace(**row)
    if selected.keys() != allowed:
        raise ValueError("Missing DEV chain declaration")
    return selected


def write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(data, output, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        output.write("\n")


def run_record(start, files, table, spec):
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except ImportError:
        rss = None
    paths = [
        CFG / "split_v1.csv",
        CFG / "p3_analysis_spec.json",
        CFG / "FREEZE_v4.sha256",
        PRETZEL / "chain_map.csv",
        *files,
    ]
    return dict(
        timestamp_utc=datetime.now(UTC).isoformat(),
        args=sys.argv,
        git_commit=None,
        environment={
            p: version(p) for p in ("scikit-learn", "numpy", "pandas", "scipy", "gemmi", "pyarrow")
        },
        python=sys.version,
        spec=spec,
        cases=len(dev_cases(table)),
        groups=len({r.group_id for r in table.values() if r.split == "DEV"}),
        source_sha256={
            str(p.relative_to(ROOT)): sha256_file(p)
            for p in [
                *sorted((ROOT / "src/ringpepcert").rglob("*.py")),
                Path(sys.argv[0]).resolve(),
            ]
        },
        input_sha256={str(p.relative_to(ROOT)): sha256_file(p) for p in paths},
        elapsed_s=time.perf_counter() - start,
        peak_rss=rss,
        rss_method="getrusage(RUSAGE_SELF).ru_maxrss, KiB under Linux" if rss else "unavailable",
    )
