"""Execute the frozen DEV cross-fit. Use single-thread BLAS per worker."""

import argparse
from pathlib import Path

from ringpepcert.research.dev_fit import fit_dev

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--table", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--freeze-sha256", required=True)
    p.add_argument("--workers", type=int, default=1, choices=range(1, 7))
    args = p.parse_args()
    fit_dev(args.table, args.out, args.freeze_sha256, args.workers)
