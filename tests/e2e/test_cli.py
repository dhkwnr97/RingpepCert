"""The command line end to end: validate -> analyze -> report on copies of the examples.

What these tests pin: stdout is exactly one JSON document, notes for a person (bundle
notice, "evidence-only run", errors with hints) are on stderr, and the exit code is
0 for a usable result and 2 for an input problem. No number is asserted that the core
did not write; counts are compared between the JSON document and the files of the run.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from click.testing import Result
from typer.testing import CliRunner

from ringpepcert import cli
from ringpepcert.cli import app
from ringpepcert.contracts import ReportSummary, RunStatus, ValidationResult
from ringpepcert.names import (
    DEFAULT_OUTPUT_DIRNAME,
    ENV_ALLOWED_DIRS,
    ENV_BUNDLE_DIRS,
    ENV_LANG,
    ENV_OUTPUT_DIR,
    ENV_PREFIX,
    ENV_STATE_DIR,
)
from ringpepcert.predict.bundle import list_bundles
from ringpepcert.settings import Settings, builtin_bundle_dir

pytestmark = pytest.mark.e2e

SYNTHETIC_BUNDLE = "synthetic-fixture-v1"
B2_BUNDLE = "b2-dev-protenix-v2-v1"
HOLO = "holo_receptor_template_given"
# ``None`` removes a variable for the call, so the developer's shell cannot steer a test
# (the dev wrapper exports RINGPEPCERT_OUTPUT_DIR).
CLEAN_ENV: dict[str, str | None] = dict.fromkeys(
    (ENV_ALLOWED_DIRS, ENV_BUNDLE_DIRS, ENV_LANG, ENV_OUTPUT_DIR, ENV_STATE_DIR)
)


def run_cli(state_dir: Path, *args: str) -> Result:
    return CliRunner().invoke(app, ["--state-dir", str(state_dir), *args], env=CLEAN_ENV)


def one_json(result: Result) -> Any:
    """Parse stdout as a single JSON document; ``json.loads`` rejects anything before or after it."""
    return json.loads(result.stdout)


def csv_rows(path: str) -> list[dict[str, str]]:
    with Path(path).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_validate_analyze_report_on_cyc8_demo(cyc8_copy: Path, state_dir: Path) -> None:
    # --- validate
    done = run_cli(state_dir, "validate", str(cyc8_copy))
    assert done.exit_code == 0, done.stderr
    validation = ValidationResult.model_validate(one_json(done))
    assert validation.status == "supported"
    assert validation.case_handle is not None
    assert re.fullmatch(r"case_[0-9a-f]{16}", validation.case_handle)
    assert validation.default_bundle == SYNTHETIC_BUNDLE
    notice = next(b.notice for b in validation.bundles if b.bundle_id == SYNTHETIC_BUNDLE)
    assert notice in done.stderr
    assert not (cyc8_copy / DEFAULT_OUTPUT_DIRNAME).exists()  # validate writes nothing there

    # --- analyze by handle
    done = run_cli(state_dir, "analyze", validation.case_handle)
    assert done.exit_code == 0, done.stderr
    status = RunStatus.model_validate(one_json(done))
    assert status.status == "completed"
    assert status.reused is False
    assert status.bundle_id == SYNTHETIC_BUNDLE
    assert status.bundle_kind == "synthetic_fixture"
    assert notice in done.stderr  # the bundle notice goes to the person, not into stdout only
    assert "evidence-only" not in done.stderr
    assert status.candidate_count > 0
    assert status.candidate_count == status.scored_count + status.withheld_count
    assert status.run_dir is not None and status.run_id is not None
    run_dir = Path(status.run_dir)
    assert run_dir.parent == cyc8_copy.resolve() / DEFAULT_OUTPUT_DIRNAME
    for name in (
        "result.json",
        "summary.json",
        "contacts_scored.csv",
        "contacts_withheld.csv",
        "pair_features.csv",
        "report.html",
        "run.json",
    ):
        assert Path(status.files[name]) == run_dir / name
        assert (run_dir / name).is_file()
    assert len(csv_rows(status.files["contacts_scored.csv"])) == status.scored_count
    assert len(csv_rows(status.files["pair_features.csv"])) == status.candidate_count

    # --- report
    done = run_cli(state_dir, "report", status.run_id, "--top-n", "3", "--lang", "en")
    assert done.exit_code == 0, done.stderr
    summary = ReportSummary.model_validate(one_json(done))
    assert summary.header.run_id == status.run_id
    assert summary.header.bundle_notice == notice
    assert notice in done.stderr
    assert len(summary.scored) == 3
    assert summary.scored_truncated is True
    probabilities = [row.p_contact for row in summary.scored]
    assert probabilities == sorted(probabilities, reverse=True)
    assert summary.interpretation
    assert summary.report_path == str(run_dir / "report.html")

    # --- the same request again returns the finished run; a new request id computes again
    again = RunStatus.model_validate(one_json(run_cli(state_dir, "analyze", str(cyc8_copy))))
    assert (again.reused, again.run_id) == (True, status.run_id)
    fresh = RunStatus.model_validate(
        one_json(run_cli(state_dir, "analyze", str(cyc8_copy), "--request-id", "second"))
    )
    assert fresh.reused is False
    assert fresh.run_id != status.run_id
    assert (run_dir / "result.json").is_file()  # the first run folder is left as it was


def test_missing_path_exits_2_with_a_hint(tmp_path: Path, state_dir: Path) -> None:
    missing = tmp_path / "no_such_folder"
    for command in ("validate", "analyze"):
        done = run_cli(state_dir, command, str(missing))
        assert done.exit_code == 2
        # analyze prints the ValidationResult when validation stops it.
        validation = ValidationResult.model_validate(one_json(done))
        assert validation.status == "input_unreadable"
        assert validation.case_handle is None
        assert [e.code for e in validation.errors] == ["path_not_found"]
        assert validation.errors[0].hint
        assert "error [path_not_found]" in done.stderr
        assert validation.errors[0].hint in done.stderr


def test_unknown_run_id_exits_2(state_dir: Path) -> None:
    done = run_cli(state_dir, "report", "run_20260101_000000_abcdef")
    assert done.exit_code == 2
    document = one_json(done)
    assert list(document) == ["errors"]
    assert document["errors"][0]["code"] == "unknown_run"
    assert document["errors"][0]["hint"]
    assert "error [unknown_run]" in done.stderr


def test_unknown_handle_exits_2(state_dir: Path) -> None:
    done = run_cli(state_dir, "analyze", "case_0123456789abcdef")
    assert done.exit_code == 2
    status = RunStatus.model_validate(one_json(done))
    assert status.status == "failed"
    assert [e.code for e in status.errors] == ["unknown_handle"]


def test_bundles_lists_the_synthetic_bundle(state_dir: Path) -> None:
    done = run_cli(state_dir, "bundles")
    assert done.exit_code == 0, done.stderr
    rows = {row["bundle_id"]: row for row in one_json(done)["bundles"]}
    assert SYNTHETIC_BUNDLE in rows
    row = rows[SYNTHETIC_BUNDLE]
    assert row["bundle_kind"] == "synthetic_fixture"
    assert row["notice"]
    assert re.fullmatch(r"[0-9a-f]{64}", row["sha256"])
    assert Path(row["path"]).is_file()
    assert one_json(done)["rejected"] == []


def test_evidence_only_run_on_protenix_layout(protenix_copy: Path, state_dir: Path) -> None:
    """``--condition unknown`` answers the condition question that the built-in B2 bundle raises."""
    done = run_cli(state_dir, "analyze", str(protenix_copy), "--condition", "unknown")
    assert done.exit_code == 0, done.stderr
    status = RunStatus.model_validate(one_json(done))
    assert status.status == "partial"
    assert status.bundle_id is None and status.bundle_kind is None
    assert status.scored_count == 0
    assert status.candidate_count > 0
    assert status.withheld_count == status.candidate_count
    assert "evidence-only run" in done.stderr
    assert "inferred" in done.stderr  # the person is told that the chain roles were inferred

    stored = json.loads(Path(status.files["result.json"]).read_text(encoding="utf-8"))
    assert stored["scored"] == []
    assert len(stored["withheld"]) == status.withheld_count
    for row in stored["withheld"]:
        assert "p_contact" not in row
        assert row["status"] == "unscorable"
        assert row["reason_codes"] == ["no_compatible_bundle"]
        assert row["k_label"] is not None and row["k8"] is not None  # the evidence is kept
    assert stored["header"]["withheld_by_reason"] == {"no_compatible_bundle": status.withheld_count}
    withheld_csv = csv_rows(status.files["contacts_withheld.csv"])
    assert len(withheld_csv) == status.withheld_count
    assert "p_contact" not in withheld_csv[0]
    assert csv_rows(status.files["contacts_scored.csv"]) == []


def test_folder_name_with_space_and_korean_in_a_real_process(
    example_dir: Path, tmp_path: Path, settings: Settings
) -> None:
    """``python -m ringpepcert`` in its own process, started from an unrelated folder."""
    case_dir = tmp_path / "café input demo" / "cyc8 example"
    shutil.copytree(example_dir, case_dir, ignore=shutil.ignore_patterns(DEFAULT_OUTPUT_DIRNAME))
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    dropped = (ENV_PREFIX, "PYTHONUTF8", "PYTHONIOENCODING")  # the tool must set UTF-8 itself
    env = {k: v for k, v in os.environ.items() if not k.startswith(dropped)}
    command = [sys.executable, "-m", "ringpepcert"]
    command += ["--state-dir", str(tmp_path / "café state"), "--lang", "en"]
    command += ["analyze", str(case_dir)]
    done = subprocess.run(command, capture_output=True, cwd=elsewhere, env=env, timeout=300)
    stdout = done.stdout.decode("utf-8")
    stderr = done.stderr.decode("utf-8")
    assert done.returncode == 0, stderr
    status = RunStatus.model_validate(json.loads(stdout))
    assert status.status == "completed"
    # interfaces-8: the document is ASCII-only, so its bytes mean the same under every
    # console code page (Windows PowerShell 5.1 decodes a program's output with code page
    # 949 on a Korean Windows and turned the UTF-8 bytes of the folder name into a path
    # that does not exist). The parsed document still holds the real path.
    assert done.stdout.isascii()
    assert "caf\\u00e9" in stdout  # "café" written as JSON escapes
    assert status.run_dir is not None
    assert "café input demo" in status.run_dir
    assert Path(status.run_dir).parent == case_dir.resolve() / DEFAULT_OUTPUT_DIRNAME
    assert status.run_dir in stderr  # a person reads the path on stderr, as typed
    assert status.report_path is not None and Path(status.report_path).is_file()
    notice = next(b.notice for b, _, _ in list_bundles(settings) if b.bundle_id == SYNTHETIC_BUNDLE)
    assert notice in stderr  # the notice is plain English, so stderr is UTF-8 as well
    assert list(elsewhere.iterdir()) == []  # nothing is written to the working directory


def test_version_is_one_json_document() -> None:
    done = CliRunner().invoke(app, ["--version"], env=CLEAN_ENV)
    assert done.exit_code == 0
    assert set(one_json(done)) == {"tool", "version"}


def test_regression_mcp_command_rejects_other_transports_without_stdout() -> None:
    """A transport this version does not serve must end with exit 2 and an empty stdout."""
    done = CliRunner().invoke(app, ["mcp", "--transport", "sse"], env=CLEAN_ENV)
    assert done.exit_code == 2
    assert done.stdout == ""
    assert "stdio" in done.stderr


# --------------------------------------------------------------------------- review regressions


def make_bundle(folder: Path, bundle_id: str, **changes: Any) -> Path:
    """Write an edited copy of the built-in synthetic bundle; no SHA256SUMS, so it loads unchecked."""
    source = builtin_bundle_dir() / f"{SYNTHETIC_BUNDLE}.bundle.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    data.update(bundle_id=bundle_id, **changes)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{bundle_id}.bundle.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def test_regression_report_with_missing_result_is_an_input_error_not_internal(
    cyc8_copy: Path, state_dir: Path
) -> None:
    """predict-9: a run whose result.json is gone or damaged gives ``unknown_run`` (exit 2).

    Before: exit 1, ``internal_error: FileNotFoundError`` and the hint "Report this error
    together with the command line", although the next action is simply to analyse again.
    The same request then computes a new run instead of failing on the damaged one.
    """
    status = one_json(run_cli(state_dir, "analyze", str(cyc8_copy)))
    result_path = Path(status["files"]["result.json"])
    for damage in ("missing", "not json"):
        if damage == "missing":
            result_path.unlink()
        else:
            result_path.write_text("{not json", encoding="utf-8")
        done = run_cli(state_dir, "report", status["run_id"])
        assert done.exit_code == 2, damage
        document = one_json(done)
        assert [e["code"] for e in document["errors"]] == ["unknown_run"]
        assert "analyze_case" in document["errors"][0]["hint"]
        assert "error [unknown_run]" in done.stderr
    again = run_cli(state_dir, "analyze", str(cyc8_copy))
    assert again.exit_code == 0, again.stderr
    fresh = RunStatus.model_validate(one_json(again))
    assert (fresh.status, fresh.reused) == ("completed", False)
    assert fresh.run_id != status["run_id"]


def test_regression_bundles_lists_refused_files(tmp_path: Path, state_dir: Path) -> None:
    """predict-1: ``ringpepcert bundles`` shows a bundle file that was refused, with the reason.

    The extra folder holds a readable bundle and a file that is not a bundle. Before, the
    command listed the readable ones and said nothing about the other file.
    """
    extra = tmp_path / "bundles"
    make_bundle(extra, "extra-one")
    broken = extra / "broken-two.bundle.json"
    broken.write_text("{not json", encoding="utf-8")
    done = run_cli(state_dir, "--bundle-dir", str(extra), "bundles")
    assert done.exit_code == 0, done.stderr
    document = one_json(done)
    assert {row["bundle_id"] for row in document["bundles"]} == {
        B2_BUNDLE,
        "rp-ring-dev-protenix-v2-s20261205",
        SYNTHETIC_BUNDLE,
        "extra-one",
    }
    assert [row["file"] for row in document["rejected"]] == [str(broken)]
    assert document["rejected"][0]["code"] == "bundle_invalid"
    assert document["rejected"][0]["message"] and document["rejected"][0]["hint"]
    assert "4 model bundle(s) installed" in done.stderr
    assert "1 model bundle file(s) refused" in done.stderr and broken.name in done.stderr


def test_regression_refused_bundle_asked_for_by_id_is_bundle_invalid(
    cyc8_copy: Path, tmp_path: Path, state_dir: Path
) -> None:
    """predict-1: ``--bundle <id>`` of a refused file says that the file is damaged, not "not installed"."""
    extra = tmp_path / "bundles"
    extra.mkdir()
    (extra / "broken-two.bundle.json").write_text("{not json", encoding="utf-8")
    base = ("--bundle-dir", str(extra), "analyze", str(cyc8_copy), "--bundle")
    done = run_cli(state_dir, *base, "broken-two")
    assert done.exit_code == 2
    status = RunStatus.model_validate(one_json(done))
    assert [e.code for e in status.errors] == ["bundle_invalid"]
    assert "broken-two.bundle.json" in status.errors[0].message
    absent = RunStatus.model_validate(one_json(run_cli(state_dir, *base, "never-there")))
    assert [e.code for e in absent.errors] == ["bundle_missing"]
    assert "broken-two.bundle.json" in (absent.errors[0].hint or "")  # refused files are named


def test_condition_question_and_answer_on_the_command_line(
    protenix_copy: Path, state_dir: Path
) -> None:
    """``--condition`` is the command-line form of the ``condition`` argument.

    With the built-in bundles only, ``analyze`` on the Protenix layout folder stops with the
    ``declare_condition`` question (exit 2, no run folder), because the B2 baseline bundle
    covers protenix-v2 under one condition and the files do not record the condition. The
    question says what the option means and how to answer. ``--condition <option>`` gives a
    run scored by the B2 bundle, whose notice reaches the person; ``--condition unknown``
    gives the evidence-only run.
    """
    base = ("analyze", str(protenix_copy))

    asked = run_cli(state_dir, *base)
    assert asked.exit_code == 2
    validation = ValidationResult.model_validate(one_json(asked))
    assert (validation.status, validation.case_handle) == ("needs_input", None)
    assert [q.id for q in validation.questions] == ["declare_condition"]
    assert validation.questions[0].options == [HOLO, "unknown"]
    assert "question [declare_condition]" in asked.stderr
    assert "--condition" in asked.stderr and HOLO in asked.stderr
    assert "as a template" in asked.stderr  # the option is explained in plain words
    assert not list(protenix_copy.rglob(DEFAULT_OUTPUT_DIRNAME))

    scored = run_cli(state_dir, *base, "--condition", HOLO, "--bundle", B2_BUNDLE)
    assert scored.exit_code == 0, scored.stderr
    status = RunStatus.model_validate(one_json(scored))
    assert (status.status, status.bundle_id) == ("completed", B2_BUNDLE)
    assert (status.bundle_kind, status.label_basis) == ("baseline_b2_dev", "provisional")
    assert "declared by the caller" in scored.stderr
    assert f"model bundle: {B2_BUNDLE} (kind baseline_b2_dev, label basis provisional)" in (
        scored.stderr
    )
    assert "NOT evaluated on TEST" in scored.stderr  # the bundle notice, among the notes

    evidence = run_cli(state_dir, *base, "--condition", "unknown")
    assert evidence.exit_code == 0, evidence.stderr
    status = RunStatus.model_validate(one_json(evidence))
    assert (status.status, status.bundle_id) == ("partial", None)
    assert "evidence-only run" in evidence.stderr


def test_regression_relative_paths_work_with_allow_dir(
    cyc8_copy: Path, tmp_path: Path, state_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """interfaces-1 (command-line side): with ``--allow-dir`` a relative path is the shell's path.

    The core refuses a relative path when paths are restricted, because the MCP server
    does not run in the user's folder. The command line does: the path is taken against
    the working directory and then checked against the allowed folder like any other.
    """
    monkeypatch.chdir(tmp_path)
    allow = ("--allow-dir", str(tmp_path))
    done = run_cli(state_dir, *allow, "analyze", cyc8_copy.name, "--out", "relative out")
    assert done.exit_code == 0, done.stderr
    status = RunStatus.model_validate(one_json(done))
    assert status.status == "completed"
    assert Path(status.run_dir or "").parent == (tmp_path / "relative out").resolve()

    # The allowed folder still bounds it: a relative path that leaves it is refused.
    outside = run_cli(state_dir, *allow, "validate", os.path.join("..", "elsewhere"))
    assert outside.exit_code == 2
    assert [e["code"] for e in one_json(outside)["errors"]] == ["path_not_allowed"]


def test_help_states_what_the_built_in_bundles_give(settings: Settings, repo_root: Path) -> None:
    """rules-4: the help text read before any run says what this version can give.

    Tied to the built-in bundles (the ``settings`` fixture has only those): the sentence
    names the synthetic example and the B2 baseline with its scope and status, and has to
    change when the built-in bundle kinds change.
    """
    kinds = {bundle.bundle_kind for bundle, _digest, _path in list_bundles(settings)}
    assert kinds == {
        "synthetic_fixture",
        "baseline_b2_dev",
        "provisional_dev",
    }  # the state the sentence describes
    done = CliRunner().invoke(app, ["--help"], env=CLEAN_ENV)
    assert done.exit_code == 0
    text = " ".join(done.stdout.split())
    note = cli.BUILT_IN_BUNDLES_NOTE
    assert note in text
    for phrase in ("synthetic example", "B2 baseline", "Protenix-v2", "template", "DEV"):
        assert phrase in note, phrase
    assert "not evaluated on TEST" in note and "provisional" in note
    assert "synthetic example bundle only" not in text  # the 0.1.0 sentence is gone
    # One sentence in three places: the help, the server instructions, the package description.
    with (repo_root / "pyproject.toml").open("rb") as fh:
        description = tomllib.load(fh)["project"]["description"]
    assert note in description
    condition_help = " ".join(CliRunner().invoke(app, ["validate", "--help"]).stdout.split())
    assert "--condition" in condition_help and HOLO in condition_help
