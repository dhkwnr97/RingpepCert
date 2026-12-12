"""Evaluate fixed DEV predictions on paired rows."""

import argparse
from pathlib import Path

from ringpepcert.research.dev_diagnostics import analyze

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--table", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--freeze-sha256", required=True)
    p.add_argument("--predictions", required=True, type=Path)
    args = p.parse_args()
    analyze(args.table, args.predictions, args.out, args.freeze_sha256)
