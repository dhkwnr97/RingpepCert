"""The MCP server through the SDK's in-process client (no subprocess, no wire format).

The server object is the module-level ``ringpepcert.mcp_server.mcp``; each test gives it
settings that allow only ``tmp_path``. The in-process modern connection does not
serialise messages, so the stdio test covers the wire; here the tool contract, the error
paths and the question/answer flow are checked.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from ringpepcert import core, mcp_server
from ringpepcert.contracts import ReportSummary, RunStatus, ValidationResult
from ringpepcert.names import ENV_ALLOWED_DIRS, MCP_SERVER_NAME
from ringpepcert.predict.bundle import list_bundles
from ringpepcert.settings import Settings, builtin_bundle_dir

pytestmark = [pytest.mark.e2e, pytest.mark.anyio]

TOOL_NAMES = ["validate_case", "analyze_case", "get_report"]
SYNTHETIC_BUNDLE = "synthetic-fixture-v1"


@pytest.fixture(autouse=True)
def server_settings(tmp_path: Path, state_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Server settings for one test: only ``tmp_path`` is allowed, no ambient environment."""
    monkeypatch.setattr(mcp_server, "_configured", {})
    return mcp_server.configure(allow_dirs=[str(tmp_path)], state_dir=str(state_dir), env={})


async def call(client: Client, name: str, **arguments: Any) -> dict[str, Any]:
    """Call a tool that is expected to succeed and return its structured content."""
    result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content
    assert isinstance(result.structured_content, dict)
    # The text block is the same object as JSON, for hosts that show only text.
    assert json.loads(result.content[0].text) == result.structured_content
    return result.structured_content


def write_two_chain_case(
    folder: Path, *, gap: float = 4.0, engine: str = "synthetic-fixture"
) -> Path:
    """A case whose roles cannot be inferred: two polymer chains of equal length, no links.

    Chains A and B hold three GLY each with the same atom layout; chain B is chain A moved
    along y by ``gap + 0.1 * k`` in pose ``k`` (``gap`` = 4.0 unless given). Every atom of
    chain A has y = 0 and every atom of chain B has y = the shift, so two atoms of the two
    chains are at least the shift apart, and equal atoms of ``A:i`` and ``B:i`` exactly
    the shift. With ``gap = 4.0`` the minimum heavy-atom distance of the pair
    ``(B:i, A:i)`` is 4.0, 4.1, 4.2, 4.3, 4.4 over the five poses. All five are <= 4.5,
    hence k_label = 5 and k8 = 5, the minimum is 4.0 and the median is 4.2. With
    ``gap = 60.0`` no atom pair of the two chains is within 60 A in any pose, so no residue
    pair comes within the 8 A candidate radius: the candidate set is empty.
    """
    folder.mkdir(parents=True)
    atoms = (
        ("N", "N", 0.0, 0.0),
        ("C", "CA", 1.2, 0.5),
        ("C", "C", 2.4, 0.0),
        ("O", "O", 2.4, 1.2),
    )
    head = [
        "loop_",
        "_entity.id",
        "_entity.type",
        "1 polymer",
        "2 polymer",
        "#",
        "loop_",
        "_entity_poly.entity_id",
        "_entity_poly.pdbx_strand_id",
        "_entity_poly.type",
        "1 A polypeptide(L)",
        "2 B polypeptide(L)",
        "#",
        "loop_",
        "_entity_poly_seq.entity_id",
        "_entity_poly_seq.hetero",
        "_entity_poly_seq.mon_id",
        "_entity_poly_seq.num",
        *(f"{entity} n GLY {seq}" for entity in (1, 2) for seq in (1, 2, 3)),
        "#",
        "loop_",
        "_atom_site.group_PDB",
        "_atom_site.type_symbol",
        "_atom_site.label_atom_id",
        "_atom_site.label_alt_id",
        "_atom_site.label_comp_id",
        "_atom_site.label_asym_id",
        "_atom_site.label_entity_id",
        "_atom_site.label_seq_id",
        "_atom_site.pdbx_PDB_ins_code",
        "_atom_site.auth_seq_id",
        "_atom_site.auth_comp_id",
        "_atom_site.auth_asym_id",
        "_atom_site.auth_atom_id",
        "_atom_site.B_iso_or_equiv",
        "_atom_site.Cartn_x",
        "_atom_site.Cartn_y",
        "_atom_site.Cartn_z",
        "_atom_site.pdbx_PDB_model_num",
        "_atom_site.id",
        "_atom_site.occupancy",
    ]
    for k in range(5):
        rows: list[str] = []
        for chain, entity, y in (("A", 1, 0.0), ("B", 2, gap + 0.1 * k)):
            for seq in (1, 2, 3):
                for element, name, dx, z in atoms:
                    x = 3.8 * (seq - 1) + dx
                    rows.append(
                        f"ATOM {element} {name} . GLY {chain} {entity} {seq} . {seq} GLY {chain} "
                        f"{name} 50.00 {x:.3f} {y:.3f} {z:.3f} 1 {len(rows) + 1} 1.0"
                    )
        text = "\n".join([f"data_two_chain_pose_{k}", "#", *head, *rows, "#"]) + "\n"
        (folder / f"pose_{k}.cif").write_text(text, encoding="utf-8", newline="\n")
    manifest = {
        "schema_version": "ringpepcert.case.v1",
        "case_id": "two_chain",
        "engine": engine,
        "condition": "synthetic",
        "poses": [f"pose_{k}.cif" for k in range(5)],
    }
    (folder / "case.json").write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    return folder


async def test_tool_list_is_the_three_tools_with_schemas_and_annotations() -> None:
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        assert client.server_info is not None
        assert client.server_info.name == MCP_SERVER_NAME
        assert client.server_info.version
        for name in TOOL_NAMES:  # the instructions name the flow the model has to follow
            assert name in (client.instructions or "")
        tools = (await client.list_tools()).tools

    assert [tool.name for tool in tools] == TOOL_NAMES
    by_name = {tool.name: tool for tool in tools}
    for tool in tools:
        assert tool.title and tool.description
        assert tool.input_schema["type"] == "object"
        for argument, schema in tool.input_schema["properties"].items():
            assert schema.get("description"), f"{tool.name}.{argument} has no description"
        assert tool.output_schema is not None and tool.output_schema["type"] == "object"
        assert tool.annotations is not None
        assert tool.annotations.open_world_hint is False
    assert by_name["validate_case"].input_schema["required"] == ["path"]
    assert list(by_name["validate_case"].input_schema["properties"]) == [
        "path",
        "peptide_chains",
        "receptor_chains",
        "case_choice",
        "condition",
    ]
    assert by_name["analyze_case"].input_schema["required"] == ["case_handle"]
    assert by_name["get_report"].input_schema["required"] == ["run_id"]
    assert by_name["validate_case"].annotations.read_only_hint is True
    assert by_name["get_report"].annotations.read_only_hint is True
    analyze = by_name["analyze_case"].annotations
    assert (analyze.read_only_hint, analyze.destructive_hint, analyze.idempotent_hint) == (
        False,
        False,
        True,
    )
    # The published schema itself keeps a probability out of withheld rows.
    report_defs = by_name["get_report"].output_schema["$defs"]
    assert "p_contact" in report_defs["ScoredContact"]["required"]
    assert "p_contact" not in report_defs["WithheldContact"]["properties"]
    assert report_defs["WithheldContact"]["additionalProperties"] is False


async def test_full_flow_returns_the_contract_models(cyc8_copy: Path) -> None:
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        validation = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(cyc8_copy))
        )
        assert validation.status == "supported"
        assert validation.default_bundle == SYNTHETIC_BUNDLE
        assert validation.roles is not None and validation.roles.source == "declared"

        status = RunStatus.model_validate(
            await call(client, "analyze_case", case_handle=validation.case_handle)
        )
        assert status.status == "completed"
        assert status.bundle_kind == "synthetic_fixture"
        assert status.scored_count == status.candidate_count > 0
        assert status.report_path is not None and Path(status.report_path).is_file()

        summary = ReportSummary.model_validate(
            await call(client, "get_report", run_id=status.run_id, top_n=3)
        )
    assert summary.header.run_id == status.run_id
    assert summary.header.scored_count == status.scored_count
    assert len(summary.scored) == 3 and summary.scored_truncated
    assert summary.header.bundle_notice
    assert summary.interpretation
    assert summary.files == status.files
    assert all(Path(path).is_file() for path in summary.files.values())


async def test_path_outside_the_allowed_folders_is_refused_with_a_hint(
    example_dir: Path, cyc8_copy: Path, tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside") / "runs"
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        # The committed example lies outside tmp_path, the only allowed folder.
        refused = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(example_dir))
        )
        assert refused.status == "input_unreadable"
        assert refused.case_handle is None
        assert [e.code for e in refused.errors] == ["path_not_allowed"]
        hint = refused.errors[0].hint or ""
        assert str(tmp_path.resolve()) in hint  # the hint lists what is allowed ...
        assert ENV_ALLOWED_DIRS in hint  # ... and names the setting to change

        # The same rule holds for an output folder the model passes.
        validation = await call(client, "validate_case", path=str(cyc8_copy))
        failed = RunStatus.model_validate(
            await call(
                client,
                "analyze_case",
                case_handle=validation["case_handle"],
                output_dir=str(outside),
            )
        )
    assert failed.status == "failed"
    assert [e.code for e in failed.errors] == ["path_not_allowed"]
    assert not outside.exists()
    # predict-12: the refusal of an output folder talks about the output, not about the input.
    assert "may write to" in failed.errors[0].message
    hint = failed.errors[0].hint or ""
    assert "output" in hint and str(tmp_path.resolve()) in hint
    assert "Move the input" not in hint


async def test_needs_input_question_is_answered_with_chain_ids(
    tmp_path: Path, server_settings: Settings
) -> None:
    case_dir = write_two_chain_case(tmp_path / "two_chain")
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        asked = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(case_dir))
        )
        assert asked.status == "needs_input"
        assert asked.case_handle is None
        assert [q.id for q in asked.questions] == ["declare_roles"]
        question = asked.questions[0]
        assert [option.split(":")[0] for option in question.options] == ["A", "B"]
        assert "peptide_chains" in question.how_to_answer

        wrong = ValidationResult.model_validate(
            await call(
                client,
                "validate_case",
                path=str(case_dir),
                peptide_chains=["Z"],
                receptor_chains=["A"],
            )
        )
        assert wrong.status == "needs_input"
        assert [e.code for e in wrong.errors] == ["roles_invalid"]

        answered = ValidationResult.model_validate(
            await call(
                client,
                "validate_case",
                path=str(case_dir),
                peptide_chains=["B"],
                receptor_chains=["A"],
            )
        )
        assert answered.status == "supported"
        assert answered.roles is not None and answered.roles.source == "arguments"
        assert {c.chain_id: c.role for c in answered.chains} == {"A": "receptor", "B": "peptide"}

        status = await call(client, "analyze_case", case_handle=answered.case_handle)
        assert status["status"] == "completed"
        summary = ReportSummary.model_validate(
            await call(client, "get_report", run_id=status["run_id"], top_n=25)
        )

    assert summary.header.roles_source == "arguments"
    assert (summary.header.peptide_chains, summary.header.receptor_chains) == (["B"], ["A"])
    rows = {(r.peptide_residue_id, r.receptor_residue_id): r for r in summary.scored}
    row = rows[("B:2:GLY", "A:2:GLY")]  # hand-computed in write_two_chain_case
    assert (row.k_label, row.k8) == (5, 5)
    assert row.min_distance_A == pytest.approx(4.0, abs=1e-9)
    assert row.median_distance_A == pytest.approx(4.2, abs=1e-9)
    # k_label = 5 of 5 is raw score 1.0, the last knot of the synthetic bundle's calibrator.
    bundle = next(b for b, _, _ in list_bundles(server_settings) if b.bundle_id == SYNTHETIC_BUNDLE)
    calibrator = bundle.members[0].calibrator
    assert len(bundle.members) == 1 and calibrator.x[-1] == 1.0
    assert row.p_contact == calibrator.y[-1]


async def test_stale_handle_after_a_pose_file_is_modified(cyc8_copy: Path) -> None:
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        validation = await call(client, "validate_case", path=str(cyc8_copy))
        with (cyc8_copy / "pose_3.cif").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write("# edited after validate_case\n")
        failed = RunStatus.model_validate(
            await call(client, "analyze_case", case_handle=validation["case_handle"])
        )
        assert failed.status == "failed"
        assert failed.run_id is None
        assert [e.code for e in failed.errors] == ["stale_handle"]
        assert "validate_case" in (failed.errors[0].hint or "")

        # Validating again gives a different handle, and that one works.
        renewed = await call(client, "validate_case", path=str(cyc8_copy))
        assert renewed["case_handle"] != validation["case_handle"]
        status = await call(client, "analyze_case", case_handle=renewed["case_handle"])
        assert status["status"] == "completed"


async def test_analyze_twice_without_request_id_reuses_the_run(cyc8_copy: Path) -> None:
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        handle = (await call(client, "validate_case", path=str(cyc8_copy)))["case_handle"]
        first = await call(client, "analyze_case", case_handle=handle)
        second = await call(client, "analyze_case", case_handle=handle)
        assert (first["reused"], second["reused"]) == (False, True)
        assert second["run_id"] == first["run_id"]
        assert second["files"] == first["files"]

        # A request id names a separate request: new run once, then the same run again.
        other = await call(client, "analyze_case", case_handle=handle, request_id="retry-1")
        repeat = await call(client, "analyze_case", case_handle=handle, request_id="retry-1")
        assert other["reused"] is False and other["run_id"] != first["run_id"]
        assert (repeat["reused"], repeat["run_id"]) == (True, other["run_id"])


async def test_get_report_for_an_unknown_run_is_a_readable_tool_error() -> None:
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        result = await client.call_tool("get_report", {"run_id": "run_20260101_000000_abcdef"})
    assert result.is_error
    assert result.structured_content is None
    text = result.content[0].text
    assert "unknown_run" in text
    assert "Next step: Use the run_id returned by analyze_case." in text


async def test_legacy_handshake_serves_the_same_tools(cyc8_copy: Path) -> None:
    """A client of the handshake era (``initialize``) gets the same tool list and results."""
    async with Client(mcp_server.mcp, raise_exceptions=True) as modern:
        modern_version = modern.protocol_version
    async with Client(mcp_server.mcp, mode="legacy") as legacy:
        assert legacy.protocol_version != modern_version
        tools = (await legacy.list_tools()).tools
        assert [tool.name for tool in tools] == TOOL_NAMES
        assert all(tool.output_schema is not None for tool in tools)
        validation = await call(legacy, "validate_case", path=str(cyc8_copy))
    assert validation["status"] == "supported"


# --------------------------------------------------------------------------- review regressions


def flat(text: str) -> str:
    """Text with every run of white space as one blank (a rule may wrap differently per file)."""
    return " ".join(text.split())


def make_bundle(folder: Path, bundle_id: str, **changes: Any) -> Path:
    """Write an edited copy of the built-in synthetic bundle; no SHA256SUMS, so it loads unchecked."""
    source = builtin_bundle_dir() / f"{SYNTHETIC_BUNDLE}.bundle.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    data.update(bundle_id=bundle_id, **changes)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{bundle_id}.bundle.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


async def test_regression_texts_claim_no_calibration_and_state_the_built_in_bundles(
    protenix_copy: Path,
) -> None:
    """interfaces-3 / rules-3 / rules-4: what the calling model reads before and after a call.

    Before: the instructions called p_contact "the calibrated probability", the result
    schema said "Calibrated probability", and every Protenix folder got the warning
    "Calibration was established only for holo_receptor_template_given". Whether a
    probability is calibrated is the statement of a bundle, not of the tool, so the tool's
    own texts still make none of the three claims.

    The sentence about the built-in bundles is tied to their kinds: it names the synthetic
    example and the DEV-calibrated B2 baseline with its scope and status, and the test fails
    when the built-in kinds change until the texts are changed.
    """
    built_in = Settings(
        allowed_roots=None, state_dir=Path("unused"), bundle_dirs=(builtin_bundle_dir(),), lang="en"
    )
    kinds = {bundle.bundle_kind for bundle, _digest, _path in list_bundles(built_in)}
    assert kinds == {"synthetic_fixture", "baseline_b2_dev", "provisional_dev"}
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        instructions = flat(client.instructions or "")
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        validation = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy))
        )
    assert mcp_server.BUILT_IN_BUNDLES_NOTE in instructions
    assert "synthetic example bundle only" not in instructions  # the 0.1.0 sentence
    for phrase in ("B2 baseline", "not evaluated on TEST", "provisional", "Protenix-v2"):
        assert phrase in mcp_server.BUILT_IN_BUNDLES_NOTE, phrase
    assert "calibrated probability" not in instructions
    assert "probability given by that bundle" in instructions
    p_contact = tools["get_report"].output_schema["$defs"]["ScoredContact"]["properties"][
        "p_contact"
    ]
    assert "alibrated" not in p_contact["description"]
    assert "bundle_kind" in p_contact["description"]

    # The Protenix layout folder records no condition: the built-in B2 bundle makes the
    # tool ask, and no tool text claims a calibration.
    assert validation.status == "needs_input"
    assert [q.id for q in validation.questions] == ["declare_condition"]
    for text in (*validation.warnings, validation.next_step, validation.questions[0].text):
        assert "was established" not in text
        assert "Calibration" not in text and "calibrated" not in text


async def test_regression_instructions_description_next_step_and_skill_agree_on_unsupported(
    tmp_path: Path, repo_root: Path
) -> None:
    """interfaces-5: one rule, in four places, for status ``unsupported`` with a case_handle.

    Before: the instructions did not mention ``unsupported`` (so the plain order "validate,
    analyze, report" applied), while the tool description, next_step and the skill said
    to stop and call analyze_case only if the user wants the evidence-only table. The rule
    now reads the same everywhere: say that no probabilities exist for this input, then
    continue with analyze_case and get_report and present the result as evidence-only.
    """
    # An engine that no installed bundle lists: unsupported with a handle and no question.
    # (The Protenix layout folder would get the declare_condition question first.)
    other = write_two_chain_case(tmp_path / "other_engine", engine="other-engine")
    roles = {"peptide_chains": ["B"], "receptor_chains": ["A"]}
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        instructions = client.instructions or ""
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        validation = await call(client, "validate_case", path=str(other), **roles)
        assert validation["status"] == "unsupported" and validation["case_handle"]
        # Following the rule gives an evidence-only result without a further question.
        run = await call(client, "analyze_case", case_handle=validation["case_handle"])
        report = await call(client, "get_report", run_id=run["run_id"])
    skill = (
        repo_root / "packaging" / "skill" / "ringpepcert-contact-report" / "SKILL.md"
    ).read_text(encoding="utf-8")
    texts = {
        "instructions": instructions,
        "validate_case description": tools["validate_case"].description or "",
        "next_step": validation["next_step"],
        "skill": skill,
    }
    for name, text in texts.items():
        text = flat(text).replace("`", "").replace("'", "")
        assert "unsupported" in text or name == "next_step", name
        assert "no probabilities exist for this input" in text, name
        assert "continue with analyze_case and get_report" in text, name
        assert "present the result as evidence-only" in text, name
        for old_rule in ("only if they want", "only if the user wants", "for this engine yet"):
            assert old_rule not in text, (name, old_rule)
    assert validation["next_step"] == core.UNSUPPORTED_NEXT_STEP
    assert (run["status"], run["bundle_id"]) == ("partial", None)
    assert report["header"]["bundle_id"] is None and report["scored"] == []


async def test_declare_condition_question_is_answered_through_the_condition_argument(
    protenix_copy: Path, tmp_path: Path, state_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lead's rule, over the server: a condition is declared by the user or not used at all.

    With a bundle for engine protenix-v2 that is restricted to one condition, the folder
    (which records no condition) gets a ``declare_condition`` question and no handle. The
    answer goes into the ``condition`` argument: the bundle's condition gives a scored
    run whose header carries the declared condition; ``unknown`` gives the evidence-only
    path and is not answered with the same question. The extra bundle is of kind
    provisional_dev, so it comes before the built-in B2 baseline (baseline_b2_dev) of the
    same engine and condition. The second half shows the shipped state: the built-in B2
    bundle alone raises the same question.
    """
    holo = "holo_receptor_template_given"
    bundles = tmp_path / "bundles"
    make_bundle(
        bundles,
        "px-holo-v1",
        engines=["protenix-v2"],
        conditions=[holo],
        bundle_kind="provisional_dev",
        label_basis="provisional",
    )
    monkeypatch.setattr(mcp_server, "_configured", {})
    mcp_server.configure(
        allow_dirs=[str(tmp_path)], state_dir=str(state_dir), bundle_dirs=[str(bundles)], env={}
    )
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        asked = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy))
        )
        assert (asked.status, asked.case_handle) == ("needs_input", None)
        assert [q.id for q in asked.questions] == ["declare_condition"]
        assert asked.questions[0].options == [holo, "unknown"]
        assert "condition" in asked.questions[0].how_to_answer

        declared = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy), condition=holo)
        )
        assert (declared.status, declared.default_bundle) == ("supported", "px-holo-v1")
        run = await call(client, "analyze_case", case_handle=declared.case_handle)
        report = ReportSummary.model_validate(
            await call(client, "get_report", run_id=run["run_id"])
        )
        assert (report.header.bundle_id, report.header.condition) == ("px-holo-v1", holo)
        assert any("declared by the caller" in w for w in report.header.warnings)

        unknown = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy), condition="unknown")
        )
        assert (unknown.status, unknown.questions) == ("unsupported", [])
        assert unknown.case_handle is not None
        evidence = await call(client, "analyze_case", case_handle=unknown.case_handle)
        assert (evidence["status"], evidence["bundle_id"]) == ("partial", None)

    monkeypatch.setattr(mcp_server, "_configured", {})
    mcp_server.configure(allow_dirs=[str(tmp_path)], state_dir=str(state_dir), env={})
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        shipped = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy))
        )
    assert (shipped.status, shipped.case_handle) == ("needs_input", None)
    assert [q.id for q in shipped.questions] == ["declare_condition"]
    assert shipped.questions[0].options == [holo, "unknown"]


async def test_regression_run_without_candidates_is_partial_without_a_bundle_and_completed_with_one(
    tmp_path: Path,
) -> None:
    """predict-8 / interfaces-4: the empty candidate set (0 scored of 0 candidates).

    ``completed`` is defined as "a bundle was used and every candidate pair has a
    probability". With no candidate pair the second half is true for any run, so the
    status used to be ``completed`` even without a bundle, which reads as a finished
    probability run. Chain B is 60 A away from chain A in every pose (see
    ``write_two_chain_case``), so the candidate set is empty by construction.

    * engine without a bundle: ``partial``, bundle_id null, all counts 0;
    * the same geometry with the synthetic bundle: ``completed`` with the warning that
      the result is empty.
    """
    far_other = write_two_chain_case(tmp_path / "far_other", gap=60.0, engine="other-engine")
    far_synth = write_two_chain_case(tmp_path / "far_synth", gap=60.0)
    roles = {"peptide_chains": ["B"], "receptor_chains": ["A"]}
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        validation = await call(client, "validate_case", path=str(far_other), **roles)
        assert validation["status"] == "unsupported"
        evidence = RunStatus.model_validate(
            await call(client, "analyze_case", case_handle=validation["case_handle"])
        )
        validation = await call(client, "validate_case", path=str(far_synth), **roles)
        assert validation["status"] == "supported"
        scored = RunStatus.model_validate(
            await call(client, "analyze_case", case_handle=validation["case_handle"])
        )
        description = {t.name: t.description for t in (await client.list_tools()).tools}[
            "analyze_case"
        ]
    counts = (0, 0, 0)
    assert (evidence.status, evidence.bundle_id) == ("partial", None)
    assert (evidence.candidate_count, evidence.scored_count, evidence.withheld_count) == counts
    assert (scored.status, scored.bundle_id) == ("completed", SYNTHETIC_BUNDLE)
    assert (scored.candidate_count, scored.scored_count, scored.withheld_count) == counts
    for status in (evidence, scored):
        assert any("the result is empty" in w for w in status.warnings)
    assert "candidate_count 0" in flat(description or "")


async def test_regression_blank_optional_arguments_are_treated_as_omitted(
    cyc8_copy: Path,
) -> None:
    """interfaces-6: a host that sends "" for optional strings gets the plain request."""
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        handle = (await call(client, "validate_case", path=str(cyc8_copy), case_choice=""))[
            "case_handle"
        ]
        first = await call(client, "analyze_case", case_handle=handle)
        again = await call(
            client, "analyze_case", case_handle=handle, bundle_id="", request_id="", output_dir=""
        )
    assert first["status"] == again["status"] == "completed"
    assert (again["reused"], again["run_id"]) == (True, first["run_id"])


async def test_regression_wrong_answers_come_back_with_an_error_and_the_question(
    tmp_path: Path,
) -> None:
    """interfaces-6: an answer that cannot be used must be answerable again.

    * one role list only: before, the check ran before the case was read, so the reply had
      no chains and no question while next_step said "see the chains list";
    * a chain in both lists: before, the message was the multi-line text of the validation
      library with a URL.
    """
    case_dir = write_two_chain_case(tmp_path / "two_chain")
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        single = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(case_dir), peptide_chains=["B"])
        )
        overlap = ValidationResult.model_validate(
            await call(
                client,
                "validate_case",
                path=str(case_dir),
                peptide_chains=["A", "B"],
                receptor_chains=["A"],
            )
        )
    for result in (single, overlap):
        assert (result.status, result.case_handle) == ("needs_input", None)
        assert [e.code for e in result.errors] == ["roles_invalid"]
        assert [c.chain_id for c in result.chains] == ["A", "B"]
        assert [q.id for q in result.questions] == ["declare_roles"]
    assert "receptor_chains is missing" in single.errors[0].message
    message = overlap.errors[0].message
    assert message == "chain(s) A given as both peptide and receptor"
    assert "validation error" not in message and "http" not in message


async def test_regression_damaged_run_state_gives_coded_errors_and_a_fresh_run(
    cyc8_copy: Path, state_dir: Path
) -> None:
    """interfaces-7 / predict-9: a damaged record or result never ends in an error without text.

    Before: a run record without ``run_dir`` made get_report answer "Error executing tool
    get_report" (a KeyError inside the SDK), and analyze_case for the same request failed
    with internal_error on every call; a result.json that does not parse did the same to
    analyze_case. Now get_report names the code ``unknown_run`` and the next action, and
    analyze_case computes a new run in both situations.
    """
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        handle = (await call(client, "validate_case", path=str(cyc8_copy)))["case_handle"]
        first = await call(client, "analyze_case", case_handle=handle)

        # --- damaged result
        Path(first["files"]["result.json"]).write_text("{not json", encoding="utf-8")
        broken = await client.call_tool("get_report", {"run_id": first["run_id"]})
        assert broken.is_error
        text = broken.content[0].text
        assert "unknown_run" in text and "cannot be read" in text and "Next step:" in text
        second = await call(client, "analyze_case", case_handle=handle)
        assert (second["status"], second["reused"]) == ("completed", False)
        assert second["run_id"] != first["run_id"]

        # --- damaged run record
        pointer = state_dir / "runs" / f"{second['run_id']}.json"
        pointer.write_text("{}", encoding="utf-8")
        lost = await client.call_tool("get_report", {"run_id": second["run_id"]})
        assert lost.is_error
        text = lost.content[0].text
        assert "unknown_run" in text and "Next step:" in text
        third = await call(client, "analyze_case", case_handle=handle)
        assert (third["status"], third["reused"], third["errors"]) == ("completed", False, [])
        report = await call(client, "get_report", run_id=third["run_id"])
    assert report["header"]["run_id"] == third["run_id"]


async def test_get_report_turns_an_unforeseen_failure_into_a_readable_tool_error(
    cyc8_copy: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last line of defence of get_report: any exception becomes a message with a next step."""
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        handle = (await call(client, "validate_case", path=str(cyc8_copy)))["case_handle"]
        run = await call(client, "analyze_case", case_handle=handle)

        def boom(*args: object, **kwargs: object) -> None:
            raise KeyError("not foreseen")

        monkeypatch.setattr(core, "make_report_summary", boom)
        result = await client.call_tool("get_report", {"run_id": run["run_id"]})
    assert result.is_error
    text = result.content[0].text
    assert "internal_error" in text and "KeyError" in text and "Next step:" in text


def test_server_start_logs_bundle_kinds_refused_files_and_an_empty_allow_list(
    tmp_path: Path,
    state_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """rules-5 / packaging-2 / predict-1: what the server log says before the first call.

    The log must name the kind of every installed bundle (a synthetic example is not a
    fitted model), every bundle file that was refused, and the state in which no folder is
    allowed (then every path will be refused, and the user should not have to find that
    out from the first refusal). ``main`` is run with the transport replaced by a no-op.
    """
    bundles = tmp_path / "bundles"
    bundles.mkdir()
    (bundles / "broken.bundle.json").write_text("{not json", encoding="utf-8")
    empty = Settings(
        allowed_roots=(),
        state_dir=state_dir,
        bundle_dirs=(builtin_bundle_dir(), bundles),
        lang="en",
    )
    monkeypatch.setattr(mcp_server, "configure", lambda **kwargs: empty)
    served: list[bool] = []
    monkeypatch.setattr(mcp_server.mcp, "run", lambda: served.append(True))
    caplog.set_level("INFO", logger="ringpepcert.mcp_server")
    # main() switches the encoding of the standard streams; give it streams of its own so
    # that the capture streams of the test run stay as they are.
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.setattr(sys, "stderr", io.StringIO())

    mcp_server.main([])

    assert served == [True]
    log = "\n".join(record.getMessage() for record in caplog.records)
    assert f"model bundle: {SYNTHETIC_BUNDLE} kind synthetic_fixture" in log
    assert "model bundle file refused" in log and "broken.bundle.json" in log
    assert "No folder is allowed" in log and ENV_ALLOWED_DIRS in log
    assert "allowed folders: (none)" in log
