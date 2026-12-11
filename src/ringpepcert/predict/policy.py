"""Decide, row by row, whether a candidate pair is reported with a probability or withheld.

The split is the only place where ``ScoredContact`` and ``WithheldContact`` objects are
created, so the rule "a withheld pair never carries a probability" lives here.
"""

from __future__ import annotations

import math

import numpy as np

from ..contracts import (
    FLAG_OUT_OF_CALIBRATION_RANGE,
    REASON_MISSING_FEATURE,
    REASON_NO_COMPATIBLE_BUNDLE,
    REASON_POLICY_MIN_POSES,
    Bundle,
    ScoredContact,
    WithheldContact,
)
from ..types import PairTable


def _opt_float(value: float) -> float | None:
    return None if math.isnan(value) else round(float(value), 4)


def _evidence(table: PairTable, i: int) -> dict[str, int | float | None]:
    """Pose-support evidence that may accompany a withheld row (never a probability)."""
    observed = table.distances[i][~np.isnan(table.distances[i])]
    return {
        "k_label": int(table.k_label[i]),
        "k8": int(table.k8[i]),
        "median_distance_A": round(float(np.median(observed)), 4) if observed.size else None,
    }


def split_scored_withheld(
    table: PairTable,
    p: np.ndarray | None,
    out_of_range: np.ndarray | None,
    bundle: Bundle | None,
    *,
    row_flags: list[str] | None = None,
) -> tuple[list[ScoredContact], list[WithheldContact]]:
    """Split the candidate pairs of ``table`` into scored and withheld contacts.

    Order of checks for each row:

    1. mapping status from geometry (``unmapped`` / ``unscorable``) -> withheld with its reasons;
    2. no compatible bundle (``bundle is None``) -> withheld ``unscorable`` / ``no_compatible_bundle``;
    3. fewer observed poses than ``policy.min_poses_required`` -> ``withheld_by_policy``;
    4. probability is NaN (a needed feature is missing) -> ``unscorable`` / ``missing_feature``;
    5. raw score outside the calibrated range and ``policy.withhold_out_of_range`` -> ``withheld_by_policy``;
    6. otherwise scored; an out-of-range score that was clipped keeps a flag.
    """
    scored: list[ScoredContact] = []
    withheld: list[WithheldContact] = []
    flags_all = list(row_flags or [])
    features = table.features
    for i in range(len(table)):
        ids = {
            "peptide_residue_id": table.peptide_ids[i],
            "receptor_residue_id": table.receptor_ids[i],
        }
        status = table.status[i]
        if status != "ok":
            kind = "unmapped" if status == "unmapped" else "unscorable"
            reasons = table.reason_codes[i] or [status]
            withheld.append(
                WithheldContact(
                    **ids, status=kind, reason_codes=list(reasons), **_evidence(table, i)
                )
            )
            continue
        if bundle is None or p is None:
            withheld.append(
                WithheldContact(
                    **ids,
                    status="unscorable",
                    reason_codes=[REASON_NO_COMPATIBLE_BUNDLE],
                    **_evidence(table, i),
                )
            )
            continue
        n_observed = int(np.count_nonzero(~np.isnan(table.distances[i])))
        if n_observed < bundle.policy.min_poses_required:
            withheld.append(
                WithheldContact(
                    **ids,
                    status="withheld_by_policy",
                    reason_codes=[REASON_POLICY_MIN_POSES],
                    **_evidence(table, i),
                )
            )
            continue
        if math.isnan(float(p[i])):
            withheld.append(
                WithheldContact(
                    **ids,
                    status="unscorable",
                    reason_codes=[REASON_MISSING_FEATURE],
                    **_evidence(table, i),
                )
            )
            continue
        clipped = bool(out_of_range[i]) if out_of_range is not None else False
        if clipped and bundle.policy.withhold_out_of_range:
            withheld.append(
                WithheldContact(
                    **ids,
                    status="withheld_by_policy",
                    reason_codes=[FLAG_OUT_OF_CALIBRATION_RANGE],
                    **_evidence(table, i),
                )
            )
            continue
        flags = [*flags_all, *([FLAG_OUT_OF_CALIBRATION_RANGE] if clipped else [])]
        scored.append(
            ScoredContact(
                **ids,
                p_contact=round(float(p[i]), 6),
                k_label=int(table.k_label[i]),
                k8=int(table.k8[i]),
                min_distance_A=round(float(features["min_distance_A"][i]), 4),
                median_distance_A=round(float(features["median_distance_A"][i]), 4),
                rank1_distance_A=_opt_float(float(features["rank1_distance_A"][i])),
                flags=flags,
            )
        )
    return scored, withheld
