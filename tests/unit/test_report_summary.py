"""Ordering, truncation and the interpretation sentences of the report summary."""

from __future__ import annotations

import re
from string import Formatter

import pytest

from ringpepcert.contracts import (
    CaseResult,
    PoseAgreement,
    ResultHeader,
    ScoredContact,
    WithheldContact,
)
from ringpepcert.report.summary import (
    interpretation_lines,
    make_report_summary,
    residue_sort_key,
)
from ringpepcert.report.text import STRINGS, fmt_number, reason_text, tr


def _header(**changes: object) -> ResultHeader:
    base: dict[str, object] = {
        "run_id": "run_20261208_101500_abc123",
        "tool_version": "0.1.0.dev0",
        "created": "2026-12-08T10:15:00+00:00",
        "case_id": "demo_case",
        "case_handle": "case_0123456789abcdef",
        "engine": "synthetic-fixture",
        "condition": "unknown",
        "n_poses": 5,
        "peptide_chains": ["B"],
        "receptor_chains": ["A"],
        "roles_source": "declared",
        "candidate_radius_A": 8.0,
        "c_star_A": 4.5,
        "bundle_id": "synthetic-demo",
        "bundle_kind": "synthetic_fixture",
        "bundle_sha256": "ab" * 32,
        "bundle_notice": "Synthetic example bundle.",
        "label_basis": "not_applicable",
        "candidate_count": 7,
        "scored_count": 4,
        "withheld_count": 3,
        "withheld_by_reason": {"missing_pose_atoms": 2, "policy_min_poses": 1},
        "unmapped_residues": ["B:3:MLE"],
        "pose_agreement": PoseAgreement(jaccard_median=0.6667, n_pose_pairs=10, note="x"),
    }
    base.update(changes)
    return ResultHeader(**base)


def _scored(pep: str, rec: str, p: float, k: int, median: float) -> ScoredContact:
    return ScoredContact(
        peptide_residue_id=pep,
        receptor_residue_id=rec,
        p_contact=p,
        k_label=k,
        k8=5,
        min_distance_A=min(median, 3.0),
        median_distance_A=median,
    )


def _withheld(
    pep: str, status: str, k: int | None, median: float | None, reason: str = "missing_pose_atoms"
) -> WithheldContact:
    return WithheldContact(
        peptide_residue_id=pep,
        receptor_residue_id="A:1:GLY",
        status=status,
        reason_codes=[reason],
        k_label=k,
        k8=k,
        median_distance_A=median,
    )


def test_scored_order_uses_each_tie_break_and_truncates() -> None:
    a = _scored("B:2:GLY", "A:5:SER", 0.9, 3, 4.0)
    b = _scored("B:2:GLY", "A:6:SER", 0.9, 5, 6.0)  # same p as a, larger k_label -> before a
    c = _scored("B:2:GLY", "A:7:SER", 0.9, 5, 3.0)  # same p and k as b, shorter median -> before b
    d = _scored("B:10:ALA", "A:7:SER", 0.9, 5, 3.0)  # ties with c; residue 2 before residue 10
    e = _scored("B:9:ALA", "A:1:GLY", 0.95, 0, 7.5)  # largest p wins whatever its k_label
    result = CaseResult(header=_header(), scored=[a, b, d, c, e], withheld=[])

    full = make_report_summary(result, {}, top_n=5, withheld_n=5, lang="en")
    assert full.scored == [e, c, d, b, a]
    assert full.scored_truncated is False

    top = make_report_summary(result, {}, top_n=3, withheld_n=5, lang="en")
    assert top.scored == [e, c, d]
    assert top.scored_truncated is True
    # The same answer whatever order the rows were stored in.
    reverse = CaseResult(header=_header(), scored=[e, c, d, b, a][::-1], withheld=[])
    assert make_report_summary(reverse, {}, top_n=5, withheld_n=0, lang="en").scored == full.scored


def test_withheld_order_status_then_support_then_distance() -> None:
    policy = _withheld("B:1:ALA", "withheld_by_policy", 5, 3.0, "policy_min_poses")
    unscorable = _withheld("B:2:ALA", "unscorable", 5, 3.0, "missing_feature")
    unmapped_k1 = _withheld("B:3:ALA", "unmapped", 1, 3.0)
    unmapped_k4_far = _withheld("B:4:ALA", "unmapped", 4, 6.0)
    unmapped_k4_near = _withheld("B:5:ALA", "unmapped", 4, 3.5)
    unmapped_none = _withheld(
        "B:6:ALA", "unmapped", None, None
    )  # no evidence -> last in its status
    rows = [policy, unmapped_none, unscorable, unmapped_k1, unmapped_k4_far, unmapped_k4_near]
    result = CaseResult(header=_header(), scored=[], withheld=rows)

    summary = make_report_summary(result, {}, top_n=5, withheld_n=4, lang="ko")
    assert summary.withheld == [unmapped_k4_near, unmapped_k4_far, unmapped_k1, unmapped_none]
    assert summary.withheld_truncated is True
    everything = make_report_summary(result, {}, top_n=5, withheld_n=25, lang="ko")
    assert everything.withheld[-2:] == [unscorable, policy]
    assert everything.withheld_truncated is False


def test_truncation_flags_at_the_boundaries() -> None:
    rows = [_scored("B:1:ALA", "A:1:GLY", 0.5, 2, 4.0), _scored("B:2:ALA", "A:1:GLY", 0.4, 2, 4.0)]
    held = [_withheld("B:3:ALA", "unmapped", 1, 3.0)]
    result = CaseResult(header=_header(), scored=rows, withheld=held)
    files = {"report.html": "/runs/r/report.html", "result.json": "/runs/r/result.json"}

    exact = make_report_summary(result, files, top_n=2, withheld_n=1, lang="ko")
    assert (exact.scored_truncated, exact.withheld_truncated) == (False, False)
    assert exact.report_path == "/runs/r/report.html" and exact.files == files

    none = make_report_summary(result, {}, top_n=1, withheld_n=0, lang="ko")
    assert (len(none.scored), none.scored_truncated) == (1, True)
    assert (none.withheld, none.withheld_truncated) == ([], True)
    assert none.report_path is None

    empty = CaseResult(header=_header(), scored=[], withheld=[])
    blank = make_report_summary(empty, {}, top_n=5, withheld_n=5, lang="ko")
    assert (blank.scored_truncated, blank.withheld_truncated) == (False, False)


def test_residue_sort_key_is_numeric_on_the_sequence_number() -> None:
    ids = ["B:10:ALA", "B:2:GLY", "A:100A:SER", "A:100:SER", "weird", "B:-1:ACE"]
    assert sorted(ids, key=residue_sort_key) == [
        "A:100:SER",
        "A:100A:SER",
        "B:-1:ACE",
        "B:2:GLY",
        "B:10:ALA",
        "weird",
    ]


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_interpretation_for_a_synthetic_bundle(lang: str) -> None:
    lines = interpretation_lines(_header(roles_source="inferred"), lang)
    text = "\n".join(lines)

    assert tr(lang, "interp_synthetic") in lines
    assert tr(lang, "interp_not_affinity") in lines
    assert tr(lang, "interp_evidence_only") not in lines
    assert tr(lang, "interp_condition_unknown") in lines
    assert tr(lang, "interp_withheld_meaning") in lines
    assert "synthetic-demo" in text and "Synthetic example bundle." in text
    assert "4.5 Å" in text and "8.0 Å" in text
    assert "0.6667" in text  # pose agreement, given as stored
    assert tr(lang, "interp_roles_inferred", peptide="B", receptor="A") in lines
    assert "missing_pose_atoms" in text and "policy_min_poses" in text


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_interpretation_for_an_evidence_only_run(lang: str) -> None:
    header = _header(
        bundle_id=None,
        bundle_kind=None,
        bundle_sha256=None,
        bundle_notice=None,
        label_basis=None,
        engine="other-engine",
        scored_count=0,
        withheld_count=7,
        withheld_by_reason={"no_compatible_bundle": 7},
        pose_agreement=PoseAgreement(note="no pose has a pair within 4.5 A"),
    )
    lines = interpretation_lines(header, lang)
    text = "\n".join(lines)

    assert lines[0] == tr(lang, "interp_evidence_only")
    assert tr(lang, "interp_counts_evidence", candidate=7, scored=0, withheld=7) in lines
    assert tr(lang, "interp_not_affinity") not in lines
    assert tr(lang, "interp_synthetic") not in lines
    assert "no_compatible_bundle" in text and "other-engine" in text
    assert "Jaccard" not in text  # no pose agreement value -> no sentence about it


def test_interpretation_states_a_provisional_label_basis_and_its_details() -> None:
    header = _header(
        bundle_id="b2-dev",
        bundle_kind="baseline_b2_dev",
        label_basis="provisional",
        label_basis_detail={"gate": "G5", "strict_denominator": 18},
        condition="holo_receptor_template_given",
    )
    lines = interpretation_lines(header, "en")
    assert tr("en", "interp_label_provisional") in lines
    assert tr("en", "interp_label_basis_detail", detail="gate=G5; strict_denominator=18") in lines
    assert tr("en", "interp_synthetic") not in lines
    assert tr("en", "interp_condition_unknown") not in lines
    assert any("holo_receptor_template_given" in line for line in lines)


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_regression_interpretation_invents_no_number(lang: str) -> None:
    """Every number in the sentences is a value of the header (no threshold, no performance)."""
    header = _header()
    text = "\n".join(interpretation_lines(header, lang))
    for token in ("k8", "p_contact", "k_label"):
        text = text.replace(token, "")
    found = set(re.findall(r"\d+(?:\.\d+)?", text))
    allowed = {"5", "4.5", "8.0", "7", "4", "3", "2", "1", "10", "0.6667"}
    assert found <= allowed, found - allowed


def test_strings_have_the_same_keys_and_placeholders_in_both_languages() -> None:
    assert set(STRINGS) == {"ko", "en"}
    assert set(STRINGS["ko"]) == set(STRINGS["en"])
    for key, korean in STRINGS["ko"].items():
        fields_ko = {name for _, name, _, _ in Formatter().parse(korean) if name}
        fields_en = {name for _, name, _, _ in Formatter().parse(STRINGS["en"][key]) if name}
        assert fields_ko == fields_en, key


def test_reason_text_known_and_unknown_codes() -> None:
    known = [
        "missing_pose_atoms",
        "atom_set_differs",
        "no_compatible_bundle",
        "missing_feature",
        "policy_min_poses",
        "out_of_calibration_range",
        "roles_inferred",
    ]
    for lang in ("ko", "en"):
        for code in known:
            assert reason_text(code, lang) not in ("", code)
        assert reason_text("future_code", lang) == "future_code"
    # An unsupported language falls back to Korean rather than failing.
    assert reason_text("missing_feature", "fr") == reason_text("missing_feature", "ko")


def test_fmt_number_keeps_stored_digits() -> None:
    assert fmt_number(0.123457, 6, 3) == "0.123457"
    assert fmt_number(0.8, 6, 3) == "0.800"
    assert fmt_number(1.0, 6, 3) == "1.000"
    assert fmt_number(8.0, 3, 1) == "8.0"
    assert fmt_number(4.25, 3, 1) == "4.25"
    assert fmt_number(3.0, 2) == "3"
