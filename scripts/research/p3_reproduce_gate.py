"""Reproduce frozen controls on DEV only."""

import argparse
from pathlib import Path

from ringpepcert.research.dev_audit import audit

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    audit(parser.parse_args().out)
