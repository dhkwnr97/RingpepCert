"""Case-level pose agreement: do the five poses point at the same binding mode?

Motivation: candidate recall in the gate run was bimodal and tied to pose quality. When
the poses disagree, a per-pair probability says little about the case as a whole. This is
an exploratory warning indicator, not a registered metric, and nothing is withheld on it.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np

from ..contracts import PoseAgreement
from ..types import PairTable


def pose_agreement(table: PairTable) -> PoseAgreement:
    """Median pairwise Jaccard index of the poses' contact sets at ``c_star_A`` (mapped pairs only)."""
    ok = np.array([s == "ok" for s in table.status], dtype=bool)
    if not ok.any():
        return PoseAgreement(note="no mapped candidate pairs")
    contact = table.distances[ok] <= table.c_star_A  # (n_rows, n_poses)
    values = []
    for a, b in combinations(range(table.n_poses), 2):
        union = np.count_nonzero(contact[:, a] | contact[:, b])
        if union:
            values.append(np.count_nonzero(contact[:, a] & contact[:, b]) / union)
    if not values:
        return PoseAgreement(note=f"no pose has a pair within {table.c_star_A} A")
    return PoseAgreement(
        jaccard_median=round(float(np.median(values)), 4),
        n_pose_pairs=len(values),
        note="exploratory indicator; pose pairs where both contact sets are empty are skipped",
    )
