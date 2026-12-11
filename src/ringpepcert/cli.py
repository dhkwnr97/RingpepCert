"""Command line: the three core operations, the bundle list and the MCP server start.

This module holds no computation. Each command calls ``ringpepcert.core`` (or
``predict.bundle.list_bundles`` / ``rejected_bundles``) and prints the returned contract
model.

Output rules:

* stdout carries exactly one JSON document per command and nothing else, so that
  ``ringpepcert ... > result.json`` and pipes work. The document is ASCII-only: every
  other character is written as a JSON ``\\uXXXX`` escape. Windows PowerShell 5.1 decodes
  the output of a program with the console code page (949 on a Korean Windows), which
  turned the UTF-8 bytes of a Korean folder name into a path that does not exist; ASCII
  bytes mean the same under every code page, and every JSON reader restores the text.
  ``--help`` and usage errors are the exceptions: help is plain text on stdout (exit 0)
  and a usage error prints nothing on stdout (exit 2).
* Notes for a person go to stderr: errors with their hint, warnings, the bundle notice
  whenever a model bundle was used, and "evidence-only run" when none was.
* Exit code 0 = usable result; 2 = input problem (also command-line usage errors);
  1 = internal error.
"""

from __future__ import annotations

import contextlib
import enum
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer
from pydantic import BaseModel

from . import __version__, core
from .contracts import ErrorItem, ReportSummary, RunStatus, ValidationResult
from .errors import RingpepCertError
from .io.paths import normalize_user_path
from .names import CLI_NAME, TOOL_NAME
from .predict import list_bundles, rejected_bundles
from .settings import Settings, load_settings

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_INPUT = 2

_HANDLE_RE = re.compile(r"^case_[0-9a-f]{16}$")

# The same sentence as in the package description and the MCP server instructions (the
# server module is not imported here: only the ``mcp`` command loads the MCP SDK).
# tests/e2e/test_cli.py ties it to the built-in bundles: it has to change when the built-in
# bundle kinds change.
BUILT_IN_BUNDLES_NOTE = (
    "Built-in model bundles: a synthetic example (a worked example, not evidence) and a B2 "
    "baseline for Protenix-v2 predictions made with the experimental receptor structure as "
    "template (calibrated on DEV data only, not evaluated on TEST, provisional labels). Other "
    "inputs get pose-support counts and distances, no probabilities."
)

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    rich_markup_mode=None,
    help=(
        f"{TOOL_NAME}: for five predicted poses of a cyclic peptide-receptor complex, report "
        "per residue pair the pose-support counts and distances and, when an installed model "
        "bundle covers the input, the probability that the contact is seen in the experimental "
        f"structure. {BUILT_IN_BUNDLES_NOTE}"
    ),
)


class Lang(enum.StrEnum):
    ko = "ko"
    en = "en"


@dataclass(frozen=True)
class _Options:
    """Global options, kept as given; settings are built when a command runs."""

    state_dir: str | None = None
    bundle_dirs: tuple[str, ...] = ()
    allow_dirs: tuple[str, ...] = ()
    lang: str | None = None


# --------------------------------------------------------------------------- output helpers


def _utf8_stdio() -> None:
    """Make stdout and stderr UTF-8 so Korean paths in the notes print on a Windows console or pipe.

    The JSON document on stdout is ASCII-only (see ``_emit``), so this matters for the
    notes on stderr. Line endings on stdout are left as ``\\n`` on every platform, so the
    JSON document is the same bytes on Windows and Linux.
    """
    with contextlib.suppress(AttributeError, ValueError, OSError):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")  # type: ignore[union-attr]
    with contextlib.suppress(AttributeError, ValueError, OSError):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")  # type: ignore[union-attr]


def _emit(document: BaseModel | dict[str, Any]) -> None:
    """Write the one JSON document of this command to stdout. The only stdout writer.

    ``ensure_ascii=True``: the bytes are then the same under every console code page (see
    the module docstring). The parsed document is unchanged; a person reads the run folder
    and the report path in the notes on stderr, which keep the characters as typed.
    """
    payload = document.model_dump(mode="json") if isinstance(document, BaseModel) else document
    text = json.dumps(payload, ensure_ascii=True, indent=2)
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _note(text: str) -> None:
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def _note_errors(errors: list[ErrorItem]) -> None:
    for item in errors:
        where = f" ({item.path})" if item.path else ""
        _note(f"error [{item.code}]: {item.message}{where}")
        if item.hint:
            _note(f"  next step: {item.hint}")


def _error_exit_code(errors: list[ErrorItem]) -> int:
    return EXIT_INTERNAL if any(e.code == "internal_error" for e in errors) else EXIT_INPUT


def _fail(item: ErrorItem) -> NoReturn:
    """Print an error as the JSON document of the command and stop."""
    _emit({"errors": [item.model_dump(mode="json")]})
    _note_errors([item])
    raise typer.Exit(_error_exit_code([item]))


def _call[T](fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Call a core function; turn any exception into a JSON error document and an exit code."""
    try:
        return fn(*args, **kwargs)
    except RingpepCertError as exc:
        _fail(exc.item)
    except Exception as exc:  # an unexpected failure must still give one JSON document
        _fail(
            ErrorItem(
                code="internal_error",
                message=f"{type(exc).__name__}: {exc}",
                hint="Report this error together with the command line that caused it.",
            )
        )


def _settings(ctx: typer.Context, lang: Lang | None = None) -> Settings:
    """Settings for one command. Paths are restricted only when ``--allow-dir`` was given."""
    opts: _Options = ctx.obj if isinstance(ctx.obj, _Options) else _Options()
    return load_settings(
        restrict_paths=bool(opts.allow_dirs),
        allow_dirs=opts.allow_dirs,
        state_dir=opts.state_dir,
        bundle_dirs=opts.bundle_dirs,
        lang=lang.value if lang is not None else opts.lang,
    )


def _shell_path(text: str | None, settings: Settings) -> str | None:
    """A path argument as the core should get it: relative paths are taken from the shell's folder.

    Without ``--allow-dir`` the core resolves a relative path against the working directory
    itself. With ``--allow-dir`` the settings are restricted, and the core then refuses a
    relative path, because the MCP server (the other restricted caller) does not run in the
    user's folder. On the command line the working directory is the user's own shell, so
    the path is made absolute here and the core checks it against the allowed folders.
    """
    if text is None or settings.allowed_roots is None:
        return text
    try:
        path = normalize_user_path(text)
    except RingpepCertError:
        return text  # blank or unusable text: the core reports it
    return text if path.is_absolute() else str(Path.cwd() / path)


# --------------------------------------------------------------------------- notes per result


def _note_validation(result: ValidationResult) -> None:
    _note_errors(result.errors)
    for warning in result.warnings:
        _note(f"note: {warning}")
    for question in result.questions:
        _note(f"question [{question.id}]: {question.text}")
        for option in question.options:
            _note(f"  - {option}")
    if any(q.id == "declare_roles" for q in result.questions):
        _note(
            "  answer with: --peptide-chain ID --receptor-chain ID (repeat an option for more chains)"
        )
    if any(q.id == "choose_case" for q in result.questions):
        _note("  answer with: --case NAME")
    if any(q.id == "declare_condition" for q in result.questions):
        _note("  answer with: --condition NAME (one of the options; unknown = evidence-only run)")
    if result.case_handle is not None:
        default = next((b for b in result.bundles if b.bundle_id == result.default_bundle), None)
        if default is not None:
            _note(f"default model bundle: {default.bundle_id} (kind {default.bundle_kind})")
            _note(f"bundle notice: {default.notice}")
        else:
            _note(
                "no compatible model bundle: analyze would be an evidence-only run (no probabilities)"
            )
        _note(f"status: {result.status}; case handle: {result.case_handle}")
        _note(f"next: {CLI_NAME} analyze {result.case_handle}")
    else:
        _note(f"status: {result.status}")


def _validation_exit(result: ValidationResult) -> int:
    """0 only when a handle was issued (status supported, or unsupported = evidence-only possible)."""
    if result.case_handle is not None and result.status in ("supported", "unsupported"):
        return EXIT_OK
    return _error_exit_code(result.errors)


def _note_bundle(
    bundle_id: str | None, bundle_kind: str | None, label_basis: str | None, notice: str | None
) -> None:
    if bundle_id is None:
        _note(
            "evidence-only run: no model bundle was used; the result holds pose-support counts "
            "and distances, no probabilities"
        )
        return
    _note(f"model bundle: {bundle_id} (kind {bundle_kind}, label basis {label_basis})")
    if notice:
        _note(f"bundle notice: {notice}")


def _note_run(status: RunStatus) -> None:
    _note_errors(status.errors)
    if status.status in ("completed", "partial"):
        # RunStatus has no notice field; the stored warnings carry the bundle notice.
        _note_bundle(status.bundle_id, status.bundle_kind, status.label_basis, None)
        for warning in status.warnings:
            _note(f"note: {warning}")
        _note(
            f"status: {status.status}; candidate pairs {status.candidate_count}, "
            f"scored {status.scored_count}, withheld {status.withheld_count}"
        )
        if status.reused:
            _note(
                "this finished run was reused; pass --request-id with a new text to compute again"
            )
        if status.run_dir:
            _note(f"run folder: {status.run_dir}")
        if status.report_path:
            _note(f"report: {status.report_path}")
        if status.run_id:
            _note(f"next: {CLI_NAME} report {status.run_id}")
    else:
        _note(f"status: {status.status}")


def _note_report(summary: ReportSummary) -> None:
    _note_errors(summary.errors)
    header = summary.header
    _note_bundle(header.bundle_id, header.bundle_kind, header.label_basis, header.bundle_notice)
    _note(
        f"candidate pairs {header.candidate_count}, scored {header.scored_count}, "
        f"withheld {header.withheld_count}"
    )
    if summary.report_path:
        _note(f"report: {summary.report_path}")


# --------------------------------------------------------------------------- commands

_PEPTIDE_HELP = (
    "Chain id of the cyclic peptide; repeat for more chains. Give with --receptor-chain."
)
_RECEPTOR_HELP = "Chain id of the receptor; repeat for more chains. Give with --peptide-chain."
_CASE_HELP = "Case to use when the folder holds more than one (a case id from the question)."
_CONDITION_HELP = (
    "What was given to the prediction engine, e.g. holo_receptor_template_given (an "
    "experimentally determined receptor structure in a peptide-bound form was given as a "
    "template); answers a declare_condition question. Used only when case.json declares no "
    "condition. 'unknown' gives an evidence-only run. The tool never assumes a condition."
)
_LANG_HELP = "Language of the report text (ko or en)."

PeptideChains = Annotated[list[str] | None, typer.Option("--peptide-chain", help=_PEPTIDE_HELP)]
ReceptorChains = Annotated[list[str] | None, typer.Option("--receptor-chain", help=_RECEPTOR_HELP)]
CaseChoice = Annotated[str | None, typer.Option("--case", help=_CASE_HELP)]
Condition = Annotated[str | None, typer.Option("--condition", help=_CONDITION_HELP)]
LangOption = Annotated[Lang | None, typer.Option("--lang", help=_LANG_HELP)]


def _version_callback(value: bool | None) -> None:
    if value:
        _emit({"tool": TOOL_NAME, "version": __version__})
        raise typer.Exit(EXIT_OK)


@app.callback()
def _global_options(
    ctx: typer.Context,
    state_dir: Annotated[
        str | None,
        typer.Option("--state-dir", help="Folder for case handles and the run index."),
    ] = None,
    bundle_dir: Annotated[
        list[str] | None,
        typer.Option("--bundle-dir", help="Extra folder with model bundles; repeatable."),
    ] = None,
    allow_dir: Annotated[
        list[str] | None,
        typer.Option(
            "--allow-dir",
            help=(
                "Restrict the input path and --out to this folder; repeatable. "
                "Without it the command line is not restricted."
            ),
        ),
    ] = None,
    lang: LangOption = None,
    version: Annotated[
        bool | None,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Print the version and exit.",
        ),
    ] = None,
) -> None:
    _utf8_stdio()
    ctx.obj = _Options(
        state_dir=state_dir,
        bundle_dirs=tuple(bundle_dir or ()),
        allow_dirs=tuple(allow_dir or ()),
        lang=lang.value if lang is not None else None,
    )


@app.command()
def validate(
    ctx: typer.Context,
    path: Annotated[
        str, typer.Argument(help="Folder with the five pose files, or a case.json file.")
    ],
    peptide_chain: PeptideChains = None,
    receptor_chain: ReceptorChains = None,
    case: CaseChoice = None,
    condition: Condition = None,
) -> None:
    """Check the input files and print a ValidationResult with a case handle."""
    settings = _settings(ctx)
    result = _call(
        core.validate_case,
        _shell_path(path, settings),
        settings=settings,
        peptide_chains=peptide_chain,
        receptor_chains=receptor_chain,
        case_choice=case,
        condition=condition,
    )
    _emit(result)
    _note_validation(result)
    raise typer.Exit(_validation_exit(result))


@app.command()
def analyze(
    ctx: typer.Context,
    path_or_handle: Annotated[
        str,
        typer.Argument(
            metavar="PATH_OR_HANDLE",
            help="Input folder or case.json (validated first), or a case handle from validate.",
        ),
    ],
    bundle: Annotated[
        str | None,
        typer.Option("--bundle", help="Model bundle id. Default: the bundle validate chose."),
    ] = None,
    out: Annotated[
        str | None,
        typer.Option(
            "--out",
            help=(
                "Folder for the run folder. Default: the folder in RINGPEPCERT_OUTPUT_DIR, else "
                "<input folder>/ringpepcert_out (if that cannot be written: RingpepCert/runs in "
                "the home folder, with a note)."
            ),
        ),
    ] = None,
    request_id: Annotated[
        str | None,
        typer.Option(
            "--request-id",
            help=(
                "Without it a finished run of the same case and bundle is reused (if the "
                "bundle file and the tool version are unchanged); a new text forces a new run."
            ),
        ),
    ] = None,
    peptide_chain: PeptideChains = None,
    receptor_chain: ReceptorChains = None,
    case: CaseChoice = None,
    condition: Condition = None,
    lang: LangOption = None,
) -> None:
    """Score the candidate pairs, write a run folder and print a RunStatus."""
    settings = _settings(ctx, lang)
    target = path_or_handle.strip()
    if _HANDLE_RE.fullmatch(target):
        handle = target
        if peptide_chain or receptor_chain or case or condition:
            _note(
                "note: --peptide-chain, --receptor-chain, --case and --condition are ignored "
                "with a case handle"
            )
    else:
        validation = _call(
            core.validate_case,
            _shell_path(path_or_handle, settings),
            settings=settings,
            peptide_chains=peptide_chain,
            receptor_chains=receptor_chain,
            case_choice=case,
            condition=condition,
        )
        if _validation_exit(validation) != EXIT_OK or validation.case_handle is None:
            _emit(validation)
            _note_validation(validation)
            raise typer.Exit(_validation_exit(validation))
        handle = validation.case_handle
        for warning in validation.warnings:
            _note(f"note: {warning}")

    status = _call(
        core.analyze_case,
        handle,
        settings=settings,
        bundle_id=bundle,
        request_id=request_id,
        output_dir=_shell_path(out, settings),
    )
    _emit(status)
    _note_run(status)
    if status.status in ("completed", "partial"):
        raise typer.Exit(EXIT_OK)
    raise typer.Exit(_error_exit_code(status.errors))


@app.command()
def report(
    ctx: typer.Context,
    run_id: Annotated[str, typer.Argument(metavar="RUN_ID", help="Run id printed by analyze.")],
    top_n: Annotated[int, typer.Option("--top-n", help="Scored contacts to print (1 to 25).")] = 5,
    withheld_n: Annotated[
        int, typer.Option("--withheld-n", help="Withheld pairs to print (0 to 25).")
    ] = 10,
    lang: LangOption = None,
) -> None:
    """Print the ReportSummary of a finished run."""
    summary = _call(
        core.get_report,
        run_id.strip(),
        settings=_settings(ctx, lang),
        top_n=top_n,
        withheld_n=withheld_n,
    )
    _emit(summary)
    _note_report(summary)
    raise typer.Exit(EXIT_OK)


@app.command()
def bundles(ctx: typer.Context) -> None:
    """List the installed model bundles, and the bundle files that were refused."""
    settings = _settings(ctx)
    found = _call(list_bundles, settings)
    refused = _call(rejected_bundles, settings)
    rows = [
        {
            "bundle_id": bundle.bundle_id,
            "bundle_kind": bundle.bundle_kind,
            "label_basis": bundle.label_basis,
            "engines": bundle.engines,
            "conditions": bundle.conditions,
            "c_star_A": bundle.c_star_A,
            "required_inputs": bundle.required_inputs,
            "notice": bundle.notice,
            "created": bundle.created,
            "sha256": digest,
            "path": str(path),
        }
        for bundle, digest, path in found
    ]
    # A refused file is not installed; it is listed so that a damaged or hand-edited bundle
    # does not look like "no bundle for this engine". Each entry is the ErrorItem of the refusal.
    rejected = [{"file": str(path), **item.model_dump(mode="json")} for path, item in refused]
    _emit({"bundles": rows, "rejected": rejected})
    _note(f"{len(rows)} model bundle(s) installed")
    for row in rows:
        _note(f"  {row['bundle_id']} (kind {row['bundle_kind']})")
    if refused:
        _note(f"{len(refused)} model bundle file(s) refused and not used:")
        for path, item in refused:
            _note(f"  {path}: {item.message}")
            if item.hint:
                _note(f"    next step: {item.hint}")
    raise typer.Exit(EXIT_OK)


@app.command(name="mcp")
def mcp_command(
    ctx: typer.Context,
    dirs: Annotated[
        list[str] | None,
        typer.Argument(metavar="[DIR]...", help="Allowed folders (same as --allow-dir)."),
    ] = None,
    transport: Annotated[
        str, typer.Option("--transport", help='Only "stdio" in this version.')
    ] = "stdio",
    allow_dir: Annotated[
        list[str] | None,
        typer.Option(
            "--allow-dir",
            help="Folder that paths given in chat (input and output_dir) must lie in; repeatable.",
        ),
    ] = None,
) -> None:
    """Start the MCP server on stdio. stdout then carries protocol messages only."""
    from .mcp_server import main as serve  # imported here so other commands do not load mcp

    opts: _Options = ctx.obj if isinstance(ctx.obj, _Options) else _Options()
    argv: list[str] = ["--transport", transport]
    for folder in (*opts.allow_dirs, *(allow_dir or ())):
        argv += ["--allow-dir", folder]
    if opts.state_dir is not None:
        argv += ["--state-dir", opts.state_dir]
    for folder in opts.bundle_dirs:
        argv += ["--bundle-dir", folder]
    if opts.lang is not None:
        argv += ["--lang", opts.lang]
    # "--" keeps a folder name that starts with "-" from being read as an option.
    argv += ["--", *(dirs or ())]
    serve(argv)


def main() -> None:
    """Console script ``ringpepcert``."""
    _utf8_stdio()
    # Arguments are taken literally: no glob, "~" or "$VAR" expansion by click on Windows.
    app(windows_expand_args=False)
