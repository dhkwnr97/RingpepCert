"""Independent label reproducibility analysis. No predictions."""

import argparse
from pathlib import Path

from ringpepcert.research.label_reproducibility import analyze

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--freeze-sha256", required=True)
    args = p.parse_args()
    analyze(args.out, args.freeze_sha256)
