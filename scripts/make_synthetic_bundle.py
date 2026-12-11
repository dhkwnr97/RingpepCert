"""Write the synthetic model bundle that the demo path and the tests use.

There is no fitted model in this bundle. Its calibration table was typed in by hand so
that the tool has something to run end to end on the synthetic example; the numbers say
nothing about how often a contact is real. The bundle is labelled accordingly
(``bundle_kind = "synthetic_fixture"``, ``label_basis = "not_applicable"``, and a notice
that the tool repeats on screen, in logs and in reports) and it accepts only the engine
name ``synthetic-fixture``, so it can never be picked for a real prediction.

What the bundle computes
------------------------
One member: the raw score is the feature ``k_label_frac = k_label / 5`` (the fraction of
the five poses in which the pair is within ``c_star_A`` = 4.5 A), and the calibrator is
the piecewise-linear map through the knots

    x = 0.0   0.2   0.4   0.6   0.8   1.0
    y = 0.02  0.10  0.25  0.45  0.65  0.80

``k_label`` is an integer 0..5, and ``k / 5`` computed in double precision is the same
number as the decimal literal of the knot (both are the double nearest to the exact
value), so every raw score falls exactly on a knot and nothing is interpolated or
clipped. The output for ``k_label`` = 0, 1, 2, 3, 4, 5 is therefore exactly
0.02, 0.10, 0.25, 0.45, 0.65, 0.80: six possible values, monotone in the pose support.

Files
-----
``<out>/synthetic-fixture-v1.bundle.json`` and the matching line of ``<out>/SHA256SUMS``
(``<sha256 of the file with LF line endings>  <file name>``), which
``ringpepcert.predict.bundle.load_bundle`` checks. Lines for other bundles are kept.

Usage::

    python scripts/make_synthetic_bundle.py            # write into src/ringpepcert/data/bundles
    python scripts/make_synthetic_bundle.py --check    # exit 1 if the committed files differ
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from ringpepcert.contracts import Bundle
from ringpepcert.names import C_STAR_A
from ringpepcert.predict.bundle import BUNDLE_SUFFIX, SUMS_NAME

BUNDLE_ID = "synthetic-fixture-v1"
BUNDLE_FILE = BUNDLE_ID + BUNDLE_SUFFIX
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "src" / "ringpepcert" / "data" / "bundles"

NOTICE = (
    "SYNTHETIC EXAMPLE BUNDLE: these probabilities are illustrative numbers that were "
    "written by hand. They carry no performance evidence and must not be used for decisions. "
    "합성 예제용 번들입니다. 확률은 손으로 적은 예시 숫자이며 성능 근거가 없으므로 판단에 쓰면 안 됩니다."
)

# k_label / 5 for k_label = 0..5, and the hand-written value reported for each.
CALIBRATION_X = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
CALIBRATION_Y = [0.02, 0.10, 0.25, 0.45, 0.65, 0.80]


def bundle_payload() -> dict[str, object]:
    return {
        "bundle_id": BUNDLE_ID,
        "bundle_kind": "synthetic_fixture",
        "label_basis": "not_applicable",
        "notice": NOTICE,
        "engines": ["synthetic-fixture"],
        "conditions": ["*"],
        # The label cutoff is a constant of the tool; a bundle with another value is refused.
        "c_star_A": C_STAR_A,
        "features": ["k_label_frac"],
        "members": [
            {
                "scorer": {"kind": "feature", "feature": "k_label_frac"},
                "calibrator": {"kind": "isotonic", "x": CALIBRATION_X, "y": CALIBRATION_Y},
            }
        ],
        "training": {"source": "hand-written illustrative values; not fitted to any data"},
        "created": "2026-12-07",
    }


def bundle_text() -> str:
    """The bundle file content: the validated bundle with every default written out."""
    bundle = Bundle.model_validate(bundle_payload())
    return json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sums_text(existing: str, name: str, digest: str) -> str:
    """``SHA256SUMS`` content with the line for ``name`` set to ``digest``; other lines kept."""
    entries: dict[str, str] = {}
    for line in existing.splitlines():
        parts = line.split()
        if len(parts) == 2:
            entries[parts[1].lstrip("*")] = parts[0].lower()
    entries[name] = digest
    return "".join(f"{entries[key]}  {key}\n" for key in sorted(entries))


def _read(path: Path) -> str | None:
    if not path.is_file():
        return None
    return path.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")


def differing_files(out: Path) -> list[str]:
    """Which of the two files under ``out`` are missing or not what this script writes."""
    text = bundle_text()
    bad = []
    current = _read(out / BUNDLE_FILE)
    if current is None:
        bad.append(f"{BUNDLE_FILE} (missing)")
    elif current != text:
        bad.append(f"{BUNDLE_FILE} (differs)")
    sums = _read(out / SUMS_NAME)
    if sums is None:
        bad.append(f"{SUMS_NAME} (missing)")
    elif sums != sums_text(sums, BUNDLE_FILE, sha256_text(text)):
        bad.append(f"{SUMS_NAME} (no matching line for {BUNDLE_FILE}, or not in canonical form)")
    return bad


def write_bundle(out: Path) -> None:
    text = bundle_text()
    out.mkdir(parents=True, exist_ok=True)
    (out / BUNDLE_FILE).write_text(text, encoding="utf-8", newline="\n")
    sums = sums_text(_read(out / SUMS_NAME) or "", BUNDLE_FILE, sha256_text(text))
    (out / SUMS_NAME).write_text(sums, encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic model bundle.")
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help="bundle folder (default: the built-in one)"
    )
    parser.add_argument(
        "--check", action="store_true", help="write nothing; exit 1 if the files in --out differ"
    )
    args = parser.parse_args(argv)

    if args.check:
        bad = differing_files(args.out)
        for entry in bad:
            print(entry, file=sys.stderr)
        return 1 if bad else 0
    write_bundle(args.out)
    print(f"wrote {BUNDLE_FILE} and {SUMS_NAME} to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
