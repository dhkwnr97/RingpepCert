"""Order the contacts for display and say what the numbers mean.

Nothing here computes or changes a result value. ``make_report_summary`` sorts the stored
lists, cuts them to the requested length and attaches sentences built from the header.

Ordering (a total order, so the output is the same for any input order)
------------------------------------------------------------------------
Scored contacts: ``p_contact`` descending; ties by ``k_label`` descending, then
``median_distance_A`` ascending, then peptide and receptor residue id.

Withheld contacts: ``status`` (unmapped, unscorable, withheld_by_policy: the order of the
``WithheldStatus`` literal), then ``k_label`` descending, ``median_distance_A`` ascending,
residue ids. A missing ``k_label`` or distance sorts after every present value. The
withheld order uses pose-support evidence only; it is not a ranking by probability,
because a withheld pair has none.

Residue ids compare as (chain, sequence number as an integer, insertion code, component),
so ``B:2:GLY`` comes before ``B:10:ALA``. An id that does not have that form sorts after
the ones that do, by its text.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from typing import get_args

from ..contracts import (
    CaseResult,
    ReportSummary,
    ResultHeader,
    ScoredContact,
    WithheldContact,
    WithheldStatus,
)
from .text import coded_label, fmt_angstrom, fmt_number, reason_text, resolve_lang, tr

_RESIDUE_ID = re.compile(r"^(?P<chain>.*):(?P<seq>-?\d+)(?P<ins>[^:]*):(?P<comp>[^:]*)$")
_STATUS_ORDER: dict[str, int] = {name: i for i, name in enumerate(get_args(WithheldStatus))}

ResidueSortKey = tuple[int, str, int, str, str]


def residue_sort_key(residue_id: str) -> ResidueSortKey:
    """Sort key of a residue id of the form ``chain:seq[ins]:comp`` (see the module docstring)."""
    match = _RESIDUE_ID.match(residue_id)
    if match is None:
        return (1, residue_id, 0, "", "")
    return (0, match["chain"], int(match["seq"]), match["ins"], match["comp"])


def _distance_key(value: float | None) -> float:
    """Ascending key for a distance; ``None`` and NaN go last (NaN would break the ordering)."""
    if value is None or math.isnan(value):
        return math.inf
    return float(value)


def sort_scored(rows: Iterable[ScoredContact]) -> list[ScoredContact]:
    """Scored contacts in report order: highest ``p_contact`` first."""
    return sorted(
        rows,
        key=lambda r: (
            -r.p_contact,
            -r.k_label,
            _distance_key(r.median_distance_A),
            residue_sort_key(r.peptide_residue_id),
            residue_sort_key(r.receptor_residue_id),
        ),
    )


def sort_withheld(rows: Iterable[WithheldContact]) -> list[WithheldContact]:
    """Withheld contacts in report order: by status, then by pose support."""
    return sorted(
        rows,
        key=lambda r: (
            _STATUS_ORDER.get(r.status, len(_STATUS_ORDER)),
            -r.k_label if r.k_label is not None else 1,
            _distance_key(r.median_distance_A),
            residue_sort_key(r.peptide_residue_id),
            residue_sort_key(r.receptor_residue_id),
        ),
    )


def engine_text(header: ResultHeader) -> str:
    """Engine name with its version when the input recorded one."""
    if header.engine_version:
        return f"{header.engine} ({header.engine_version})"
    return header.engine


def reason_count_items(by_reason: Mapping[str, int], lang: str) -> list[str]:
    """One text item per reason code: code, count and explanation (code only if unknown)."""
    items: list[str] = []
    for code, count in sorted(by_reason.items()):
        text = reason_text(code, lang)
        key = "reason_item_unknown" if text == code else "reason_item"
        items.append(tr(lang, key, code=code, count=count, text=text))
    return items


def interpretation_lines(header: ResultHeader, lang: str) -> list[str]:
    """Sentences for the chat reply: what the numbers mean, their scope and their limits.

    Every value in a sentence is copied from ``header``. The sentences state no performance
    number and no threshold, because the header carries none.

    What ``p_contact`` is, as worded here: for a candidate pair (minimum heavy-atom
    distance within the candidate radius in at least one pose), the probability that the
    same pair has a minimum heavy-atom distance within ``c_star_A`` in the experimental
    structure. The event is defined on the experimental structure; the conditioning set is
    the candidate pairs of the engine and condition the bundle was calibrated for. It is a
    statement about a residue pair, not about a pose and not about binding strength.
    """
    lang = resolve_lang(lang)
    h = header
    geometry = {
        "n_poses": h.n_poses,
        "c_star": fmt_angstrom(h.c_star_A),
        "radius": fmt_angstrom(h.candidate_radius_A),
    }
    lines: list[str] = []

    evidence_only = h.bundle_id is None
    if evidence_only:
        lines.append(tr(lang, "interp_evidence_only"))
        lines.append(tr(lang, "interp_support_counts", **geometry))
        lines.append(
            tr(lang, "interp_scope_evidence", engine=engine_text(h), condition=h.condition)
        )
    else:
        lines.append(tr(lang, "interp_p_contact", **geometry))
        lines.append(tr(lang, "interp_not_affinity"))
        if h.bundle_kind == "synthetic_fixture":
            lines.append(tr(lang, "interp_synthetic"))
        kind = coded_label(lang, "kind", h.bundle_kind)
        lines.append(tr(lang, "interp_bundle", bundle_id=h.bundle_id, kind=kind))
        if h.bundle_notice:
            lines.append(tr(lang, "interp_notice", notice=h.bundle_notice))
        lines.append(tr(lang, "interp_scope", engine=engine_text(h), condition=h.condition))
        if h.condition == "unknown":
            lines.append(tr(lang, "interp_condition_unknown"))
        basis = coded_label(lang, "label_basis", h.label_basis)
        lines.append(tr(lang, "interp_label_basis", label_basis=basis))
        if h.label_basis_detail:
            detail = "; ".join(f"{k}={v}" for k, v in sorted(h.label_basis_detail.items()))
            lines.append(tr(lang, "interp_label_basis_detail", detail=detail))
        if h.label_basis == "provisional":
            lines.append(tr(lang, "interp_label_provisional"))

    if h.roles_source == "inferred":
        lines.append(
            tr(
                lang,
                "interp_roles_inferred",
                peptide=", ".join(h.peptide_chains),
                receptor=", ".join(h.receptor_chains),
            )
        )

    counts = {
        "candidate": h.candidate_count,
        "scored": h.scored_count,
        "withheld": h.withheld_count,
    }
    if h.candidate_count == 0:
        lines.append(tr(lang, "interp_counts_empty", **geometry))
    elif evidence_only:
        lines.append(tr(lang, "interp_counts_evidence", **counts))
    elif h.withheld_count == 0:
        lines.append(tr(lang, "interp_counts_all_scored", **counts))
    else:
        lines.append(tr(lang, "interp_counts_split", **counts))
    if h.withheld_count > 0:
        lines.append(tr(lang, "interp_withheld_meaning"))
        if h.withheld_by_reason:
            reasons = " / ".join(reason_count_items(h.withheld_by_reason, lang))
            lines.append(tr(lang, "interp_withheld_reasons", reasons=reasons))
    if h.unmapped_residues:
        lines.append(tr(lang, "interp_unmapped", n=len(h.unmapped_residues)))

    agreement = h.pose_agreement
    if agreement.jaccard_median is not None:
        lines.append(
            tr(
                lang,
                "interp_pose_agreement",
                value=fmt_number(agreement.jaccard_median, 4, 2),
                n_pairs=agreement.n_pose_pairs,
                c_star=geometry["c_star"],
            )
        )
    lines.append(tr(lang, "interp_candidates_limit"))
    return lines


def make_report_summary(
    result: CaseResult,
    files: Mapping[str, str],
    *,
    top_n: int,
    withheld_n: int,
    lang: str,
) -> ReportSummary:
    """Header, the first ``top_n`` scored and ``withheld_n`` withheld contacts, and the reading notes.

    ``*_truncated`` is true exactly when the stored list is longer than what is returned,
    so a caller can tell "these are all" from "these are the first few". Negative limits
    are treated as zero.
    """
    n_scored = max(0, int(top_n))
    n_withheld = max(0, int(withheld_n))
    scored = sort_scored(result.scored)
    withheld = sort_withheld(result.withheld)
    return ReportSummary(
        header=result.header,
        scored=scored[:n_scored],
        scored_truncated=len(scored) > n_scored,
        withheld=withheld[:n_withheld],
        withheld_truncated=len(withheld) > n_withheld,
        files=dict(files),
        report_path=files.get("report.html"),
        interpretation=interpretation_lines(result.header, lang),
    )
