"""Generate the label-free DEV candidate table and missingness audit."""

import argparse
from pathlib import Path

from ringpepcert.research.dev_features import extract_dev

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    extract_dev(parser.parse_args().out)
