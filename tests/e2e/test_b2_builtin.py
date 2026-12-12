"""The built-in B2 baseline bundle end to end, on the synthetic Protenix-layout folder.

The folder ``examples/synthetic/protenix_layout_demo`` follows the Protenix file naming, so
the tool reads its engine as ``protenix-v2`` and finds no condition in the files. With the
built-in bundles only, the path through the MCP server is: ``validate_case`` returns the
``declare_condition`` question; the answer ``holo_receptor_template_given`` (given by the
test in place of a user) allows explicit selection of B2; ``analyze_case`` scores every candidate
pair; ``get_report`` carries the bundle kind, the label basis and the notice.

Expected values, derived by hand. The B2 bundle has one member: raw score
``k_label_frac = k_label / 5`` and an isotonic calibrator with knots ``x = 0, 0.2, ..., 1``.
``k / 5`` is computed by IEEE division, which rounds correctly, so it is the same double as
the knot ``x`` written in the JSON (``3 / 5 == 0.6``). At a knot ``np.interp`` returns the
knot's ``y`` exactly, the mean over one member is that value, and the tool stores
``round(p, 6)``. So ``p_contact = round(y_k, 6)`` for a pair with ``k_label = k``. The knot
``y_k`` is the share of contacts among the DEV pairs with ``k_label = k`` (the per-level
rates increase strictly, so isotonic regression pools no levels); the counts below are those
of the model card (docs/model-cards/b2-dev-protenix-v2-v1.md). The coordinates of the folder
are made up, so these probabilities say nothing about a real complex; the test checks the
arithmetic and the texts, not the science.
"""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from ringpepcert import mcp_server
from ringpepcert.contracts import ReportSummary, RunStatus, ValidationResult
from ringpepcert.predict.bundle import load_bundle
from ringpepcert.settings import Settings, builtin_bundle_dir

pytestmark = [pytest.mark.e2e, pytest.mark.anyio]

B2_BUNDLE = "b2-dev-protenix-v2-v1"
HOLO = "holo_receptor_template_given"
# round(positives / pairs, 6) for the DEV counts of the model card, worked out by long
# division (873/30952, 321/4261, 152/1420, 171/748, 210/662, 2821/3732) and written out so
# that a change of the knots or of the rounding shows up. tests/unit/test_builtin_bundles.py
# ties the counts to the knots.
EXPECTED_P = {0: 0.028205, 1: 0.075334, 2: 0.107042, 3: 0.22861, 4: 0.317221, 5: 0.755895}


@pytest.fixture(autouse=True)
def server_settings(tmp_path: Path, state_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Server settings for one test: only ``tmp_path`` is allowed, built-in bundles only."""
    monkeypatch.setattr(mcp_server, "_configured", {})
    return mcp_server.configure(allow_dirs=[str(tmp_path)], state_dir=str(state_dir), env={})


async def call(client: Client, name: str, **arguments: Any) -> dict[str, Any]:
    result = await client.call_tool(name, arguments)
    assert not result.is_error, result.content
    assert isinstance(result.structured_content, dict)
    return result.structured_content


async def test_protenix_folder_condition_question_then_b2_scores(protenix_copy: Path) -> None:
    bundle, digest = load_bundle(builtin_bundle_dir() / f"{B2_BUNDLE}.bundle.json")
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        asked = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy))
        )
        declared = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy), condition=HOLO)
        )
        run = RunStatus.model_validate(
            await call(
                client, "analyze_case", case_handle=declared.case_handle, bundle_id=B2_BUNDLE
            )
        )
        report = ReportSummary.model_validate(
            await call(client, "get_report", run_id=run.run_id, top_n=25)
        )

    # 1. The question, and no handle before it is answered.
    assert (asked.status, asked.case_handle, asked.engine) == ("needs_input", None, "protenix-v2")
    (question,) = asked.questions
    assert (question.id, question.options) == ("declare_condition", [HOLO, "unknown"])
    assert "as a template" in question.text and "condition" in question.how_to_answer

    # RING is the default. The explicit selection above tests the legacy B2 bundle.
    assert (declared.status, declared.default_bundle, declared.condition) == (
        "supported",
        "rp-ring-dev-protenix-v2-s20261205",
        HOLO,
    )
    assert any("declared by the caller" in w for w in declared.warnings)

    # 3. Every candidate pair is scored (all residues map in all five poses).
    assert (run.status, run.bundle_id, run.bundle_kind, run.label_basis) == (
        "completed",
        B2_BUNDLE,
        "baseline_b2_dev",
        "provisional",
    )
    assert run.candidate_count == run.scored_count > 0 and run.withheld_count == 0
    assert bundle.notice in run.warnings

    # 4. The header says what the numbers are.
    header = report.header
    assert (header.bundle_id, header.bundle_kind, header.label_basis) == (
        B2_BUNDLE,
        "baseline_b2_dev",
        "provisional",
    )
    assert header.bundle_sha256 == digest
    assert header.bundle_notice == bundle.notice
    assert header.schema_version == "ringpepcert.result.v2"
    assert header.bundle_engines == bundle.engines
    assert header.bundle_conditions == bundle.conditions
    assert header.bundle_training == bundle.training
    old = header.model_dump(exclude={"bundle_engines", "bundle_conditions", "bundle_training"})
    old["schema_version"] = "ringpepcert.result.v1"
    assert type(header).model_validate(old).bundle_training == {}
    assert header.condition == HOLO and header.c_star_A == 4.5
    for phrase in ("NOT evaluated on TEST", "PROVISIONAL", "DEV", "0.7048", "0.7605"):
        assert phrase in header.bundle_notice, phrase
    assert header.label_basis_detail["strict_a2_eval_pdbs"] == "18"
    assert header.label_basis_detail["provisional_pool_eval_pdbs"] == "27"
    assert any(bundle.notice in line for line in report.interpretation)

    # 5. p_contact is the isotonic map of k_label / 5, row by row, in every output.
    stored = json.loads(Path(run.files["result.json"]).read_text(encoding="utf-8"))
    assert len(stored["scored"]) == run.scored_count
    seen = set()
    for row in [*stored["scored"], *(r.model_dump() for r in report.scored)]:
        assert row["p_contact"] == EXPECTED_P[row["k_label"]], row
        seen.add(row["k_label"])
    assert seen == set(range(6))  # the example has pairs at every support level
    with Path(run.files["contacts_scored.csv"]).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == run.scored_count
    for row in rows:
        assert row["p_contact"] == f"{EXPECTED_P[int(row['k_label'])]:.6f}", row

    # 6. The banner at the top of the HTML report carries the id, the kind, the label basis
    # and the notice.
    page = Path(run.files["report.html"]).read_text(encoding="utf-8")
    start = page.index('<section class="banner')
    banner = page[start : page.index("</section>", start)]
    for text in (B2_BUNDLE, "baseline_b2_dev", "provisional", html.escape(bundle.notice)):
        assert text in banner, text


async def test_answer_unknown_gives_the_evidence_only_run(protenix_copy: Path) -> None:
    """``unknown`` is an answer too: no probabilities, and the reason names the B2 bundle."""
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        unknown = ValidationResult.model_validate(
            await call(client, "validate_case", path=str(protenix_copy), condition="unknown")
        )
        run = RunStatus.model_validate(
            await call(client, "analyze_case", case_handle=unknown.case_handle)
        )
    assert (unknown.status, unknown.default_bundle, unknown.questions) == ("unsupported", None, [])
    assert any(B2_BUNDLE in w and HOLO in w for w in unknown.warnings)
    assert (run.status, run.bundle_id, run.scored_count) == ("partial", None, 0)
    assert run.withheld_count == run.candidate_count > 0
