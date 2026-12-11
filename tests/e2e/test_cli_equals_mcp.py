"""One case through the command line and through the MCP server gives the same result.

Both interfaces only pass arguments to the core, so the stored result of a run must not
depend on which one was used. Each side gets its own state folder, so the second run is
computed again and is not a reuse of the first. Values are compared exactly (the same
code on the same machine must give the same bits); only the run id, the time stamp and
the file locations may differ.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from typer.testing import CliRunner

from ringpepcert import mcp_server
from ringpepcert.cli import app
from ringpepcert.names import (
    ENV_ALLOWED_DIRS,
    ENV_BUNDLE_DIRS,
    ENV_LANG,
    ENV_OUTPUT_DIR,
    ENV_STATE_DIR,
)

pytestmark = [pytest.mark.e2e, pytest.mark.anyio]

CLEAN_ENV: dict[str, str | None] = dict.fromkeys(
    (ENV_ALLOWED_DIRS, ENV_BUNDLE_DIRS, ENV_LANG, ENV_OUTPUT_DIR, ENV_STATE_DIR)
)
RUN_SPECIFIC_HEADER_KEYS = ("run_id", "created")
RUN_SPECIFIC_STATUS_KEYS = ("run_id", "run_dir", "report_path", "files", "next_step")


def cli_json(state: Path, *args: str) -> dict[str, Any]:
    command = ["--state-dir", str(state), "--lang", "en", *args]
    done = CliRunner().invoke(app, command, env=CLEAN_ENV)
    assert done.exit_code == 0, done.stderr
    return json.loads(done.stdout)


async def mcp_json(client: Client, name: str, **arguments: Any) -> dict[str, Any]:
    result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content
    assert isinstance(result.structured_content, dict)
    return result.structured_content


def stored_result(run: dict[str, Any]) -> dict[str, Any]:
    return json.loads(Path(run["files"]["result.json"]).read_text(encoding="utf-8"))


def without(mapping: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: v for k, v in mapping.items() if k not in keys}


# The Protenix layout folder records no condition, so it is run with each answer to the
# declare_condition question: "unknown" (evidence-only) and the condition of the built-in B2
# baseline bundle (probabilities from that bundle).
@pytest.mark.parametrize(
    ("example", "condition"),
    [
        ("cyc8_copy", None),
        ("protenix_copy", "unknown"),
        ("protenix_copy", "holo_receptor_template_given"),
    ],
)
async def test_cli_and_mcp_give_identical_rows_and_headers(
    example: str,
    condition: str | None,
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case_dir: Path = request.getfixturevalue(example)
    state_cli, state_mcp = tmp_path / "state_cli", tmp_path / "state_mcp"
    cli_condition = () if condition is None else ("--condition", condition)
    mcp_condition = {} if condition is None else {"condition": condition}

    # --- command line
    cli_validation = cli_json(state_cli, "validate", str(case_dir), *cli_condition)
    cli_run = cli_json(state_cli, "analyze", cli_validation["case_handle"])
    cli_report = cli_json(state_cli, "report", cli_run["run_id"], "--top-n", "25")

    # --- MCP server (get_report has no withheld_n argument; both sides use the core default)
    monkeypatch.setattr(mcp_server, "_configured", {})
    mcp_server.configure(allow_dirs=[str(tmp_path)], state_dir=str(state_mcp), lang="en", env={})
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        mcp_validation = await mcp_json(
            client, "validate_case", path=str(case_dir), **mcp_condition
        )
        mcp_run = await mcp_json(client, "analyze_case", case_handle=mcp_validation["case_handle"])
        mcp_report = await mcp_json(client, "get_report", run_id=mcp_run["run_id"], top_n=25)

    # Two separate computations, not one run returned twice.
    assert cli_run["reused"] is False and mcp_run["reused"] is False
    assert cli_run["run_id"] != mcp_run["run_id"]
    assert cli_run["run_dir"] != mcp_run["run_dir"]

    # The handle depends on the input files and the roles only, not on the interface.
    assert cli_validation == mcp_validation

    # The whole RunStatus, not a selection of keys: bundle kind, label basis, warnings (the
    # bundle notice or the evidence-only sentence) and errors are part of what the caller
    # is told. Only the run id, the locations, and the next step (which quotes the run id)
    # belong to one run.
    assert without(cli_run, RUN_SPECIFIC_STATUS_KEYS) == without(mcp_run, RUN_SPECIFIC_STATUS_KEYS)
    assert set(RUN_SPECIFIC_STATUS_KEYS) <= set(cli_run)  # the excluded keys do exist
    assert sorted(cli_run["files"]) == sorted(mcp_run["files"])
    assert cli_run["next_step"].replace(cli_run["run_id"], "<run>") == mcp_run["next_step"].replace(
        mcp_run["run_id"], "<run>"
    )
    assert cli_run["run_id"] in cli_run["next_step"]
    assert cli_run["warnings"]  # both examples carry at least one warning to compare

    cli_stored, mcp_stored = stored_result(cli_run), stored_result(mcp_run)
    assert cli_stored["scored"] == mcp_stored["scored"]  # ids, counts and p_contact, exactly
    assert cli_stored["withheld"] == mcp_stored["withheld"]
    assert len(cli_stored["scored"]) + len(cli_stored["withheld"]) == cli_run["candidate_count"]
    assert cli_run["candidate_count"] > 0
    assert without(cli_stored["header"], RUN_SPECIFIC_HEADER_KEYS) == without(
        mcp_stored["header"], RUN_SPECIFIC_HEADER_KEYS
    )

    assert cli_report["scored"] == mcp_report["scored"]
    assert cli_report["withheld"] == mcp_report["withheld"]
    assert cli_report["interpretation"] == mcp_report["interpretation"]
    assert cli_report["scored_truncated"] == mcp_report["scored_truncated"]
    assert cli_report["withheld_truncated"] == mcp_report["withheld_truncated"]
    assert without(cli_report["header"], RUN_SPECIFIC_HEADER_KEYS) == without(
        mcp_report["header"], RUN_SPECIFIC_HEADER_KEYS
    )
    assert sorted(cli_report["files"]) == sorted(mcp_report["files"])  # same file names
    # Nothing of the report document is left uncompared except the two location fields.
    assert set(cli_report) == set(mcp_report)
    assert without(cli_report, ("header", "files", "report_path")) == without(
        mcp_report, ("header", "files", "report_path")
    )


async def test_the_comparison_notices_a_status_field_changed_on_one_side(
    cyc8_copy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check of the check (interfaces-10): a divergence in a RunStatus field is seen.

    The old comparison looked at five keys (status, bundle id, three counts) and passed
    when one interface returned no warnings, no bundle kind and no label basis. Here the
    MCP side gets exactly that mutation (the core function is wrapped for restricted
    settings only, which is the server's side), and the whole-document comparison used
    above must tell the two documents apart, while the old five keys still agree.
    """
    real = mcp_server.core.analyze_case

    def mutated(case_handle: str, **kwargs: Any) -> Any:
        status = real(case_handle, **kwargs)
        if kwargs["settings"].allowed_roots is not None:
            status = status.model_copy(
                update={"warnings": [], "bundle_kind": None, "label_basis": None}
            )
        return status

    monkeypatch.setattr(mcp_server.core, "analyze_case", mutated)
    cli_validation = cli_json(tmp_path / "state_cli", "validate", str(cyc8_copy))
    cli_run = cli_json(tmp_path / "state_cli", "analyze", cli_validation["case_handle"])
    monkeypatch.setattr(mcp_server, "_configured", {})
    mcp_server.configure(
        allow_dirs=[str(tmp_path)], state_dir=str(tmp_path / "state_mcp"), lang="en", env={}
    )
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        mcp_validation = await mcp_json(client, "validate_case", path=str(cyc8_copy))
        mcp_run = await mcp_json(client, "analyze_case", case_handle=mcp_validation["case_handle"])

    for key in ("status", "bundle_id", "candidate_count", "scored_count", "withheld_count"):
        assert cli_run[key] == mcp_run[key], key  # the old comparison: no difference seen
    differing = {
        key for key in without(cli_run, RUN_SPECIFIC_STATUS_KEYS) if cli_run[key] != mcp_run[key]
    }
    assert differing == {"warnings", "bundle_kind", "label_basis"}
