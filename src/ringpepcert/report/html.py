"""Render the human-readable report as one self-contained HTML file.

The file has inline CSS, no script and no external URL, so it opens from disk without a
network. Every value goes through Jinja2 autoescape; residue ids, case ids and bundle
notices are input text and may hold markup characters.

This module only formats. The single derived quantity is the width of the bar drawn next
to ``p_contact`` (``p_contact`` as a whole percent), which is decoration and is not shown
as a number.
"""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError

from ..contracts import CaseResult, ResultHeader, ScoredContact, WithheldContact
from ..errors import RingpepCertError
from .summary import engine_text, reason_count_items, sort_scored, sort_withheld
from .text import STRINGS, coded_label, fmt_angstrom, fmt_number, reason_text, resolve_lang, tr

TEMPLATE_DIR = Path(__file__).parent / "templates"
TEMPLATE_NAME = "report.html.j2"
MAX_TABLE_ROWS = 500  # rows shown per table; the CSV files always hold every row
MAX_UNMAPPED_SHOWN = 30


@lru_cache(maxsize=1)
def _environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _distance(value: float | None) -> str:
    if value is None or math.isnan(value):
        return ""
    return f"{value:.3f}"


def _support(lang: str, k: int | None, n_poses: int) -> str:
    return "" if k is None else tr(lang, "value_k_of_n", k=k, n=n_poses)


def _scored_view(row: ScoredContact, lang: str, n_poses: int) -> dict[str, Any]:
    return {
        "peptide": row.peptide_residue_id,
        "receptor": row.receptor_residue_id,
        # Stored with 6 decimals by the core; written without display rounding.
        "p": fmt_number(row.p_contact, 6, 3),
        "bar": max(0, min(100, round(100 * row.p_contact))),
        "k_label": _support(lang, row.k_label, n_poses),
        "k8": _support(lang, row.k8, n_poses),
        "min": _distance(row.min_distance_A),
        "median": _distance(row.median_distance_A),
        "rank1": _distance(row.rank1_distance_A),
        "flags": list(row.flags),
    }


def _withheld_view(row: WithheldContact, lang: str, n_poses: int) -> dict[str, Any]:
    return {
        "peptide": row.peptide_residue_id,
        "receptor": row.receptor_residue_id,
        "status": coded_label(lang, "status", row.status),
        "reasons": list(row.reason_codes),
        "k_label": _support(lang, row.k_label, n_poses),
        "k8": _support(lang, row.k8, n_poses),
        "median": _distance(row.median_distance_A),
    }


def _banner(h: ResultHeader, lang: str) -> dict[str, Any]:
    """The statement at the top of the page that says what kind of result this is."""
    if h.bundle_id is None:
        return {
            "kind": "evidence",
            "title": tr(lang, "banner_evidence_title"),
            "lines": [tr(lang, "banner_evidence_body")],
        }
    lines: list[str] = []
    if h.bundle_kind == "synthetic_fixture":
        kind, title = "synthetic", tr(lang, "banner_synthetic_title")
        lines.append(tr(lang, "banner_synthetic_body"))
    else:
        kind, title = "bundle", tr(lang, "banner_bundle_title")
    lines.append(
        tr(
            lang,
            "banner_bundle_line",
            bundle_id=h.bundle_id,
            kind=coded_label(lang, "kind", h.bundle_kind),
            label_basis=coded_label(lang, "label_basis", h.label_basis),
        )
    )
    if h.label_basis == "provisional":
        lines.append(tr(lang, "interp_label_provisional"))
    if h.bundle_notice:
        lines.append(tr(lang, "banner_notice", notice=h.bundle_notice))
    return {"kind": kind, "title": title, "lines": lines}


def _case_rows(h: ResultHeader, lang: str) -> list[tuple[str, str]]:
    t = STRINGS[lang]
    rows: list[tuple[str, str]] = [
        (t["row_case_id"], h.case_id),
        (t["row_engine"], engine_text(h)),
        (t["row_condition"], h.condition),
        (t["row_poses"], tr(lang, "value_poses", n=h.n_poses)),
        (t["row_peptide_chains"], ", ".join(h.peptide_chains)),
        (t["row_receptor_chains"], ", ".join(h.receptor_chains)),
        (t["row_roles_source"], coded_label(lang, "roles_source", h.roles_source)),
        (t["row_c_star"], tr(lang, "value_angstrom", value=fmt_angstrom(h.c_star_A))),
        (t["row_radius"], tr(lang, "value_angstrom", value=fmt_angstrom(h.candidate_radius_A))),
        (
            t["row_counts"],
            tr(
                lang,
                "value_counts",
                candidate=h.candidate_count,
                scored=h.scored_count,
                withheld=h.withheld_count,
            ),
        ),
    ]
    if h.bundle_engines:
        rows.append((t["row_supported_engines"], ", ".join(h.bundle_engines)))
    if h.bundle_conditions:
        rows.append((t["row_supported_conditions"], ", ".join(h.bundle_conditions)))
    if h.bundle_training:
        keys = (
            "arm",
            "seed",
            "dev_cases_in_table",
            "n_groups",
            "n_rows",
            "oof_brier",
            "selected_penalty",
        )
        summary = ", ".join(f"{k}={h.bundle_training[k]}" for k in keys if k in h.bundle_training)
        if summary:
            rows.append((t["row_training"], summary))
    if h.unmapped_residues:
        shown = h.unmapped_residues[:MAX_UNMAPPED_SHOWN]
        more = len(h.unmapped_residues) - len(shown)
        key = "value_unmapped_more" if more else "value_unmapped"
        text = tr(lang, key, n=len(h.unmapped_residues), ids=", ".join(shown), more=more)
        rows.append((t["row_unmapped"], text))
    agreement = h.pose_agreement
    if agreement.jaccard_median is not None:
        value = tr(
            lang,
            "value_agreement",
            value=fmt_number(agreement.jaccard_median, 4, 2),
            n_pairs=agreement.n_pose_pairs,
        )
    else:
        value = tr(lang, "value_agreement_none", note=agreement.note or t["value_missing"])
    rows.append((t["row_pose_agreement"], value))
    rows += [
        (t["row_tool_version"], h.tool_version),
        (t["row_run_id"], h.run_id),
        (t["row_created"], h.created),
    ]
    return rows


def _legend(result: CaseResult, lang: str) -> list[tuple[str, str]]:
    """Each reason code or flag that occurs in the result, with its explanation ("" if unknown)."""
    codes = set(result.header.withheld_by_reason)
    for scored in result.scored:
        codes.update(scored.flags)
    for withheld in result.withheld:
        codes.update(withheld.reason_codes)
    legend: list[tuple[str, str]] = []
    for code in sorted(codes):
        text = reason_text(code, lang)
        legend.append((code, "" if text == code else text))
    return legend


def _reading_notes(h: ResultHeader, lang: str) -> tuple[list[str], list[str]]:
    geometry = {
        "n_poses": h.n_poses,
        "c_star": fmt_angstrom(h.c_star_A),
        "radius": fmt_angstrom(h.candidate_radius_A),
    }
    evidence_only = h.bundle_id is None
    howto = [tr(lang, "howto_rows")]
    if evidence_only:
        howto.append(tr(lang, "howto_p_evidence"))
    else:
        howto.append(tr(lang, "howto_p", **geometry))
        if h.bundle_kind == "synthetic_fixture":
            howto.append(tr(lang, "howto_p_synthetic"))
    howto += [
        tr(lang, "howto_k", **geometry),
        tr(lang, "howto_distances", **geometry),
        tr(lang, "howto_rounding"),
        tr(lang, "howto_withheld"),
        tr(lang, "howto_files"),
    ]
    if evidence_only:
        limits = [tr(lang, "limit_evidence")]
    else:
        limits = [
            tr(lang, "limit_affinity"),
            tr(lang, "limit_pose", **geometry),
            tr(lang, "limit_scope"),
        ]
    limits += [
        tr(lang, "limit_candidates", **geometry),
        tr(lang, "limit_recall"),
        tr(lang, "limit_agreement"),
        tr(lang, "limit_atoms"),
    ]
    return howto, limits


def _capped_note(lang: str, total: int, file_name: str) -> str:
    if total <= MAX_TABLE_ROWS:
        return ""
    return tr(lang, "capped_note", total=total, shown=MAX_TABLE_ROWS, file=file_name)


def _context(result: CaseResult, lang: str) -> dict[str, Any]:
    h = result.header
    scored = sort_scored(result.scored)
    withheld = sort_withheld(result.withheld)
    howto, limits = _reading_notes(h, lang)
    reason_counts = ""
    if h.withheld_by_reason:
        items = " / ".join(reason_count_items(h.withheld_by_reason, lang))
        reason_counts = tr(lang, "withheld_reason_counts", reasons=items)
    return {
        "lang": lang,
        "t": STRINGS[lang],
        "case_id": h.case_id,
        "banner": _banner(h, lang),
        "case_rows": _case_rows(h, lang),
        "warnings": list(h.warnings),
        "scored_rows": [_scored_view(r, lang, h.n_poses) for r in scored[:MAX_TABLE_ROWS]],
        "scored_capped": _capped_note(lang, len(scored), "contacts_scored.csv"),
        "scored_note": (
            tr(lang, "banner_synthetic_title") if h.bundle_kind == "synthetic_fixture" else ""
        ),
        "withheld_rows": [_withheld_view(r, lang, h.n_poses) for r in withheld[:MAX_TABLE_ROWS]],
        "withheld_capped": _capped_note(lang, len(withheld), "contacts_withheld.csv"),
        "withheld_reason_counts": reason_counts,
        "legend": _legend(result, lang),
        "howto": howto,
        "limits": limits,
        "bundle_sha256": h.bundle_sha256 or "",
        "input_hashes": sorted(h.input_sha256.items()),
        "footer": tr(lang, "footer", tool_version=h.tool_version, run_id=h.run_id),
    }


def render_html(result: CaseResult, lang: str) -> str:
    """Return the report of one run as a complete HTML document in ``lang`` (English).

    An unsupported language falls back to Korean. The tables show at most
    ``MAX_TABLE_ROWS`` rows each and say so when rows were left out.
    """
    lang = resolve_lang(lang)
    try:
        template = _environment().get_template(TEMPLATE_NAME)
        return template.render(**_context(result, lang))
    except TemplateError as exc:
        raise RingpepCertError(
            "internal_error",
            f"cannot render the HTML report: {type(exc).__name__}: {exc}",
            hint="Reinstall the tool; the report template is missing or damaged.",
            path=str(TEMPLATE_DIR / TEMPLATE_NAME),
        ) from exc
