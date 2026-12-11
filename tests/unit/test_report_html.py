"""The HTML report: banner per bundle kind, both languages, escaping, self-containment, row cap."""

from __future__ import annotations

import re

import pytest

from ringpepcert.contracts import (
    CaseResult,
    PoseAgreement,
    ResultHeader,
    ScoredContact,
    WithheldContact,
)
from ringpepcert.report.html import MAX_TABLE_ROWS, render_html
from ringpepcert.report.text import STRINGS, tr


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
        "candidate_count": 3,
        "scored_count": 2,
        "withheld_count": 1,
        "withheld_by_reason": {"missing_pose_atoms": 1},
        "unmapped_residues": ["B:3:MLE"],
        "pose_agreement": PoseAgreement(jaccard_median=0.6667, n_pose_pairs=10, note="x"),
        "input_sha256": {"pose_0.cif": "cd" * 32},
        "warnings": ["Synthetic example bundle."],
    }
    base.update(changes)
    return ResultHeader(**base)


def _scored(pep: str = "B:1:ALA", p: float = 0.8) -> ScoredContact:
    return ScoredContact(
        peptide_residue_id=pep,
        receptor_residue_id="A:10:LYS",
        p_contact=p,
        k_label=3,
        k8=4,
        min_distance_A=3.0,
        median_distance_A=4.5,
        rank1_distance_A=None,
        flags=["out_of_calibration_range"],
    )


def _withheld(pep: str = "B:3:MLE", reason: str = "missing_pose_atoms") -> WithheldContact:
    return WithheldContact(
        peptide_residue_id=pep,
        receptor_residue_id="A:10:LYS",
        status="unmapped" if reason == "missing_pose_atoms" else "unscorable",
        reason_codes=[reason],
        k_label=2,
        k8=3,
        median_distance_A=4.2,
    )


def _synthetic_result() -> CaseResult:
    rows = [_scored(), _scored("B:2:GLY", 0.123457)]
    return CaseResult(header=_header(), scored=rows, withheld=[_withheld()])


def _evidence_only_result() -> CaseResult:
    header = _header(
        bundle_id=None,
        bundle_kind=None,
        bundle_sha256=None,
        bundle_notice=None,
        label_basis=None,
        scored_count=0,
        withheld_count=3,
        withheld_by_reason={"no_compatible_bundle": 3},
        unmapped_residues=[],
        warnings=["Evidence-only run."],
    )
    rows = [_withheld(f"B:{i}:ALA", "no_compatible_bundle") for i in (1, 2, 3)]
    return CaseResult(header=header, scored=[], withheld=rows)


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_renders_in_both_languages(lang: str) -> None:
    html = render_html(_synthetic_result(), lang)

    assert html.startswith("<!DOCTYPE html>")
    assert f'<html lang="{lang}">' in html
    for key in ("title", "section_case", "section_scored", "section_withheld", "section_limits"):
        assert STRINGS[lang][key] in html, key
    assert "demo_case" in html and "run_20261208_101500_abc123" in html
    assert "0.123457" in html and "0.800" in html  # probabilities as stored
    assert "4.5 Å" in html and "8.0 Å" in html
    assert "ab" * 32 in html and "cd" * 32 in html  # bundle and input hashes
    assert not re.search(r"\{[a-z_0-9]+\}", html)  # no unfilled placeholder
    assert "\r" not in html


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_synthetic_banner_states_that_numbers_are_illustrative(lang: str) -> None:
    html = render_html(_synthetic_result(), lang)

    assert 'class="banner banner-synthetic"' in html
    assert tr(lang, "banner_synthetic_title") in html
    assert tr(lang, "banner_synthetic_body") in html
    assert tr(lang, "banner_evidence_title") not in html
    assert tr(lang, "banner_bundle_title") not in html
    # The banner is the first thing in the body, before the title and every table.
    assert html.index("banner-synthetic") < html.index("<h1>") < html.index("<table")


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_evidence_only_banner_and_no_probability_column_content(lang: str) -> None:
    html = render_html(_evidence_only_result(), lang)

    assert 'class="banner banner-evidence"' in html
    assert tr(lang, "banner_evidence_title") in html
    assert tr(lang, "banner_synthetic_title") not in html
    assert tr(lang, "none_scored") in html
    assert tr(lang, "hash_bundle_none") in html
    assert tr(lang, "limit_evidence") in html
    assert 'class="bar"' not in html  # the bar is drawn for scored rows only
    assert "no_compatible_bundle" in html


def test_real_bundle_banner_gives_id_kind_and_label_basis() -> None:
    header = _header(
        bundle_id="b2-dev-20261207",
        bundle_kind="baseline_b2_dev",
        label_basis="provisional",
        bundle_notice="B2 baseline, DEV only.",
        engine="protenix-v2",
        condition="holo_receptor_template_given",
    )
    html = render_html(CaseResult(header=header, scored=[_scored()], withheld=[]), "en")

    assert 'class="banner banner-bundle"' in html
    assert tr("en", "banner_synthetic_title") not in html
    assert tr("en", "banner_evidence_title") not in html
    line = tr(
        "en",
        "banner_bundle_line",
        bundle_id="b2-dev-20261207",
        kind=STRINGS["en"]["kind_baseline_b2_dev"],
        label_basis="provisional",
    )
    assert line in html
    assert tr("en", "interp_label_provisional") in html
    assert "B2 baseline, DEV only." in html
    assert tr("en", "none_withheld") in html


def test_regression_markup_in_input_text_is_escaped() -> None:
    attack = "<script>alert(1)</script>"
    header = _header(
        case_id=f"case{attack}",
        bundle_notice=f"notice {attack}",
        warnings=[f"warning {attack}"],
        unmapped_residues=[f"B:3:{attack}"],
        input_sha256={f"pose{attack}.cif": "cd" * 32},
        peptide_chains=["B<b>"],
    )
    scored = _scored(f"B:7:{attack}")
    scored.flags.append('"><img src=x onerror=alert(1)>')
    withheld = _withheld(f'B:8:"{attack}')
    html = render_html(CaseResult(header=header, scored=[scored], withheld=[withheld]), "ko")

    assert "<script" not in html.lower()
    assert "<img" not in html.lower()
    assert "B&lt;b&gt;" in html
    assert html.count("&lt;script&gt;alert(1)&lt;/script&gt;") >= 7


@pytest.mark.parametrize("result", [_synthetic_result(), _evidence_only_result()])
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_report_is_self_contained(result: CaseResult, lang: str) -> None:
    html = render_html(result, lang).lower()

    assert "http://" not in html and "https://" not in html
    assert "<script" not in html
    for needle in ("<link", "<img", "<iframe", "@import", "url(", " src=", "javascript:"):
        assert needle not in html, needle
    assert "prefers-color-scheme: dark" in html and "@media print" in html


def test_tables_are_capped_with_a_note() -> None:
    total = MAX_TABLE_ROWS + 1
    rows = [_scored(f"B:{i}:ALA", 0.5) for i in range(1, total + 1)]
    header = _header(candidate_count=total + 1, scored_count=total)
    html = render_html(CaseResult(header=header, scored=rows, withheld=[_withheld()]), "en")

    assert html.count('class="bar"') == MAX_TABLE_ROWS
    note = tr("en", "capped_note", total=total, shown=MAX_TABLE_ROWS, file="contacts_scored.csv")
    assert note in html
    assert html.count("<strong>") == 1  # the withheld table is not capped
    # Equal p, k_label and distance: rows follow the residue number, so residue 501 is the one cut.
    assert f"B:{MAX_TABLE_ROWS}:ALA" in html and f"B:{total}:ALA" not in html


def test_unsupported_language_falls_back_to_korean() -> None:
    assert render_html(_synthetic_result(), "fr") == render_html(_synthetic_result(), "ko")
