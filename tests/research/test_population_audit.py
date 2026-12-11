"""R-06 population audit: classification of tool candidates against the calibrator's fit rows.

The classes and the identity checks of ``scripts/research/population_audit.py`` are tested
on a hand-built case; the residue-id mapping is tested against the tool's own reader on the
synthetic example poses. Nothing here opens project data.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from ringpepcert.io.poses import read_pose

pytestmark = pytest.mark.research

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "research" / "population_audit.py"
EXAMPLE_POSE = ROOT / "examples" / "synthetic" / "cyc8_demo" / "pose_0.cif"


def _load() -> ModuleType:
    name = "population_audit_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve their annotations through sys.modules
    spec.loader.exec_module(module)
    return module


# Hand-built case. Pose items are (model chain, position in the chain).
#   gate peptide items: P1 = (A, 0) -> 0, P2 = (A, 1) -> 1, L = (L, 0) -> 2 (attached ligand)
#   (A, 2) has no gate item: peptide residue unobserved in the reference
#   gate receptor items: R1 = (R, 0) -> 0, R2 = (R, 1) -> 1; (R, 2) unobserved
P1, P2, P_UNOBS, LIG = ("A", 0), ("A", 1), ("A", 2), ("L", 0)
R1, R2, R_UNOBS = ("R", 0), ("R", 1), ("R", 2)
GATE_PEP = {P1: 0, P2: 1, LIG: 2}
GATE_REC = {R1: 0, R2: 1}
ATTACHED = {2}


def _fit(module: ModuleType) -> dict[tuple[int, int], object]:
    """Fit rows (i_pep, j_rec) -> (k_label, y). (2, 0) and (2, 1) are attached-component rows."""
    row = module.FitRow
    return {
        (0, 0): row(3, 1),
        (0, 1): row(0, 0),
        (1, 0): row(5, 1),
        (2, 0): row(3, 0),
        (2, 1): row(0, 0),
    }


# Tool rows (peptide item, receptor item, k_label, ok):
#   1-3 match fit rows (0,0), (0,1), (1,0) with equal k      -> in_fit
#   4   P2 x R2: both have gate items, (1,1) is not a fit row -> undetermined_label, k 1
#   5   P1 x R(2): receptor unobserved                        -> receptor_unobserved, k 0
#   6   A(2) x R1, withheld as unmapped by the tool           -> peptide_unobserved, k 2
TOOL = [
    (P1, R1, 3, True),
    (P1, R2, 0, True),
    (P2, R1, 5, True),
    (P2, R2, 1, True),
    (P1, R_UNOBS, 0, True),
    (P_UNOBS, R1, 2, False),
]


def test_classify_case_hand_counts() -> None:
    module = _load()
    audit = module.classify_case(TOOL, GATE_PEP, GATE_REC, _fit(module), ATTACHED)
    assert audit.problems == []
    assert dict(audit.tool) == {
        "in_fit": 3,
        "undetermined_label": 1,
        "receptor_unobserved": 1,
        "peptide_unobserved": 1,
    }
    assert (audit.tool_candidates, audit.outside_fit, audit.tool_unmapped) == (6, 3, 1)
    assert (audit.fit_rows, audit.fit_attached_component) == (5, 2)
    assert dict(audit.k_outside_fit) == {0: 1, 1: 1, 2: 1}
    # All fit rows: k0 -> y 0, 0; k3 -> y 1, 0; k5 -> y 1. Without attached rows the k3
    # level keeps only y 1 and k0 only one y 0.
    assert audit.levels_all == {0: [0, 2], 3: [1, 2], 5: [1, 1]}
    assert audit.levels_polymer == {0: [0, 1], 3: [1, 1], 5: [1, 1]}


@pytest.mark.parametrize(
    ("tool", "message"),
    [
        # k differs on a matched row
        ([(P1, R1, 4, True), *TOOL[1:]], "k_label differs at gate pair (0, 0): tool 4, table 3"),
        # a polymer fit row that no tool candidate matches
        ([*TOOL[:2], *TOOL[3:]], "fit row (1, 0) is matched by 0 tool candidate(s)"),
        # the same fit row matched twice
        ([*TOOL, (P1, R1, 3, True)], "fit row (0, 0) is matched by 2 tool candidate(s)"),
        # the tool never scores attached components; a match there is a mapping error
        ([*TOOL, (LIG, R1, 3, True)], "attached-component row (2, 0) matched"),
    ],
)
def test_classify_case_identity_problems(tool: list[tuple], message: str) -> None:
    module = _load()
    audit = module.classify_case(tool, GATE_PEP, GATE_REC, _fit(module), ATTACHED)
    assert any(message in problem for problem in audit.problems), audit.problems


def test_summarize_restricts_to_the_given_cases() -> None:
    """Case X is the hand case; case Y has two in-fit candidates and no attached rows.

    Over [X]: 6 candidates, 3 outside (share 1/2). Over [X, Y]: 8 and 3 (share 3/8);
    attached rows 2 in one case. Rates with attached rows at k3: (1 + 1) / (2 + 1) = 2/3,
    without: 2/2 = 1, so the largest level difference is 1/3 (k0: 0 vs 0, k5: 1 vs 1).
    """
    module = _load()
    row = module.FitRow
    x = module.classify_case(TOOL, GATE_PEP, GATE_REC, _fit(module), ATTACHED)
    y = module.classify_case(
        [(P1, R1, 3, True), (P2, R1, 5, True)],
        GATE_PEP,
        GATE_REC,
        {(0, 0): row(3, 1), (1, 0): row(5, 1)},
        set(),
    )
    per_case = {"1XXX_A": x, "2YYY_B": y}
    only_x = module.summarize(per_case, ["1XXX_A"])
    assert (only_x["cases"], only_x["tool_candidates"], only_x["tool_candidates_outside_fit"]) == (
        1,
        6,
        3,
    )
    assert only_x["tool_candidates_outside_fit_share"] == pytest.approx(0.5)
    both = module.summarize(per_case, ["1XXX_A", "2YYY_B"])
    assert both["tool_candidates"] == 8 and both["tool_candidates_outside_fit"] == 3
    assert both["tool_candidates_outside_fit_share"] == pytest.approx(3 / 8)
    assert (both["fit_rows"], both["fit_rows_attached_component"]) == (7, 2)
    assert both["cases_with_attached_component_rows"] == 1
    assert both["outside_fit_receptor_unobserved"] == 1
    assert both["outside_fit_undetermined_label"] == 1
    assert both["outside_fit_peptide_unobserved"] == 1
    assert both["tool_candidates_unmapped"] == 1
    assert both["fit_rate_by_k_label"]["3"] == [2, 3, pytest.approx(2 / 3)]
    assert both["fit_rate_by_k_label_without_attached_components"]["3"] == [2, 2, 1.0]
    assert both["max_abs_rate_difference_without_attached_components"] == pytest.approx(1 / 3)
    assert both["largest_case_shares_outside_fit"] == [
        "1XXX_A: 3/6 (0.500)",
        "2YYY_B: 0/2 (0.000)",
    ]


def test_pose_items_use_the_tool_residue_ids() -> None:
    """The id -> (chain, position) map covers every residue id the tool's reader produces."""
    module = _load()
    pose, by_id = module._pose_items(EXAMPLE_POSE)
    tool_ids = {key.id for key in read_pose(EXAMPLE_POSE, 0).residues}
    assert tool_ids and tool_ids <= set(by_id)
    for rid, (chain, j) in by_id.items():
        res = pose[chain][j]
        assert rid.endswith(f":{res.name}")
