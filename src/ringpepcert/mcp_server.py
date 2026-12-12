"""MCP server: the three core operations as tools over stdio.

This module holds no computation. Each tool passes its arguments to ``ringpepcert.core``
and returns the contract model unchanged, so the SDK publishes the model as the tool's
output schema and sends the same object as structured content.

Process rules for a stdio server:

* stdout carries protocol messages only. Nothing here prints; logging goes to stderr.
* The process does not depend on the working directory (Claude Desktop starts local
  servers in ``System32`` on Windows). Paths come from tool arguments and settings.
* Paths that arrive as tool arguments (the input, and ``output_dir``) are always
  restricted to the allowed folders, because the calling model passes paths taken from
  chat text. Places the server chooses itself (state folder, configured output folder,
  the home fallback of a run folder) are not paths from chat and are not bound by them.
* No state is kept in memory between calls except the settings; handles and runs are
  files under the state folder (see ``runs.py``).
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import sys
from collections.abc import Mapping, Sequence
from typing import IO, Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__, core
from .contracts import ErrorItem, ReportSummary, RunStatus, ValidationResult
from .errors import RingpepCertError
from .names import ENV_ALLOWED_DIRS, MCP_SERVER_NAME
from .predict import list_bundles, rejected_bundles
from .settings import Settings, load_settings, no_allowed_folder_notice

logger = logging.getLogger(__name__)

SUPPORTED_TRANSPORTS = ("stdio",)

# Said wherever a text is read before the first run (also in the CLI help and in the package
# description). tests/e2e/test_mcp_inprocess.py ties the sentence to the built-in bundles:
# it has to change when the built-in bundle kinds change.
BUILT_IN_BUNDLES_NOTE = "RING estimates contact probabilities for Protenix-v2 predictions made with a bound receptor template and five summaries. The labels are provisional. The legacy B2 baseline was calibrated on DEV and was not evaluated on TEST. The synthetic example uses illustrative values. Other inputs receive pose support and distances when available."

INSTRUCTIONS = f"""\
RingpepCert analyses the predicted poses of one cyclic peptide-receptor complex (five \
poses, for example a Protenix-v2 prediction folder) on the user's computer. For each \
peptide-residue x receptor-residue pair that comes within 8 A in at least one pose it \
reports the pose-support counts and distances and, when an installed model bundle covers \
the input, p_contact: the probability given by that bundle that the pair is in contact in \
the experimental structure. What a p_contact value is worth depends on the bundle \
(`header.bundle_kind`, `header.bundle_notice`). {BUILT_IN_BUNDLES_NOTE} All numbers are \
computed by this server from the files.

Call the tools in this order:
1. validate_case(path). `path` is the absolute path of the input folder (or of a \
case.json file) exactly as the user gave it. It returns a case_handle.
2. analyze_case(case_handle). It writes a new run folder and returns a run_id.
3. get_report(run_id). It returns the result header, the top contacts and the file \
locations.

Rules:
- Paths must be absolute. Only folders inside the allowed folders can be read. On \
`path_not_allowed`, tell the user the hint text; do not try other paths on your own.
- If validate_case returns status `needs_input`, ask the user the returned question \
(show its options), then call validate_case again with the answer in the argument named \
in `how_to_answer`. Do not guess chain ids, a case name or a condition.
- A `declare_condition` question comes back for a Protenix folder, whose files do not \
record what was given to the engine. Ask the user whether the prediction received an \
experimentally determined structure of the receptor, in a peptide-bound (holo) form, as \
a template. Pass `holo_receptor_template_given` only if the user says so; pass `unknown` \
if the user says no or does not know. Never choose the condition yourself, and do not \
infer it from file or folder names.
- If validate_case returns status `unsupported` with a case_handle, tell the user that \
no probabilities exist for this input (the reason is in `warnings`), then continue with \
analyze_case and get_report and present the result as evidence-only.
- If a result has `errors`, tell the user the message and the hint of each error. The \
hint is the next action.
- Report numbers exactly as returned. Never estimate, round up, re-rank or infer \
contacts or probabilities yourself, and never read the pose files to do so.
- Rows in `withheld` have no probability. Never present a withheld pair as a predicted \
contact.

After get_report, always tell the user:
- the bundle kind and the bundle notice (`header.bundle_kind`, `header.bundle_notice`). \
A `synthetic_fixture` bundle is a worked example; its probabilities are not evidence \
about any real complex. For RING, report the provisional label basis and the template condition. A `baseline_b2_dev` bundle is the B2 baseline: its probabilities \
are calibrated on the project's DEV data only, were not evaluated on TEST and rest on \
provisional labels (`header.label_basis`), and they hold only for the condition the user \
declared (`header.condition`). The benchmark predictions it was calibrated on were given \
the receptor structure from the same experimental entry as template; say that for a \
template taken from another structure the probabilities are an extrapolation. Never call \
them validated or final. If \
`header.bundle_id` is null the run is evidence-only: it has pose-support counts and \
distances but no probabilities;
- the top contacts from `scored` with their p_contact, k_label and distances;
- how many pairs were withheld and why (`header.withheld_count`, \
`header.withheld_by_reason`);
- every line of `interpretation` (what the numbers mean and their limits);
- where the files are: `report_path` (report.html) and the CSV files in `files`.
"""

mcp = MCPServer(MCP_SERVER_NAME, instructions=INSTRUCTIONS, version=__version__)

# --------------------------------------------------------------------------- settings

_configured: dict[str, Settings] = {}


def _usable(text: str | None) -> bool:
    """False for blanks and for a placeholder the host did not expand.

    A host that fills arguments from user settings passes the literal text
    ``${user_config.allowed_directories}`` when the user left the setting empty.
    """
    return bool(text) and bool(text.strip()) and not text.strip().startswith("${")


def configure(
    *,
    allow_dirs: Sequence[str] = (),
    state_dir: str | None = None,
    bundle_dirs: Sequence[str] = (),
    lang: str | None = None,
    output_dir: str | None = None,
    env: Mapping[str, str] | None = None,
) -> Settings:
    """Build the settings of this server process and keep them for all tool calls.

    Paths are always restricted. With no usable ``allow_dirs`` and no
    ``RINGPEPCERT_ALLOWED_DIRS``, ``load_settings`` falls back to those of the user's
    Downloads, Documents and Desktop folders that exist (on Windows the shell is asked
    where they are). That list can be empty; ``main`` then logs how to allow a folder.
    ``env=None`` reads the process environment.
    """
    settings = load_settings(
        restrict_paths=True,
        allow_dirs=[d for d in allow_dirs if _usable(d)],
        state_dir=state_dir if _usable(state_dir) else None,
        bundle_dirs=[d for d in bundle_dirs if _usable(d)],
        lang=lang if _usable(lang) else None,
        output_dir=output_dir if _usable(output_dir) else None,
        env=env,
    )
    _configured["settings"] = settings
    return settings


def current_settings() -> Settings:
    """The settings of this process; built from the environment on first use."""
    settings = _configured.get("settings")
    return settings if settings is not None else configure()


# --------------------------------------------------------------------------- tools


def _error_text(item: ErrorItem) -> str:
    text = f"{item.code}: {item.message}"
    if item.path:
        text += f" (path: {item.path})"
    if item.hint:
        text += f". Next step: {item.hint}"
    return text


@mcp.tool(
    name="validate_case",
    title="Check the input files of a case",
    description=(
        "Check a folder of predicted poses before analysis. Call this first, with the absolute "
        "path the user gave (a folder that holds five pose mmCIF files such as a Protenix "
        "prediction folder, or a case.json file). The input folder is not changed. The tool "
        "reads the five poses, lists the chains, decides which chains are the peptide and the "
        "receptor, lists the installed model bundles, and returns a case_handle bound to the "
        "content of the input files. What to do with the result: status 'supported' -> call "
        "analyze_case with case_handle. 'unsupported' with a case_handle -> tell the user "
        "that no probabilities exist for this input (the reason is in 'warnings'), then "
        "continue with analyze_case and get_report and present the result as evidence-only "
        "(pose-support counts and distances). 'needs_input' -> ask the user the question in "
        "'questions' and call validate_case again with the answer in the argument that "
        "'how_to_answer' names (peptide_chains and receptor_chains, case_choice, or "
        "condition); never answer it yourself. 'input_unreadable' -> tell the user the "
        "message and hint in 'errors'. Always pass on 'warnings' to the user, including "
        "which chains were taken as peptide and receptor when the roles were inferred."
    ),
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
)
def validate_case(
    path: Annotated[
        str,
        Field(
            description=(
                "Absolute path of the input folder or of a case.json file, as the user wrote "
                "it (Windows or POSIX form). Must be inside the allowed folders."
            )
        ),
    ],
    peptide_chains: Annotated[
        list[str] | None,
        Field(
            description=(
                "Chain ids of the cyclic peptide, e.g. ['H']. Give it only to answer a "
                "'declare_roles' question or to correct inferred roles, always together "
                "with receptor_chains. Use the chain ids listed in 'chains'."
            )
        ),
    ] = None,
    receptor_chains: Annotated[
        list[str] | None,
        Field(description="Chain ids of the receptor, e.g. ['A']. Give with peptide_chains."),
    ] = None,
    case_choice: Annotated[
        str | None,
        Field(
            description=(
                "One of the options of a 'choose_case' question, when the folder holds "
                "more than one case."
            )
        ),
    ] = None,
    condition: Annotated[
        str | None,
        Field(
            description=(
                "What was given to the prediction engine, as the user states it. Give it only "
                "to answer a 'declare_condition' question, with one of its options exactly as "
                "written ('unknown' is a valid answer and gives an evidence-only result). "
                "'holo_receptor_template_given' means that an experimentally determined "
                "structure of the receptor in a peptide-bound (holo) form was given to the "
                "engine as a template; pass it only when the user says so. Never choose a "
                "condition yourself."
            )
        ),
    ] = None,
) -> ValidationResult:
    return core.validate_case(
        path,
        settings=current_settings(),
        peptide_chains=peptide_chains,
        receptor_chains=receptor_chains,
        case_choice=case_choice,
        condition=condition,
    )


@mcp.tool(
    name="analyze_case",
    title="Compute contact probabilities for a validated case",
    description=(
        "Compute the result for a case that validate_case accepted. Call it with the "
        "case_handle from validate_case. It measures every peptide-residue x "
        "receptor-residue pair in the five poses, scores the candidate pairs with the model "
        "bundle, and writes a new run folder (report.html, CSV tables, result.json); "
        "existing files are never overwritten and the input files are not changed. It "
        "returns a run_id and the counts, not the contacts: call get_report with the run_id "
        "next. Status 'completed' = a model bundle was used and every candidate pair has a "
        "probability (with candidate_count 0 the result is empty: no pair comes within 8 A "
        "in any pose); 'partial' = some or all pairs were withheld (with bundle_id null it "
        "is an evidence-only run without probabilities, whatever the counts); 'failed' = "
        "tell the user the message and hint in 'errors' (for 'stale_handle', call "
        "validate_case again). Calling it again with the same arguments returns the "
        "finished run (reused=true) instead of computing again, as long as the model "
        "bundle file and the tool version are unchanged."
    ),
    annotations=ToolAnnotations(
        read_only_hint=False,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    ),
)
def analyze_case(
    case_handle: Annotated[
        str, Field(description="The case_handle returned by validate_case (case_ + 16 hex).")
    ],
    bundle_id: Annotated[
        str | None,
        Field(
            description=(
                "Model bundle to use. Omit it to use default_bundle from validate_case; give "
                "an id from its 'bundles' list only when the user asks for a specific one."
            )
        ),
    ] = None,
    request_id: Annotated[
        str | None,
        Field(
            description=(
                "Omit it normally. A finished run of the same case and bundle is then "
                "returned as it is. Give a new text only when the user wants a fresh run "
                "folder; repeat the same text when retrying that same request."
            )
        ),
    ] = None,
    output_dir: Annotated[
        str | None,
        Field(
            description=(
                "Absolute path of a folder for the run folder, inside the allowed folders. "
                "Omit it to write to the configured output folder, or else to "
                "<input folder>/ringpepcert_out (if that cannot be written, to "
                "RingpepCert/runs in the user's home folder; a warning says so)."
            )
        ),
    ] = None,
) -> RunStatus:
    return core.analyze_case(
        case_handle,
        settings=current_settings(),
        bundle_id=bundle_id,
        request_id=request_id,
        output_dir=output_dir,
    )


@mcp.tool(
    name="get_report",
    title="Read the result of a run",
    description=(
        "Return the stored result of a finished run: the header (engine, chain roles, "
        "cut-offs, bundle id, bundle kind and bundle notice, counts, withheld reasons), the "
        "top scored contacts ordered by p_contact, the first withheld pairs, the file "
        "locations and the interpretation lines. Call it after analyze_case with its run_id; "
        "it reads files only and can be repeated. Report the values exactly as given. "
        "'scored' rows have p_contact; 'withheld' rows have none and must not be described "
        "as predicted contacts. Tell the user the bundle kind and notice, the top contacts, "
        "the withheld count and reasons, each line of 'interpretation', and the locations "
        "of report.html and the CSV files. If scored_truncated is true, the full list is in "
        "contacts_scored.csv."
    ),
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
)
def get_report(
    run_id: Annotated[str, Field(description="The run_id returned by analyze_case.")],
    top_n: Annotated[
        int,
        Field(
            description=(
                "How many scored contacts to return, highest p_contact first. "
                "Values outside 1 to 25 are moved to the nearest limit."
            )
        ),
    ] = 5,
) -> ReportSummary:
    # ReportSummary cannot be built without a result header, so a failure here has no
    # structured form. ToolError gives the model a readable message with the next step.
    # The core answers an unknown id, a damaged run record and a damaged result with the
    # coded error unknown_run; the last branch is the same last line of defence the other
    # two tools have, so that no failure reaches the model as a tool error without text.
    try:
        return core.get_report(run_id, settings=current_settings(), top_n=top_n)
    except RingpepCertError as exc:
        raise ToolError(_error_text(exc.item)) from exc
    except Exception as exc:
        logger.exception("get_report failed with an unexpected error")
        item = ErrorItem(
            code="internal_error",
            message=f"the report of run {run_id!r} could not be built ({type(exc).__name__})",
            hint="Run analyze_case on the case again and call get_report with the run_id it "
            "returns. If that fails too, report this error.",
        )
        raise ToolError(_error_text(item)) from exc


# --------------------------------------------------------------------------- entry point


class _StderrParser(argparse.ArgumentParser):
    """Argument parser that never writes to stdout (stdout belongs to the protocol)."""

    def print_help(self, file: IO[str] | None = None) -> None:
        super().print_help(file if file is not None else sys.stderr)

    def print_usage(self, file: IO[str] | None = None) -> None:
        super().print_usage(file if file is not None else sys.stderr)


def _build_parser() -> argparse.ArgumentParser:
    parser = _StderrParser(
        prog="ringpepcert-mcp",
        description="Start the RingpepCert MCP server on stdio.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "dirs",
        nargs="*",
        metavar="DIR",
        help="Allowed folder (same as --allow-dir).",
    )
    parser.add_argument(
        "--allow-dir",
        action="append",
        default=[],
        metavar="DIR",
        help=(
            "Folder that paths given in chat (the input, and output_dir) must lie in; "
            f"repeatable. Added to {ENV_ALLOWED_DIRS}. Default: those of the user's Downloads, "
            "Documents and Desktop folders that exist (on Windows the shell is asked where "
            "they are); that default can be empty. The state folder, a configured output "
            "folder and the fallback RingpepCert/runs in the home folder are chosen by the "
            "server, not taken from chat, and are not bound by this list."
        ),
    )
    parser.add_argument(
        "--state-dir", metavar="DIR", help="Folder for case handles and the run index."
    )
    parser.add_argument(
        "--bundle-dir",
        action="append",
        default=[],
        metavar="DIR",
        help="Extra folder with model bundles; repeatable.",
    )
    parser.add_argument("--lang", metavar="en", help="Language of the report text.")
    parser.add_argument("--transport", default="stdio", help='Only "stdio" in this version.')
    return parser


def _log_bundles(settings: Settings) -> None:
    """Log the installed model bundles with their kind, and every bundle file that was refused.

    The log of a server must show what kind of bundle its probabilities can come from
    (a synthetic example is not a fitted model), and a refused file must not go unnoticed.
    Nothing here may stop the server: a failure to list the bundles is logged and ignored.
    """
    try:
        found, refused = list_bundles(settings), rejected_bundles(settings)
    except Exception:
        logger.exception("the model bundles could not be listed")
        return
    if not found:
        logger.warning("model bundles: none installed; every run will be evidence-only")
    for bundle, _digest, path in found:
        logger.info(
            "model bundle: %s kind %s label_basis %s (%s)",
            bundle.bundle_id,
            bundle.bundle_kind,
            bundle.label_basis,
            path,
        )
    for path, item in refused:
        logger.warning("model bundle file refused: %s: %s", path, item.message)


def main(argv: list[str] | None = None) -> None:
    """Parse the server arguments, fix the settings of this process and serve on stdio."""
    for stream in (sys.stdout, sys.stderr):
        # A pipe on Windows defaults to the locale encoding; folder names must not break logging.
        with contextlib.suppress(AttributeError, ValueError, OSError):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")  # type: ignore[union-attr]

    # Intermixed parsing accepts folders before, between and after the options.
    args = _build_parser().parse_intermixed_args(argv)
    transport = (args.transport or "").strip().lower()
    if transport not in SUPPORTED_TRANSPORTS:
        sys.stderr.write(
            f"ringpepcert-mcp: transport {args.transport!r} is not available in this version; "
            'use "stdio".\n'
        )
        raise SystemExit(2)

    settings = configure(
        allow_dirs=[*args.allow_dir, *args.dirs],
        state_dir=args.state_dir,
        bundle_dirs=args.bundle_dir,
        lang=args.lang,
    )
    roots = "; ".join(str(root) for root in settings.allowed_roots or ()) or "(none)"
    logger.info("%s MCP server %s on stdio", MCP_SERVER_NAME, __version__)
    logger.info("allowed folders: %s", roots)
    notice = no_allowed_folder_notice(settings)
    if notice is not None:
        logger.warning(notice)
    logger.info("state folder: %s", settings.state_dir)
    _log_bundles(settings)
    mcp.run()


if __name__ == "__main__":
    main()
