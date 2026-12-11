"""``core.analyze_case`` and ``core.get_report``: reuse of finished runs, the run folder, the run record.

The tests call the core directly on private copies of the synthetic examples. Extra model
bundles are edited copies of the built-in synthetic bundle in a temporary folder, so the
probabilities seen here are that bundle's hand-written values (or values derived from them
in the test) and say nothing about a real complex.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path
from typing import Any

import pytest

from ringpepcert import __version__, core
from ringpepcert.errors import RingpepCertError
from ringpepcert.names import DEFAULT_OUTPUT_DIRNAME, TOOL_NAME
from ringpepcert.settings import Settings, builtin_bundle_dir, load_settings
from ringpepcert.types import ResidueKey

SYNTHETIC_BUNDLE = "synthetic-fixture-v1"


def make_bundle(folder: Path, bundle_id: str, **changes: Any) -> Path:
    """Write an edited copy of the built-in synthetic bundle; no SHA256SUMS, so it loads unchecked."""
    source = builtin_bundle_dir() / f"{SYNTHETIC_BUNDLE}.bundle.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    data.update(bundle_id=bundle_id, **changes)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{bundle_id}.bundle.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def file_digest(path: Path) -> str:
    """SHA-256 of a bundle file as ``load_bundle`` computes it (line endings normalised to LF)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def stored_header(run: Any) -> dict[str, Any]:
    return json.loads(Path(run.files["result.json"]).read_text(encoding="utf-8"))["header"]


def tree(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))


# --------------------------------------------------------------------------- reuse


def test_regression_reuse_stops_when_the_bundle_content_changes(
    cyc8_copy: Path, tmp_path: Path
) -> None:
    """predict-2 / interfaces-2: a run is reused only while the bundle file is the same.

    Bundle ``scratch-v1`` (kind provisional_dev, so it is chosen before the built-in
    synthetic bundle) is a copy of the built-in bundle. Its calibrator maps the raw score
    k_label/5 = 1.0 to y[-1]. The example has pairs with k_label = 5, so the highest
    p_contact of a run is exactly y[-1]: 0.8 with the original values.

    The file is then rewritten under the same id with every y halved (y[-1] = 0.4).
    Before the fix the second analyze_case returned the first run: reused, p = 0.8, old
    digest in the header, no sign that the bundle had changed. Now the stored digest is
    compared with the present one: a new run is computed, its highest p is 0.4 and its
    header carries the new digest. A third call with nothing changed reuses the new run.
    """
    bundles = tmp_path / "bundles"
    path = make_bundle(bundles, "scratch-v1", bundle_kind="provisional_dev")
    settings = Settings(
        allowed_roots=None,
        state_dir=tmp_path / "state",
        bundle_dirs=(builtin_bundle_dir(), bundles),
        lang="en",
    )
    handle = core.validate_case(str(cyc8_copy), settings=settings).case_handle or ""
    first = core.analyze_case(handle, settings=settings)
    assert (first.status, first.bundle_id, first.reused) == ("completed", "scratch-v1", False)
    old_digest = file_digest(path)
    assert stored_header(first)["bundle_sha256"] == old_digest
    assert core.get_report(first.run_id or "", settings=settings).scored[0].p_contact == 0.8

    same = core.analyze_case(handle, settings=settings)
    assert (same.reused, same.run_id) == (True, first.run_id)  # unchanged bundle: still reused

    data = json.loads(path.read_text(encoding="utf-8"))
    calibrator = data["members"][0]["calibrator"]
    calibrator["y"] = [value / 2 for value in calibrator["y"]]
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    new_digest = file_digest(path)
    assert new_digest != old_digest

    second = core.analyze_case(handle, settings=settings)
    assert (second.status, second.reused) == ("completed", False)
    assert second.run_id != first.run_id
    assert stored_header(second)["bundle_sha256"] == new_digest
    assert core.get_report(second.run_id or "", settings=settings).scored[0].p_contact == 0.4
    # The first run folder is left as it was; the request now points at the new run.
    assert stored_header(first)["bundle_sha256"] == old_digest
    third = core.analyze_case(handle, settings=settings)
    assert (third.reused, third.run_id) == (True, second.run_id)


def test_regression_reuse_stops_when_the_tool_version_changes(
    cyc8_copy: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """interfaces-2: the state folder outlives an upgrade; a result of another version is not returned."""
    handle = core.validate_case(str(cyc8_copy), settings=settings).case_handle or ""
    first = core.analyze_case(handle, settings=settings)
    assert stored_header(first)["tool_version"] == __version__
    monkeypatch.setattr(core, "__version__", "9.9.9")
    second = core.analyze_case(handle, settings=settings)
    assert (second.reused, second.run_id != first.run_id) == (False, True)
    assert stored_header(second)["tool_version"] == "9.9.9"
    assert core.analyze_case(handle, settings=settings).run_id == second.run_id


def test_regression_output_dir_is_honoured_or_refused_when_a_run_exists(
    cyc8_copy: Path, tmp_path: Path, restricted_settings: Settings
) -> None:
    """predict-2 / predict-12: ``output_dir`` is checked first and a run stored elsewhere is not returned.

    Before: after one finished run, analyze_case with any ``output_dir`` returned that run
    (reused, old folder); the named folder was never created, and a folder outside the
    allowed folders was answered with success. Now:

    * a folder inside the allowed folders gets a new run folder directly in it, and the
      same call again reuses that run;
    * a folder outside is refused with ``path_not_allowed`` although a run exists, and the
      hint is about choosing an output folder, not about moving the input;
    * without ``output_dir`` the latest run of the request is reused wherever it lies.
    """
    handle = core.validate_case(str(cyc8_copy), settings=restricted_settings).case_handle or ""
    first = core.analyze_case(handle, settings=restricted_settings)
    assert Path(first.run_dir or "").parent == cyc8_copy.resolve() / DEFAULT_OUTPUT_DIRNAME

    other = tmp_path / "other out"
    moved = core.analyze_case(handle, settings=restricted_settings, output_dir=str(other))
    assert (moved.status, moved.reused) == ("completed", False)
    assert Path(moved.run_dir or "").parent == other.resolve()
    again = core.analyze_case(handle, settings=restricted_settings, output_dir=str(other))
    assert (again.reused, again.run_id) == (True, moved.run_id)
    # A request points at its latest run only: naming the first folder again writes a new
    # run there (the run of this request that lies in it is no longer the registered one).
    default = str(cyc8_copy / DEFAULT_OUTPUT_DIRNAME)
    back = core.analyze_case(handle, settings=restricted_settings, output_dir=default)
    assert back.reused is False and Path(back.run_dir or "").parent == Path(default).resolve()

    outside = tmp_path.parent / f"{tmp_path.name}_outside"
    refused = core.analyze_case(handle, settings=restricted_settings, output_dir=str(outside))
    assert refused.status == "failed"
    assert [e.code for e in refused.errors] == ["path_not_allowed"]
    assert "may write to" in refused.errors[0].message
    hint = refused.errors[0].hint or ""
    assert "output" in hint and "Move the input" not in hint
    assert not outside.exists()

    latest = core.analyze_case(handle, settings=restricted_settings)
    assert (latest.reused, latest.run_id) == (True, back.run_id)


def test_regression_reused_run_says_when_its_report_is_in_another_language(
    cyc8_copy: Path, state_dir: Path
) -> None:
    """predict-2: stored files are never rewritten, so the language of a reused report is stated."""
    english = load_settings(restrict_paths=False, state_dir=str(state_dir), lang="en", env={})
    korean = load_settings(restrict_paths=False, state_dir=str(state_dir), lang="ko", env={})
    handle = core.validate_case(str(cyc8_copy), settings=english).case_handle or ""
    first = core.analyze_case(handle, settings=english)
    report = Path(first.report_path or "")
    before = report.read_bytes()
    assert json.loads(Path(first.files["run.json"]).read_text("utf-8"))["report_lang"] == "en"

    same_language = core.analyze_case(handle, settings=english)
    assert same_language.reused and same_language.warnings == first.warnings

    reused = core.analyze_case(handle, settings=korean)
    assert (reused.reused, reused.run_id) == (True, first.run_id)
    note = next(w for w in reused.warnings if "report.html" in w)
    assert "'en'" in note and "'ko'" in note and "request_id" in note
    assert report.read_bytes() == before


@pytest.mark.parametrize("damage", ["not_json", "other_schema", "missing"])
def test_regression_damaged_stored_result_is_recomputed_and_reported(
    damage: str, cyc8_copy: Path, settings: Settings
) -> None:
    """predict-9 / interfaces-7: a stored result that cannot be read is not an answer.

    Before: ``find_run`` only looks for the file, so analyze_case parsed the damaged
    result inside its general handler and returned ``internal_error`` on every call of the
    same request, and get_report raised a bare JSONDecodeError / FileNotFoundError.
    ``other_schema`` is what a result written by a version with another result schema
    looks like (one unknown header field; the models forbid unknown fields).

    Now get_report answers with the coded error ``unknown_run`` and analyze_case computes
    a new run for the same request.
    """
    handle = core.validate_case(str(cyc8_copy), settings=settings).case_handle or ""
    first = core.analyze_case(handle, settings=settings)
    result_path = Path(first.files["result.json"])
    if damage == "not_json":
        result_path.write_text("{not json", encoding="utf-8")
    elif damage == "other_schema":
        stored = json.loads(result_path.read_text(encoding="utf-8"))
        stored["header"]["field_of_another_version"] = 1
        result_path.write_text(json.dumps(stored), encoding="utf-8")
    else:
        result_path.unlink()

    with pytest.raises(RingpepCertError) as caught:
        core.get_report(first.run_id or "", settings=settings)
    assert caught.value.item.code == "unknown_run"
    assert caught.value.item.hint and "analyze_case" in caught.value.item.hint
    assert caught.value.item.path == str(result_path)

    second = core.analyze_case(handle, settings=settings)
    assert (second.status, second.reused, second.errors) == ("completed", False, [])
    assert second.run_id != first.run_id
    assert core.get_report(second.run_id or "", settings=settings).header.run_id == second.run_id


def test_regression_blank_optional_arguments_are_the_same_as_omitted(
    cyc8_copy: Path, settings: Settings
) -> None:
    """predict-12 / interfaces-6: ``""`` for an optional argument means "not given".

    Before: ``bundle_id=""`` failed with bundle_missing ("model bundle '' is not
    installed"), ``request_id=""`` was a request of its own (a second run folder), and
    only ``output_dir=""`` was ignored. Now all three behave as omitted: the finished run
    of the plain request is returned.
    """
    handle = core.validate_case(str(cyc8_copy), settings=settings).case_handle or ""
    first = core.analyze_case(handle, settings=settings)
    for blanks in (
        {"bundle_id": ""},
        {"request_id": ""},
        {"request_id": "   "},
        {"output_dir": " "},
        {"bundle_id": " ", "request_id": "", "output_dir": ""},
    ):
        again = core.analyze_case(handle, settings=settings, **blanks)
        assert (again.status, again.reused, again.run_id) == ("completed", True, first.run_id), (
            blanks
        )
    assert len(list((cyc8_copy / DEFAULT_OUTPUT_DIRNAME).iterdir())) == 1


# --------------------------------------------------------------------------- run folder


def test_regression_default_run_dir_is_not_created_under_checkout_data_raw(
    example_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rules-1: in a source checkout, an input under ``data/raw`` is never written next to.

    ``data/raw`` of the repository is read-only by project rule, and the default run
    folder is ``<input>/ringpepcert_out``. The guard applies to that default branch only:
    the checkout root is found by ``core._checkout_root`` (replaced here by a temporary
    tree; the real ``data/raw`` is not touched), and an input below ``<checkout>/data/raw``
    gets its run folder under ``<checkout>/results/runs`` with a warning. An input
    elsewhere in the same checkout keeps the product default.
    """
    checkout = tmp_path / "checkout"
    protected = checkout / "data" / "raw" / "SET" / "cyc8_demo"
    elsewhere = checkout / "examples" / "cyc8_demo"
    for target in (protected, elsewhere):
        shutil.copytree(example_dir, target, ignore=shutil.ignore_patterns(DEFAULT_OUTPUT_DIRNAME))
    monkeypatch.setattr(core, "_checkout_root", lambda: checkout)
    settings = load_settings(restrict_paths=False, state_dir=str(tmp_path / "state"), env={})
    assert settings.output_root is None  # no RINGPEPCERT_OUTPUT_DIR: the default branch

    before = tree(checkout / "data")
    handle = core.validate_case(str(protected), settings=settings).case_handle or ""
    run = core.analyze_case(handle, settings=settings)
    assert run.status == "completed"
    assert Path(run.run_dir or "").parent == checkout / "results" / "runs"
    assert tree(checkout / "data") == before  # nothing was created under data/raw
    note = next(w for w in run.warnings if "read-only" in w)
    assert str((checkout / "data" / "raw").resolve()) in note and (run.run_dir or "?") in note

    handle = core.validate_case(str(elsewhere), settings=settings).case_handle or ""
    plain = core.analyze_case(handle, settings=settings)
    assert Path(plain.run_dir or "").parent == elsewhere.resolve() / DEFAULT_OUTPUT_DIRNAME
    assert not any("read-only" in w for w in plain.warnings)

    # An explicit output folder is the caller's decision and is not redirected.
    explicit = core.analyze_case(
        core.validate_case(str(protected), settings=settings).case_handle or "",
        settings=settings,
        output_dir=str(tmp_path / "chosen"),
    )
    assert Path(explicit.run_dir or "").parent == (tmp_path / "chosen").resolve()


def test_checkout_root_needs_a_pyproject_that_names_this_package(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checkout is the folder above the package whose pyproject.toml names ``ringpepcert``.

    An installed package has no such file above it, and a pyproject.toml of another
    project (or one that is not TOML) does not count, so the guard above cannot redirect
    the output of a user's installation.
    """
    package_file = tmp_path / "root" / "src" / "ringpepcert" / "core.py"
    package_file.parent.mkdir(parents=True)
    package_file.write_text("", encoding="utf-8")
    monkeypatch.setattr(core, "__file__", str(package_file))
    pyproject = tmp_path / "root" / "pyproject.toml"

    assert core._checkout_root() is None  # no pyproject.toml at all
    pyproject.write_text('[project]\nname = "something-else"\n', encoding="utf-8")
    assert core._checkout_root() is None
    pyproject.write_text("this is = = not toml\n", encoding="utf-8")
    assert core._checkout_root() is None
    pyproject.write_text('[project]\nname = "ringpepcert"\n', encoding="utf-8")
    assert core._checkout_root() == (tmp_path / "root").resolve()

    monkeypatch.undo()
    real = core._checkout_root()
    if Path(core.__file__).resolve().is_relative_to(repo_root):
        assert real == repo_root  # the tests run from the source tree
    else:
        assert real is None  # the tests run against an installed package


def test_regression_run_dir_falls_back_to_home_with_warning(
    cyc8_copy: Path, tmp_path: Path, restricted_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """io-3: when the input folder cannot take the run folder, the run goes to the home folder.

    ``<input>/ringpepcert_out`` is blocked by a plain file of that name (creating the
    folder fails, as it does on a read-only input folder). The run must still succeed:
    the result is written to ``<home>/RingpepCert/runs/<run_id>``, the warning says so and
    names the place, and ``run_dir`` is that place. The fallback is chosen by the tool and
    may lie outside the allowed folders, which bound the paths a caller passes.
    """
    home = tmp_path.parent / f"{tmp_path.name}_home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(core, "_checkout_root", lambda: None)
    (cyc8_copy / DEFAULT_OUTPUT_DIRNAME).write_text("not a folder", encoding="utf-8")

    handle = core.validate_case(str(cyc8_copy), settings=restricted_settings).case_handle or ""
    run = core.analyze_case(handle, settings=restricted_settings)
    assert (run.status, run.errors) == ("completed", [])
    run_dir = Path(run.run_dir or "")
    assert run_dir.parent == home / TOOL_NAME / "runs"
    assert (run_dir / "report.html").is_file()
    assert (
        f"The input folder is not writable; results were written to {run_dir} instead."
        in run.warnings
    )
    assert core.get_report(run.run_id or "", settings=restricted_settings).report_path == str(
        run_dir / "report.html"
    )


# --------------------------------------------------------------------------- run record, log, notes


def test_regression_run_log_and_run_json_record_the_bundle_kind(
    cyc8_copy: Path, protenix_copy: Path, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    """rules-5: the log line of a run and run.json name the kind of bundle behind the numbers."""
    caplog.set_level(logging.INFO, logger="ringpepcert.core")
    handle = core.validate_case(str(cyc8_copy), settings=settings).case_handle or ""
    run = core.analyze_case(handle, settings=settings)
    line = next(r.getMessage() for r in caplog.records if (run.run_id or "?") in r.getMessage())
    assert f"bundle {SYNTHETIC_BUNDLE} kind synthetic_fixture label_basis not_applicable" in line
    record = json.loads(Path(run.files["run.json"]).read_text(encoding="utf-8"))
    assert (record["bundle_kind"], record["label_basis"]) == ("synthetic_fixture", "not_applicable")
    assert (
        record["started"] <= record["finished"]
    )  # ISO-8601 UTC, same format: text order = time order
    assert record["report_lang"] == settings.lang

    # The Protenix layout folder records no condition; "unknown" is the user's answer to the
    # declare_condition question that the built-in B2 bundle raises, and it leads to the
    # evidence-only run.
    caplog.clear()
    validation = core.validate_case(str(protenix_copy), settings=settings, condition="unknown")
    evidence = core.analyze_case(validation.case_handle or "", settings=settings)
    line = next(
        r.getMessage() for r in caplog.records if (evidence.run_id or "?") in r.getMessage()
    )
    assert "evidence-only, no bundle" in line
    record = json.loads(Path(evidence.files["run.json"]).read_text(encoding="utf-8"))
    assert (record["bundle_id"], record["bundle_kind"], record["label_basis"]) == (None, None, None)

    # The answer holo_receptor_template_given selects the built-in B2 baseline bundle.
    caplog.clear()
    validation = core.validate_case(
        str(protenix_copy), settings=settings, condition="holo_receptor_template_given"
    )
    b2 = core.analyze_case(validation.case_handle or "", settings=settings)
    line = next(r.getMessage() for r in caplog.records if (b2.run_id or "?") in r.getMessage())
    assert "bundle b2-dev-protenix-v2-v1 kind baseline_b2_dev label_basis provisional" in line
    record = json.loads(Path(b2.files["run.json"]).read_text(encoding="utf-8"))
    assert (record["bundle_id"], record["bundle_kind"], record["label_basis"]) == (
        "b2-dev-protenix-v2-v1",
        "baseline_b2_dev",
        "provisional",
    )


def test_regression_linker_that_differs_between_poses_is_named_in_the_run(
    cyc8_copy: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """geometry-4 (core part): the dropped linker residue is surfaced, not only left out.

    ``geometry.mapping.unmapped_components`` gives the linker residues that are not
    identical in every pose (its own tests build such poses); here it is replaced by a
    fixed answer to check that the core passes the list on as a warning with the ids.
    """
    handle = core.validate_case(str(cyc8_copy), settings=settings).case_handle or ""
    plain = core.analyze_case(handle, settings=settings)
    assert not any("Linker residue" in w for w in plain.warnings)

    linker = ResidueKey(chain="L", seq=1, ins="", comp="XYZ")
    monkeypatch.setattr(core, "unmapped_components", lambda mapped: [linker])
    run = core.analyze_case(handle, settings=settings, request_id="with-linker")
    warning = next(w for w in run.warnings if "Linker residue" in w)
    assert "L:1:XYZ" in warning and "closure_len" in warning
