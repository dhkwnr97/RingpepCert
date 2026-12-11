"""The real server process over stdio, started the way a host starts it.

This is the test that exercises the wire: JSON-RPC framing, serialisation of the result
models, and a clean stdout (a stray print in the server would break the first message).
The child is started in an unrelated working directory with an explicit environment and
with an unexpanded host placeholder among its arguments.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, StdioServerParameters
from typer.testing import CliRunner

from ringpepcert.cli import app
from ringpepcert.contracts import ReportSummary, RunStatus, ValidationResult
from ringpepcert.names import (
    DEFAULT_OUTPUT_DIRNAME,
    ENV_ALLOWED_DIRS,
    ENV_BUNDLE_DIRS,
    ENV_LANG,
    ENV_OUTPUT_DIR,
    ENV_STATE_DIR,
)

pytestmark = [pytest.mark.e2e, pytest.mark.anyio]

PLACEHOLDER = "${user_config.allowed_directories}"


async def call(client: Client, name: str, **arguments: Any) -> dict[str, Any]:
    result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content
    assert isinstance(result.structured_content, dict)
    return result.structured_content


async def test_full_flow_over_stdio(
    cyc8_copy: Path, example_dir: Path, tmp_path: Path, state_dir: Path
) -> None:
    elsewhere = tmp_path / "started here"
    elsewhere.mkdir()
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ringpepcert", "mcp", "--allow-dir", str(cyc8_copy), PLACEHOLDER],
        # The SDK passes only a short allow-list of variables to the child, plus these.
        env={ENV_STATE_DIR: str(state_dir), ENV_LANG: "en"},
        cwd=elsewhere,
    )
    async with Client(server, read_timeout_seconds=120) as client:
        tools = (await client.list_tools()).tools
        assert [tool.name for tool in tools] == ["validate_case", "analyze_case", "get_report"]
        assert all(tool.output_schema is not None for tool in tools)

        validation = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(cyc8_copy))
        )
        assert validation.status == "supported"
        status = RunStatus.model_validate(
            await call(client, "analyze_case", case_handle=validation.case_handle)
        )
        assert status.status == "completed"
        report_document = await call(client, "get_report", run_id=status.run_id)
        summary = ReportSummary.model_validate(report_document)

        # Only --allow-dir counts: the placeholder was dropped, not turned into a folder.
        refused = await call(client, "validate_case", path=str(example_dir))
        assert [e["code"] for e in refused["errors"]] == ["path_not_allowed"]

        unknown = await client.call_tool("get_report", {"run_id": "run_20260101_000000_abcdef"})
        assert unknown.is_error and "unknown_run" in unknown.content[0].text

    assert status.run_dir is not None
    run_dir = Path(status.run_dir)
    assert run_dir.parent == cyc8_copy.resolve() / DEFAULT_OUTPUT_DIRNAME
    assert summary.report_path == str(run_dir / "report.html")
    assert {"report.html", "contacts_scored.csv", "contacts_withheld.csv", "result.json"} <= set(
        summary.files
    )
    for path in summary.files.values():
        assert Path(path).is_file()
    assert summary.header.scored_count == status.scored_count
    assert len(summary.scored) == min(5, status.scored_count)  # top_n defaults to 5
    assert summary.header.bundle_notice
    assert (state_dir / "runs" / f"{status.run_id}.json").is_file()  # state went where it was told
    assert list(elsewhere.iterdir()) == []  # and nothing into the working directory

    # interfaces-10: the report that crossed the wire is, as a whole document, the report the
    # command line prints for the same run from the same state folder (same language).
    clean = dict.fromkeys(
        (ENV_ALLOWED_DIRS, ENV_BUNDLE_DIRS, ENV_LANG, ENV_OUTPUT_DIR, ENV_STATE_DIR)
    )
    command = ["--state-dir", str(state_dir), "--lang", "en", "report", status.run_id or ""]
    done = CliRunner().invoke(app, command, env=clean)
    assert done.exit_code == 0, done.stderr
    assert json.loads(done.stdout) == report_document


async def test_regression_relative_path_is_refused_whatever_the_working_directory(
    cyc8_copy: Path, tmp_path: Path, state_dir: Path
) -> None:
    """interfaces-1, over the wire: the answer must not depend on where the host started the server.

    The server is started inside the allowed folder, so the relative path ``cyc8_demo``
    names an existing, allowed case folder when it is joined to the working directory.
    Before, that call was accepted here and refused (as "outside the allowed folders",
    naming a folder the user never typed) when the same server was started elsewhere.
    Now a relative path is refused in both situations with ``path_not_found`` and a hint
    that asks for the full path; the absolute path of the same folder is accepted.
    """
    assert cyc8_copy.parent == tmp_path
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ringpepcert", "mcp", "--allow-dir", str(tmp_path)],
        env={ENV_STATE_DIR: str(state_dir), ENV_LANG: "en"},
        cwd=tmp_path,
    )
    async with Client(server, read_timeout_seconds=120) as client:
        relative = ValidationResult.model_validate(
            await call(client, "validate_case", path=cyc8_copy.name)
        )
        absolute = await call(client, "validate_case", path=str(cyc8_copy))
        handle = absolute["case_handle"]
        run = RunStatus.model_validate(
            await call(client, "analyze_case", case_handle=handle, output_dir="relative_out")
        )
    assert relative.status == "input_unreadable"
    assert [e.code for e in relative.errors] == ["path_not_found"]
    assert "is not an absolute path" in relative.errors[0].message
    assert "full path" in (relative.errors[0].hint or "")
    assert absolute["status"] == "supported"
    assert run.status == "failed"
    assert [e.code for e in run.errors] == ["path_not_found"]
    assert "output_dir" in (run.errors[0].hint or "")
    assert not (tmp_path / "relative_out").exists()
