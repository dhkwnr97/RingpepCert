"""The demo path in one test: what a user ends up with after "analyse the files in folder X".

The calling model would run validate_case -> analyze_case -> get_report through the MCP
server; this test does the same with the SDK's in-process client on a copy of the
``cyc8_demo`` example and checks the things the user has to see at the end.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from mcp import Client

from ringpepcert import mcp_server
from ringpepcert.contracts import ReportSummary, RunStatus, ValidationResult

pytestmark = [pytest.mark.smoke, pytest.mark.anyio]


async def test_demo_path_from_folder_to_report(
    cyc8_copy: Path, tmp_path: Path, state_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_server, "_configured", {})
    mcp_server.configure(allow_dirs=[str(tmp_path)], state_dir=str(state_dir), env={})

    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        first = await client.call_tool("validate_case", {"path": str(cyc8_copy)})
        validation = ValidationResult.model_validate(first.structured_content)
        assert validation.status == "supported", validation.errors
        second = await client.call_tool("analyze_case", {"case_handle": validation.case_handle})
        status = RunStatus.model_validate(second.structured_content)
        assert status.status == "completed", status.errors
        third = await client.call_tool("get_report", {"run_id": status.run_id})
        assert not third.is_error
        summary = ReportSummary.model_validate(third.structured_content)

    # A run folder next to the input, with the report and the tables.
    assert status.run_dir is not None
    run_dir = Path(status.run_dir)
    assert run_dir.is_relative_to(cyc8_copy.resolve())
    for name in (
        "report.html",
        "contacts_scored.csv",
        "contacts_withheld.csv",
        "pair_features.csv",
    ):
        assert Path(summary.files[name]) == run_dir / name
        assert (run_dir / name).stat().st_size > 0
    assert summary.report_path == str(run_dir / "report.html")

    # The run record names the kind of bundle that produced the numbers, and both times.
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert {"bundle_kind", "label_basis", "started", "finished", "tool_version"} <= set(record)
    assert record["bundle_kind"] == summary.header.bundle_kind == "synthetic_fixture"

    # Top contacts, each with a probability, highest first.
    assert len(summary.scored) == 5
    probabilities = [row.p_contact for row in summary.scored]
    assert all(0.0 <= p <= 1.0 for p in probabilities)
    assert probabilities == sorted(probabilities, reverse=True)
    assert summary.header.scored_count == summary.header.candidate_count
    assert summary.header.withheld_count == len(summary.withheld) == 0

    # The synthetic-bundle notice reaches the chat reply and the report file.
    notice = summary.header.bundle_notice
    assert summary.header.bundle_kind == "synthetic_fixture"
    assert notice and notice in status.warnings
    offered = {b.bundle_id: b.notice for b in validation.bundles}
    assert offered[summary.header.bundle_id or ""] == notice
    html = (run_dir / "report.html").read_text(encoding="utf-8")
    assert notice.split(":")[0] in html
    assert "synthetic" in html.lower()

    # Sentences that say what the numbers mean and that this bundle is not evidence.
    assert len(summary.interpretation) >= 2
    assert any("p_contact" in line for line in summary.interpretation)
    assert any("synthetic" in line.lower() for line in summary.interpretation)
