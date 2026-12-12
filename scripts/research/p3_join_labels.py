"""Check the owner-approved freeze and assemble DEV labels."""

import argparse
from pathlib import Path

from ringpepcert.research.dev_labels import join_dev

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--table", type=Path, required=True)
    parser.add_argument("--freeze-sha256", required=True)
    args = parser.parse_args()
    join_dev(args.table, args.freeze_sha256)
