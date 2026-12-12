"""The three operations of the tool. The CLI and the MCP server only call these.

``validate_case`` -> ``analyze_case`` -> ``get_report``. Numbers are computed here and
nowhere else; callers pass results through unchanged.

Rules the texts in this module keep (they are read by a person or by a calling model):

* a reason is stated only when it is the real one. "No bundle covers this engine" is
  said only when no installed bundle lists the engine; a bundle that was excluded for its
  condition or for a missing input, and a bundle file that was refused, are named as such;
* nothing here says that a calibration exists. Whether a probability is calibrated on real
  data is a property of the model bundle (``bundle_kind``, ``notice``), not of the tool;
* the condition of a prediction (what was given to the engine) is never assumed. It comes
  from ``case.json`` or from the caller's ``condition`` argument, else it is ``unknown``.
"""

from __future__ import annotations

import contextlib
import logging
import tomllib
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .contracts import (
    FLAG_ROLES_INFERRED,
    REASON_NO_COMPATIBLE_BUNDLE,
    Bundle,
    BundleRef,
    CaseManifest,
    CaseResult,
    ErrorItem,
    Question,
    ReportSummary,
    ResultHeader,
    Roles,
    RunStatus,
    ValidationResult,
)
from .errors import RingpepCertError
from .geometry import build_mapped_case, featurize, pose_agreement, unmapped_components
from .io.case import chain_table, input_notes, load_case, summaries_usable
from .io.discover import detect_engine, discover
from .io.paths import is_inside, resolve_allowed
from .io.roles import attached_components, check_roles, closures_from_links, infer_roles
from .names import (
    CANDIDATE_RADIUS_A,
    DEFAULT_OUTPUT_DIRNAME,
    EVIDENCE_ONLY_C_STAR_A,
    PACKAGE_NAME,
    SCHEMA_RESULT,
    TOOL_NAME,
)
from .predict import (
    bundle_refs,
    choose_bundle,
    compatibility,
    get_bundle,
    list_bundles,
    rejected_bundles,
    same_kind_alternatives,
    score_pairs,
    split_scored_withheld,
)
from .report.html import render_html
from .report.summary import make_report_summary
from .report.tables import RESULT_FILES, write_tables
from .runs import StateStore, new_run_id, read_json, write_json_atomic
from .settings import Settings
from .types import LoadedCase

ProgressFn = Callable[[int, int, str], None]

logger = logging.getLogger(__name__)

_UNREADABLE = {
    "path_not_allowed",
    "path_not_found",
    "manifest_missing",
    "manifest_invalid",
    "pose_count",
}
_UNREADABLE |= {"pose_unreadable", "summary_unreadable"}

# What reading a stored JSON document can raise when the file is damaged or was written by
# another version: I/O errors, text that is not JSON or does not fit the schema (pydantic's
# ValidationError is a ValueError), and brackets nested too deeply for the parser.
_STORED_UNREADABLE = (OSError, ValueError, RecursionError)

CONDITION_UNKNOWN = "unknown"
# Plain words for condition names that a shipped bundle lists, so that the declare_condition
# question can be put to a person as it is. A name without an entry is shown as written.
# USER DECISION POINT: the wording of what each condition means.
CONDITION_MEANINGS: dict[str, str] = {
    "holo_receptor_template_given": (
        "an experimentally determined structure of the receptor in a peptide-bound (holo) "
        "form was given to the prediction engine as a template"
    ),
    CONDITION_UNKNOWN: (
        "anything else (for example no template, or a predicted receptor model), or the user "
        "does not know; the analysis is then evidence-only (no probabilities)"
    ),
}
_MAX_CONDITION_CHARS = 80
_MAX_REFUSED_WARNINGS = 10  # a folder of broken files must not bury the other warnings

# The one rule for a case that can be analysed but not scored (status "unsupported" with a
# case_handle). The server instructions, the validate_case tool description and the skill
# state the same rule; tests/e2e/test_mcp_inprocess.py compares the four texts.
UNSUPPORTED_NEXT_STEP = (
    "Tell the user that no probabilities exist for this input (the reason is in warnings), then "
    "continue with analyze_case and get_report and present the result as evidence-only."
)
_EVIDENCE_ONLY_OFFER = (
    "analyze_case can still produce an evidence-only table (pose-support counts and distances) "
    "without probabilities."
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _blank_to_none(text: str | None) -> str | None:
    """An optional text argument that is empty or blank means "not given".

    Hosts fill optional string arguments with ``""``. Taken literally, an empty
    ``bundle_id`` named a bundle that does not exist and an empty ``request_id`` was a
    request of its own (a second run folder), while an empty ``output_dir`` was ignored.
    """
    if text is None:
        return None
    stripped = str(text).strip()
    return stripped or None


# --------------------------------------------------------------------------- validate: pieces


def _roles_question(result: ValidationResult) -> Question:
    options = [
        f"{c.chain_id}: {c.kind}, {c.n_residues} residues, {c.n_heavy_atoms} heavy atoms, "
        f"{c.sequence_preview}"
        for c in result.chains
    ]
    return Question(
        id="declare_roles",
        text="Which chain(s) are the cyclic peptide and which are the receptor?",
        options=options,
        how_to_answer=(
            "Call validate_case again with peptide_chains=[...] and receptor_chains=[...] "
            "(chain ids)."
        ),
    )


def _chain_ids(values: Sequence[str] | None) -> list[str]:
    """Chain ids as given, without blanks and repeats (order kept)."""
    cleaned = [v.strip() for v in values or () if isinstance(v, str) and v.strip()]
    return list(dict.fromkeys(cleaned))


def _roles_arguments(
    peptide_chains: Sequence[str] | None, receptor_chains: Sequence[str] | None
) -> tuple[Roles | None, RingpepCertError | None]:
    """Roles from the caller's chain lists: ``(roles, None)``, ``(None, problem)`` or ``(None, None)``.

    The problem is returned, not raised, so that the caller can read the case first: the
    reply to a wrong answer then carries the chain list and the question again, which is
    what the caller needs to correct the answer.
    """
    peptide, receptor = _chain_ids(peptide_chains), _chain_ids(receptor_chains)
    if not peptide and not receptor:
        return None, None
    if not (peptide and receptor):
        missing = "receptor_chains" if peptide else "peptide_chains"
        return None, RingpepCertError(
            "roles_invalid",
            f"peptide_chains and receptor_chains must be given together; {missing} is missing",
            hint="Pass both lists of chain ids, taken from the chains list.",
        )
    both = sorted(set(peptide) & set(receptor))
    if both:
        return None, RingpepCertError(
            "roles_invalid",
            f"chain(s) {', '.join(both)} given as both peptide and receptor",
            hint="A chain can have only one role.",
        )
    try:
        return Roles(peptide_chains=peptide, receptor_chains=receptor, source="arguments"), None
    except ValueError as exc:
        # Not reachable after the checks above; kept so that a later rule of Roles still
        # gives a plain sentence and not the multi-line text of the validation library.
        errors = getattr(exc, "errors", None)
        message = str(errors()[0]["msg"]) if callable(errors) else str(exc)
        return None, RingpepCertError(
            "roles_invalid",
            message.removeprefix("Value error, "),
            hint="A chain can have only one role.",
        )


def _bundle_inputs(case: LoadedCase, roles: Roles) -> dict[str, bool]:
    """What the case provides, as a model bundle's ``required_inputs`` are checked.

    ``has_summaries`` means usable for ranking (every pose has a finite ranking score),
    not "summary files are listed": a bundle that needs the ranking would otherwise be
    called compatible and then find its feature empty in every row.
    """
    return {
        "has_summaries": summaries_usable(case),
        "has_closures": bool(roles.closures),
        "has_full_data": case.manifest.full_data_sample_0 is not None,
    }


def _condition_argument(text: str | None, installed: Iterable[Bundle]) -> str | None:
    """The caller's ``condition`` argument as it is stored, or ``None`` when not given.

    White space is collapsed. A value that equals a condition of an installed bundle (or
    ``unknown``) up to letter case is written the way the bundle writes it, because a
    bundle's condition list is compared exactly and a typed answer should not miss it by
    a capital letter. Any other text is kept: it is the caller's statement about the run.
    """
    value = _blank_to_none(text)
    if value is None:
        return None
    value = " ".join(value.split())
    if len(value) > _MAX_CONDITION_CHARS or not value.isprintable():
        raise RingpepCertError(
            "manifest_invalid",
            f"condition must be a short name (at most {_MAX_CONDITION_CHARS} characters)",
            hint="Pass one of the options of the declare_condition question exactly as written, "
            f"or {CONDITION_UNKNOWN!r}.",
        )
    known = [CONDITION_UNKNOWN]
    known += [c for bundle in installed for c in bundle.conditions if c != "*"]
    return next((name for name in known if name.casefold() == value.casefold()), value)


def _helpful_conditions(
    installed: Iterable[Bundle], engine: str, inputs: dict[str, bool]
) -> list[str]:
    """Conditions under which an installed bundle could score this case, sorted.

    A condition is listed when some bundle names the case's engine, lists that condition,
    and has every input it requires. These are the answers to "what was given to the
    engine?" that would change the result from evidence-only to probabilities; a bundle
    that would stay excluded for another reason does not add an option.
    """
    out: set[str] = set()
    for bundle in installed:
        if engine not in bundle.engines:
            continue
        for condition in bundle.conditions:
            if condition in ("*", CONDITION_UNKNOWN):
                continue
            if compatibility(bundle, engine=engine, condition=condition, **inputs) is None:
                out.add(condition)
    return sorted(out)


def _condition_question(engine: str, conditions: list[str]) -> Question:
    options = [*conditions, CONDITION_UNKNOWN]
    meanings = "; ".join(
        f"{name} = {CONDITION_MEANINGS[name]}" for name in options if name in CONDITION_MEANINGS
    )
    return Question(
        id="declare_condition",
        text=(
            "What was given to the prediction engine for this run? An installed model bundle "
            f"for engine {engine!r} applies only to the condition(s) listed in the options. The "
            "input files do not record the condition and the tool does not assume one."
            + (f" Options: {meanings}." if meanings else "")
        ),
        options=options,
        how_to_answer=(
            "Call validate_case again with the same arguments plus condition set to one of the "
            f"options, exactly as written. With condition={CONDITION_UNKNOWN!r} the analysis is "
            "evidence-only (no probabilities)."
        ),
    )


def _condition_notes(condition: str, source: str, installed: Iterable[Bundle]) -> list[str]:
    """What is recorded about the condition, when the reader has to know it.

    Only facts about this input are stated: that no condition is declared, or who declared
    it. No sentence says for which condition a calibration exists; that is the bundle's
    statement (its ``conditions`` and ``notice``), which reaches the user with the run.
    """
    if source == "argument":
        if condition == CONDITION_UNKNOWN:
            return [
                "The condition of this prediction (what was given to the engine) was declared as "
                "unknown, so a model bundle that is restricted to a condition is not applied."
            ]
        return [
            f"The condition {condition!r} was declared by the caller (condition argument); the "
            "input files do not record it. Which model bundle applies to this input rests on "
            "that declaration."
        ]
    if condition != CONDITION_UNKNOWN:
        return []
    text = (
        "The input does not declare the condition of the prediction (what was given to the "
        "engine, for example an experimental receptor template); it is recorded as unknown."
    )
    if any("*" not in bundle.conditions for bundle in installed):
        text += (
            " A model bundle that is restricted to a condition is not applied to an input whose "
            "condition is unknown."
        )
    return [text]


def _refused_warnings(refused: Sequence[tuple[Path, ErrorItem]]) -> list[str]:
    """One sentence per bundle file that was refused: the file, the reason, the next action."""
    out = []
    for path, item in refused[:_MAX_REFUSED_WARNINGS]:
        hint = f" {item.hint}" if item.hint else ""
        out.append(
            f"A model bundle file was refused and is not used ({path.name}): {item.message}.{hint}"
        )
    more = len(refused) - _MAX_REFUSED_WARNINGS
    if more > 0:
        out.append(
            f"{more} more model bundle file(s) were refused; the command "
            f"'{PACKAGE_NAME} bundles' lists all of them."
        )
    return out


def _no_bundle_reason(
    engine: str, refs: Sequence[BundleRef], refused: Sequence[tuple[Path, ErrorItem]]
) -> str:
    """Why no model bundle scores this case, in one or two sentences. Only real reasons.

    * a bundle lists the engine: it was excluded for its condition or for a missing
      input, and ``why_not`` says which. The engine is covered, so it is not blamed;
    * no bundle lists the engine and a bundle file was refused: the refused file may be
      the bundle for this engine, so the refusal is named first;
    * otherwise: no installed bundle covers the engine.
    """
    names = ", ".join(path.name for path, _item in refused)
    for_engine = [ref for ref in refs if engine in ref.engines]
    if for_engine:
        why = "; ".join(f"{ref.bundle_id}: {ref.why_not}" for ref in for_engine)
        text = f"No installed model bundle can score this case ({why})."
        if refused:
            text += f" In addition, {len(refused)} bundle file(s) were refused: {names}."
        return text
    if refused:
        return (
            f"No model bundle could be used: {len(refused)} bundle file(s) were refused "
            f"({names}), and no other installed bundle covers engine {engine!r}."
        )
    return f"No installed model bundle covers engine {engine!r}."


def _probability_advice(
    engine: str,
    refs: Sequence[BundleRef],
    refused: Sequence[tuple[Path, ErrorItem]],
    condition_source: str,
) -> str:
    """What would have to change for a probability, as a sentence for ``next_step``; may be empty.

    The advice names the missing piece that ``why_not`` reports (``predict.bundle.compatibility``
    words a condition mismatch with "condition(s)" and a missing input with "input(s)").
    """
    reasons = [ref.why_not or "" for ref in refs if engine in ref.engines]
    advice = []
    if any("condition(s)" in why for why in reasons):
        if condition_source == "manifest":
            advice.append(
                "the installed bundle applies to another condition than the one case.json "
                "declares; correct condition in case.json only if that declaration is wrong"
            )
        elif condition_source == "argument":
            advice.append(
                "the installed bundle applies to another condition than the one declared; call "
                "validate_case again with another condition only if the declaration was wrong"
            )
        else:
            advice.append(
                "if the user knows what was given to the prediction engine, call validate_case "
                "again with the condition argument"
            )
    if any("input(s)" in why for why in reasons):
        advice.append(
            "add the input files the bundle needs (named in warnings) to the input folder and "
            "call validate_case again"
        )
    if refused:
        advice.append("repair or reinstall the refused bundle file(s) named in warnings")
    return f" Probabilities would need a change: {'; '.join(advice)}." if advice else ""


def _alternatives_warning(chosen: str, kind: str, others: Sequence[str]) -> str:
    return (
        f"Several compatible model bundles of kind {kind} are installed. {chosen} was chosen "
        "because its id comes first in text order, which need not be the newest one. Not "
        f"chosen: {', '.join(others)}. Pass bundle_id to select another."
    )


# --------------------------------------------------------------------------- validate_case


def validate_case(
    path: str,
    *,
    settings: Settings,
    peptide_chains: Sequence[str] | None = None,
    receptor_chains: Sequence[str] | None = None,
    case_choice: str | None = None,
    condition: str | None = None,
) -> ValidationResult:
    """Check an input folder (or ``case.json``) and issue a ``case_handle``. Never raises for input problems.

    ``condition`` states what was given to the prediction engine (for example
    ``holo_receptor_template_given``). It is used only when the manifest's condition is
    ``unknown`` and is stored in the case record, so the handle changes with it. The tool
    never assumes a condition: when an installed bundle for the case's engine would score
    the case under a condition it lists and the condition is neither declared in the
    manifest nor given here, the result is ``needs_input`` with a ``declare_condition``
    question. ``condition="unknown"`` is an answer too; the case is then evidence-only.
    """
    result = ValidationResult(status="input_unreadable")
    try:
        case_choice = _blank_to_none(case_choice)
        resolved = resolve_allowed(path, settings)
        # The cases are listed without opening a pose file; the engine is read below,
        # from the one case that is going to be loaded. Cases that are listed for the
        # user to choose from, and cases that are not chosen, are never opened.
        found = discover(resolved, detect_engines=False)
        result.warnings.extend(found.notes)
        manifests = found.manifests
        if not manifests:
            raise RingpepCertError(
                "manifest_missing",
                f"no case.json and no recognisable set of five pose files under {resolved}",
                hint="Point to a folder that holds five pose mmCIF files (for Protenix: "
                "*_sample_0.cif ... *_sample_4.cif) or a case.json that lists them.",
                path=str(resolved),
            )
        if len(manifests) > 1:
            ids = [m.case_id for m, _ in manifests]
            picked = [(m, d) for m, d in manifests if m.case_id == case_choice]
            if not picked:
                if case_choice is not None:
                    # Without this entry the same question came back with nothing that
                    # said the answer had been rejected.
                    result.errors.append(
                        ErrorItem(
                            code="manifest_missing",
                            message=f"{case_choice!r} is not one of the {len(ids)} cases found "
                            "under this path",
                            hint="Use one of the options of the choose_case question, exactly as "
                            "written.",
                            path=str(resolved),
                        )
                    )
                result.status = "needs_input"
                result.questions.append(
                    Question(
                        id="choose_case",
                        text=f"The folder holds {len(ids)} cases. Which one should be analysed?",
                        options=ids,
                        how_to_answer="Call validate_case again with case_choice set to one of the "
                        "options.",
                    )
                )
                result.next_step = (
                    "Ask the user which case to analyse, then call validate_case with case_choice."
                )
                return result
            manifests = picked
        elif case_choice is not None and manifests[0][0].case_id != case_choice:
            result.warnings.append(
                f"case_choice {case_choice!r} was not used: the path holds one case, "
                f"{manifests[0][0].case_id!r}."
            )
        manifest, base_dir = manifests[0]
        manifest = detect_engine(manifest, base_dir)

        installed = [bundle for bundle, _digest, _path in list_bundles(settings)]
        declared = _condition_argument(condition, installed)
        condition_source = "undeclared" if manifest.condition == CONDITION_UNKNOWN else "manifest"
        if declared is not None:
            if manifest.condition == CONDITION_UNKNOWN:
                manifest = manifest.model_copy(update={"condition": declared})
                condition_source = "argument"
            elif declared != manifest.condition:
                result.warnings.append(
                    f"The condition argument {declared!r} was not used: case.json declares "
                    f"condition {manifest.condition!r}. Change case.json if that is wrong."
                )

        override, roles_problem = _roles_arguments(peptide_chains, receptor_chains)
        case = load_case(manifest, base_dir, roles_override=override)
        result.case_id = manifest.case_id
        result.case_dir = str(base_dir)
        result.engine = manifest.engine
        result.engine_version = manifest.engine_version
        result.condition = manifest.condition
        result.n_poses = len(case.poses)
        result.chains = chain_table(case)
        if roles_problem is not None:
            # Raised only now, so that the reply carries the chains and the question.
            raise roles_problem
        result.warnings.extend(input_notes(case))

        links = case.poses[0].links
        roles = case.roles or infer_roles(result.chains, links)
        if roles is None:
            result.status = "needs_input"
            result.questions.append(_roles_question(result))
            result.next_step = (
                "Ask the user for the peptide and receptor chain ids, then call validate_case "
                "again."
            )
            return result
        check_roles(roles, result.chains)
        if not roles.closures:
            # Ring closures come from the bonds the pose file declares, never from distances.
            roles = roles.model_copy(
                update={"closures": closures_from_links(links, roles, result.chains)}
            )
        attached = attached_components(links, roles, result.chains)
        if attached:
            result.warnings.append(
                "Non-polymer component(s) covalently attached to the peptide are not analysed as "
                f"peptide residues: {', '.join(attached)}. To include one, pass its chain id in "
                "peptide_chains."
            )
        result.roles = roles
        for chain in result.chains:
            if chain.chain_id in roles.peptide_chains:
                chain.role = "peptide"
            elif chain.chain_id in roles.receptor_chains:
                chain.role = "receptor"
        if roles.source == "inferred":
            result.warnings.append(
                "Chain roles were inferred from the covalent links and chain lengths in the pose, "
                "not declared. Tell the user which chains were taken as peptide and receptor; if "
                "that is wrong, call validate_case with explicit chain ids."
            )
        result.warnings.extend(_condition_notes(manifest.condition, condition_source, installed))

        inputs = _bundle_inputs(case, roles)
        refused = rejected_bundles(settings)
        result.warnings.extend(_refused_warnings(refused))
        result.bundles = bundle_refs(
            settings, engine=manifest.engine, condition=manifest.condition, **inputs
        )
        result.default_bundle = choose_bundle(None, result.bundles)

        if result.default_bundle is None and condition_source == "undeclared":
            helpful = _helpful_conditions(installed, manifest.engine, inputs)
            if helpful:
                # No handle is issued: analysing now would settle for evidence-only without
                # the user having been asked. "unknown" is one of the answers.
                result.status = "needs_input"
                result.questions.append(_condition_question(manifest.engine, helpful))
                result.next_step = (
                    "Ask the user what was given to the prediction engine (show the options), "
                    "then call validate_case again with the same arguments plus condition. Do "
                    "not choose a condition yourself."
                )
                return result

        record = {
            "schema": "ringpepcert.case_record.v1",
            "manifest": manifest.model_dump(mode="json"),
            "base_dir": str(base_dir),
            "roles": roles.model_dump(mode="json"),
            "input_sha256": case.input_sha256,
            # Who stated the condition in the manifest above: "manifest" (case.json),
            # "argument" (the caller) or "undeclared" (it is unknown and nobody was asked).
            "condition_source": condition_source,
        }
        result.case_handle = StateStore(settings.state_dir).save_case(record)
        if result.default_bundle is None:
            result.status = "unsupported"
            result.warnings.append(
                f"{_no_bundle_reason(manifest.engine, result.bundles, refused)} "
                f"{_EVIDENCE_ONLY_OFFER}"
            )
            result.next_step = UNSUPPORTED_NEXT_STEP + _probability_advice(
                manifest.engine, result.bundles, refused, condition_source
            )
        else:
            result.status = "supported"
            others = same_kind_alternatives(result.bundles, result.default_bundle)
            if others:
                kind = next(
                    ref.bundle_kind
                    for ref in result.bundles
                    if ref.bundle_id == result.default_bundle
                )
                result.warnings.append(_alternatives_warning(result.default_bundle, kind, others))
            result.next_step = "Call analyze_case with the case_handle."
        return result
    except RingpepCertError as exc:
        result.errors.append(exc.item)
        if exc.item.code == "roles_invalid":
            result.status = "needs_input"
            if result.chains:
                result.questions.append(_roles_question(result))
            result.next_step = (
                "Fix the chain ids (see the chains list) and call validate_case again."
            )
        else:
            result.status = "input_unreadable" if exc.item.code in _UNREADABLE else "unsupported"
            result.next_step = (
                exc.item.hint or "Fix the reported problem and call validate_case again."
            )
        return result
    except Exception as exc:  # same last line of defence as in analyze_case
        logger.exception("validate_case failed with an unexpected error")
        result.errors.append(
            ErrorItem(code="internal_error", message=f"{type(exc).__name__}: {exc}")
        )
        result.status = "unsupported"
        result.case_handle = None
        result.next_step = "Report this error."
        return result


# --------------------------------------------------------------------------- analyze: pieces


def _status_from_result(
    result: CaseResult, files: dict[str, str], *, reused: bool, notes: Sequence[str] = ()
) -> RunStatus:
    """The RunStatus of a stored result.

    ``completed`` means: a model bundle was used and every candidate pair has a
    probability. With zero candidate pairs that sentence is true for a bundle run (there
    is no pair without a probability) and the run carries the "result is empty" warning.
    A run without a bundle is ``partial`` whatever the counts are: 0 scored of 0
    candidates must not read as a completed probability run.
    """
    h = result.header
    complete = h.bundle_id is not None and h.scored_count == h.candidate_count
    next_step = (
        f"Call get_report with run_id={h.run_id!r} and report its content to the user as given."
    )
    if h.bundle_id is None:
        next_step += " This run is evidence-only: present it without probabilities."
    return RunStatus(
        status="completed" if complete else "partial",
        run_id=h.run_id,
        case_handle=h.case_handle,
        bundle_id=h.bundle_id,
        bundle_kind=h.bundle_kind,
        label_basis=h.label_basis,
        candidate_count=h.candidate_count,
        scored_count=h.scored_count,
        withheld_count=h.withheld_count,
        run_dir=str(Path(files["result.json"]).parent) if "result.json" in files else None,
        report_path=files.get("report.html"),
        files=files,
        reused=reused,
        warnings=[*h.warnings, *notes],
        next_step=next_step,
    )


def _existing_files(run_dir: Path) -> dict[str, str]:
    return {name: str(run_dir / name) for name in RESULT_FILES if (run_dir / name).is_file()}


def _stored_report_lang(run_dir: Path) -> str | None:
    """Language the stored report.html was written in, when run.json records it."""
    try:
        record: Any = read_json(run_dir / "run.json")
    except _STORED_UNREADABLE:
        return None
    lang = record.get("report_lang") if isinstance(record, dict) else None
    return lang if isinstance(lang, str) and lang else None


def _reusable_run(
    store: StateStore,
    run_id: str,
    *,
    case_handle: str,
    bundle_sha256: str | None,
    output_parent: Path | None,
    lang: str,
) -> RunStatus | None:
    """The finished run as a RunStatus if it still answers this request, else ``None``.

    The request record matches on (case handle, bundle id, request id) only. A stored run
    is returned instead of a new computation only if, in addition:

    * its result can be read and fits the present result schema. A damaged result, or
      one written by a version with another schema, is not an answer; without this check
      the same request failed on every call;
    * it was computed with the same bundle content (SHA-256 of the bundle file) and by
      the same tool version. A bundle can be replaced under its id, and the state folder
      outlives an upgrade; the stored numbers would then be stale without any sign;
    * when the caller names an ``output_dir``: the run folder lies directly in it.
      Returning a run stored elsewhere would report success for a folder that was never
      written.

    ``None`` makes the caller compute a new run; registering it points the request at the
    new run. Stored files are never rewritten, so a report in another language than the
    present setting is returned as it is, with a note.
    """
    try:
        run_dir = store.run_dir(run_id)
        stored = CaseResult.model_validate(read_json(run_dir / "result.json"))
        parent = run_dir.resolve().parent
    except (RingpepCertError, *_STORED_UNREADABLE) as exc:
        logger.warning(
            "the stored result of run %s cannot be reused (%s); computing a new run",
            run_id,
            type(exc).__name__,
        )
        return None
    header = stored.header
    if (
        header.case_handle != case_handle
        or header.bundle_sha256 != bundle_sha256
        or header.schema_version != SCHEMA_RESULT
        or header.tool_version != __version__
    ):
        logger.info(
            "run %s was made with another bundle content or tool version; computing a new run",
            run_id,
        )
        return None
    if output_parent is not None and not (
        is_inside(parent, output_parent) and is_inside(output_parent, parent)
    ):
        return None
    notes = []
    stored_lang = _stored_report_lang(run_dir)
    if stored_lang is not None and stored_lang != lang:
        notes.append(
            f"The stored report.html of this run is written in language {stored_lang!r}; the "
            f"present language setting is {lang!r}. Stored files are never rewritten: pass a new "
            "request_id to write a run folder with a report in the present language."
        )
    return _status_from_result(stored, _existing_files(run_dir), reused=True, notes=notes)


def _checkout_root() -> Path | None:
    """Root of the source checkout this module runs from, or ``None`` for an installed package.

    The checkout is the nearest folder above the package that holds a ``pyproject.toml``
    whose project name is this package. An installed package has no such file above it,
    so nothing in ``_make_run_dir`` changes for a user.
    """
    here = Path(__file__).resolve()
    for parent in here.parents[1:5]:
        try:
            with (parent / "pyproject.toml").open("rb") as fh:
                project = tomllib.load(fh).get("project")
        except (OSError, ValueError):  # no such file, or not TOML
            continue
        if isinstance(project, dict) and project.get("name") == PACKAGE_NAME:
            return parent
    return None


def _make_run_dir(
    run_id: str, output_parent: Path | None, settings: Settings, base_dir: Path
) -> tuple[Path, str | None]:
    """Create the run folder and return it with an optional warning.

    Order: the caller's output folder (already checked against the allowed folders); else
    the configured output root; else ``<input>/ringpepcert_out``. Only the last one falls
    back, to ``<home>/RingpepCert/runs``, when it cannot be written, because the caller did
    not ask for a specific place. The fallback is chosen by the tool, not taken from chat
    text, so the allowed folders (which bound the paths a caller passes) do not apply to it.

    Development guard, default branch only: in a source checkout the folder
    ``<checkout>/data/raw`` holds the raw data and is read-only by project rule. An input
    below it gets its run folder under ``<checkout>/results/runs`` instead of next to the
    input, with a warning. An installed package has no checkout (see ``_checkout_root``).
    """
    # (folder, why it is not next to the input); None = the place that was asked for.
    candidates: list[tuple[Path, str | None]]
    if output_parent is not None:
        candidates = [(output_parent / run_id, None)]
    elif settings.output_root is not None:
        candidates = [(settings.output_root / run_id, None)]
    else:
        why = "The input folder is not writable"
        checkout = _checkout_root()
        raw = (checkout / "data" / "raw").resolve() if checkout is not None else None
        if checkout is not None and raw is not None and is_inside(base_dir.resolve(), raw):
            why = f"The input lies under {raw}, which is kept read-only in this source checkout"
            candidates = [(checkout / "results" / "runs" / run_id, why)]
        else:
            candidates = [(base_dir / DEFAULT_OUTPUT_DIRNAME / run_id, None)]
        with contextlib.suppress(RuntimeError, OSError):  # no home folder: no fallback
            candidates.append((Path.home() / TOOL_NAME / "runs" / run_id, why))
    last: OSError | None = None
    for run_dir, why_elsewhere in candidates:
        try:
            run_dir.mkdir(parents=True, exist_ok=False)
        except OSError as exc:
            last = exc
            continue
        note = (
            f"{why_elsewhere}; results were written to {run_dir} instead."
            if why_elsewhere is not None
            else None
        )
        return run_dir, note
    raise RingpepCertError(
        "output_not_writable",
        f"cannot create the run folder: {last}",
        hint="Pass output_dir pointing to a writable folder inside the allowed folders.",
        path=str(candidates[0][0]),
    ) from last


# --------------------------------------------------------------------------- analyze_case


def analyze_case(
    case_handle: str,
    *,
    settings: Settings,
    bundle_id: str | None = None,
    request_id: str | None = None,
    output_dir: str | None = None,
    progress: ProgressFn | None = None,
) -> RunStatus:
    """Score the candidate pairs of a validated case and write a new run folder. Never raises for input problems.

    Blank ``bundle_id``, ``request_id`` and ``output_dir`` are the same as omitted. A
    finished run of the same request is returned instead of a new computation under the
    conditions of ``_reusable_run``.
    """
    started = _now()

    def tick(step: int, label: str) -> None:
        if progress is not None:
            progress(step, 5, label)

    try:
        bundle_id = _blank_to_none(bundle_id)
        request_id = _blank_to_none(request_id)
        output_dir = _blank_to_none(output_dir)

        store = StateStore(settings.state_dir)
        record = store.load_case(case_handle)
        manifest = CaseManifest.model_validate(record["manifest"])
        roles = Roles.model_validate(record["roles"])
        base_dir = resolve_allowed(record["base_dir"], settings)
        # Checked before anything is reused or computed, so that a folder outside the
        # allowed folders is refused whether or not a finished run exists.
        output_parent = (
            resolve_allowed(output_dir, settings, must_exist=False, purpose="output")
            if output_dir is not None
            else None
        )

        tick(1, "reading poses")
        case = load_case(manifest, base_dir, roles_override=roles)
        if case.input_sha256 != record["input_sha256"]:
            raise RingpepCertError(
                "stale_handle",
                "the input files changed after validate_case issued this handle",
                hint="Call validate_case again and use the new case_handle.",
                path=str(base_dir),
            )

        refs = bundle_refs(
            settings,
            engine=manifest.engine,
            condition=manifest.condition,
            **_bundle_inputs(case, roles),
        )
        if bundle_id is not None:
            # choose_bundle sees accepted bundles only and would call a refused file "not
            # installed"; get_bundle raises the refusal itself (bundle_invalid) with its hint.
            get_bundle(settings, bundle_id)
        chosen = choose_bundle(bundle_id, refs)
        bundle, digest = get_bundle(settings, chosen) if chosen is not None else (None, None)

        previous = store.find_run(case_handle, chosen, request_id)
        if previous is not None:
            reusable = _reusable_run(
                store,
                previous,
                case_handle=case_handle,
                bundle_sha256=digest,
                output_parent=output_parent,
                lang=settings.lang,
            )
            if reusable is not None:
                return reusable

        c_star = bundle.c_star_A if bundle is not None else EVIDENCE_ONLY_C_STAR_A

        tick(2, "mapping residues across poses")
        mapped = build_mapped_case(case.poses, roles)
        tick(3, "candidate pairs and features")
        table = featurize(mapped, roles, c_star_A=c_star, radius_A=CANDIDATE_RADIUS_A)
        tick(4, "scoring")
        p, out_of_range = score_pairs(table, bundle) if bundle is not None else (None, None)
        scored, withheld = split_scored_withheld(
            table,
            p,
            out_of_range,
            bundle,
            row_flags=[FLAG_ROLES_INFERRED] if roles.source == "inferred" else None,
        )

        warnings: list[str] = []
        if bundle is not None:
            warnings.append(bundle.notice)
            others = same_kind_alternatives(refs, chosen) if bundle_id is None else []
            if others:
                warnings.append(_alternatives_warning(bundle.bundle_id, bundle.bundle_kind, others))
        else:
            refused = rejected_bundles(settings)
            warnings.append(
                "Evidence-only run: no probabilities were computed. "
                + _no_bundle_reason(manifest.engine, refs, refused)
            )
            warnings.extend(_refused_warnings(refused))
        if record.get("condition_source") == "argument":
            # Stored with the result: the condition in the header is the caller's statement.
            warnings.extend(_condition_notes(manifest.condition, "argument", ()))
        if roles.source == "inferred":
            warnings.append(
                "Chain roles were inferred from the pose files, not declared by the user."
            )
        warnings.extend(input_notes(case))
        linkers = unmapped_components(mapped)
        if linkers:
            warnings.append(
                f"Linker residue(s) {', '.join(key.id for key in linkers)} do not have the same "
                "atoms in every pose: the lengths of the ring closures through them are not "
                "reported (closure_len_* is empty); the distance along the ring is kept."
            )
        if len(table) == 0:
            warnings.append(
                f"No peptide-receptor residue pair comes within {CANDIDATE_RADIUS_A:g} A in any "
                "pose; the result is empty."
            )

        run_id = new_run_id(datetime.now(UTC))
        run_dir, note = _make_run_dir(run_id, output_parent, settings, base_dir)
        if note:
            warnings.append(note)

        by_reason = Counter(code for row in withheld for code in row.reason_codes)
        header = ResultHeader(
            run_id=run_id,
            tool_version=__version__,
            created=_now(),
            case_id=manifest.case_id,
            case_handle=case_handle,
            engine=manifest.engine,
            engine_version=manifest.engine_version,
            condition=manifest.condition,
            n_poses=mapped.n_poses,
            peptide_chains=roles.peptide_chains,
            receptor_chains=roles.receptor_chains,
            roles_source=roles.source,
            candidate_radius_A=CANDIDATE_RADIUS_A,
            c_star_A=c_star,
            bundle_id=bundle.bundle_id if bundle else None,
            bundle_kind=bundle.bundle_kind if bundle else None,
            bundle_sha256=digest,
            bundle_notice=bundle.notice if bundle else None,
            bundle_engines=bundle.engines if bundle else [],
            bundle_conditions=bundle.conditions if bundle else [],
            bundle_training=bundle.training if bundle else {},
            label_basis=bundle.label_basis if bundle else None,
            label_basis_detail=bundle.label_basis_detail if bundle else {},
            candidate_count=len(table),
            scored_count=len(scored),
            withheld_count=len(withheld),
            withheld_by_reason=dict(sorted(by_reason.items())),
            unmapped_residues=[part.key.id for part in mapped.partial],
            pose_agreement=pose_agreement(table),
            input_sha256=case.input_sha256,
            warnings=warnings,
        )
        result = CaseResult(header=header, scored=scored, withheld=withheld)
        # The log of a run names the kind of bundle that produced its numbers.
        if bundle is not None:
            logger.info(
                "run %s: bundle %s kind %s label_basis %s; %d of %d candidate pairs scored",
                run_id,
                bundle.bundle_id,
                bundle.bundle_kind,
                bundle.label_basis,
                len(scored),
                len(table),
            )
        else:
            logger.info(
                "run %s: evidence-only, no bundle; %d candidate pairs, no probabilities",
                run_id,
                len(table),
            )

        tick(5, "writing results")
        files = write_tables(result, table, run_dir)
        report_path = run_dir / "report.html"
        report_path.write_text(render_html(result, settings.lang), encoding="utf-8", newline="\n")
        files["report.html"] = str(report_path)
        write_json_atomic(
            run_dir / "run.json",
            {
                "run_id": run_id,
                "case_handle": case_handle,
                "bundle_id": header.bundle_id,
                "bundle_kind": header.bundle_kind,
                "label_basis": header.label_basis,
                "bundle_sha256": digest,
                "request_id": request_id,
                "tool_version": __version__,
                "report_lang": settings.lang,
                "started": started,
                "finished": _now(),
                "input_sha256": case.input_sha256,
            },
        )
        files["run.json"] = str(run_dir / "run.json")
        store.register_run(run_id, run_dir, case_handle, chosen, request_id)
        return _status_from_result(result, files, reused=False)
    except RingpepCertError as exc:
        return RunStatus(
            status="failed",
            case_handle=case_handle,
            errors=[exc.item],
            next_step=exc.item.hint or "Fix the reported problem and try again.",
        )
    except (
        Exception
    ) as exc:  # last line of defence: a structured failure instead of a broken tool call
        logger.exception("analyze_case failed with an unexpected error")
        item = ErrorItem(code="internal_error", message=f"{type(exc).__name__}: {exc}")
        return RunStatus(
            status="failed", case_handle=case_handle, errors=[item], next_step="Report this error."
        )


# --------------------------------------------------------------------------- get_report


def get_report(
    run_id: str, *, settings: Settings, top_n: int = 5, withheld_n: int = 10
) -> ReportSummary:
    """Return the stored result of a run.

    Raises ``RingpepCertError("unknown_run")`` for an unknown id and also when the run is
    recorded but its ``result.json`` is missing, damaged or of another schema: for the
    caller both mean that this id gives no report, and the hint is the same next action.
    """
    run_id = (run_id or "").strip()
    run_dir = StateStore(settings.state_dir).run_dir(run_id)
    path = run_dir / "result.json"
    try:
        result = CaseResult.model_validate(read_json(path))
    except _STORED_UNREADABLE as exc:
        raise RingpepCertError(
            "unknown_run",
            f"the stored result of run {run_id} cannot be read ({type(exc).__name__})",
            # A damaged result is not reused (see _reusable_run), so no new request_id is needed.
            hint="Run analyze_case on the case again and use the run_id it returns; the damaged "
            "result is not reused.",
            path=str(path),
        ) from exc
    return make_report_summary(
        result,
        _existing_files(run_dir),
        top_n=max(1, min(int(top_n), 25)),
        withheld_n=max(0, min(int(withheld_n), 25)),
        lang=settings.lang,
    )


# Re-exported so callers can tell an evidence-only run apart without importing contracts.
EVIDENCE_ONLY_REASON = REASON_NO_COMPATIBLE_BUNDLE
