"""``core.validate_case``: the texts it returns, the condition question and the bundle reasons.

The tests call the core directly (no CLI, no MCP) on private copies of the two synthetic
examples. Model bundles other than the built-in one are written into a temporary folder
as edited copies of the built-in synthetic bundle, so every probability in these tests is
still one of that bundle's hand-written values and says nothing about a real complex.
"""

from __future__ import annotations

import builtins
import io
import json
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from ringpepcert import core
from ringpepcert.names import DEFAULT_OUTPUT_DIRNAME
from ringpepcert.settings import Settings, builtin_bundle_dir, load_settings

SYNTHETIC_BUNDLE = "synthetic-fixture-v1"
PROTENIX = "protenix-v2"
HOLO = "holo_receptor_template_given"
B2_BUNDLE = "b2-dev-protenix-v2-v1"
# Sentences the tool's own texts never say: whether a probability is calibrated is the
# statement of a bundle (its notice), not of the tool.
FORBIDDEN = ("was established", "Calibration was", "calibrated")


def make_bundle(folder: Path, bundle_id: str, **changes: Any) -> Path:
    """Write an edited copy of the built-in synthetic bundle; no SHA256SUMS, so it loads unchecked."""
    source = builtin_bundle_dir() / f"{SYNTHETIC_BUNDLE}.bundle.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    data.update(bundle_id=bundle_id, **changes)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{bundle_id}.bundle.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def synthetic_only(folder: Path) -> Path:
    """A bundle folder that holds the synthetic bundle alone: the bundle set of version 0.1.0.

    Tests of the condition mechanism use it instead of the built-in folder, so that the
    built-in B2 bundle (engine protenix-v2) does not take part in them.
    """
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{SYNTHETIC_BUNDLE}.bundle.json"
    shutil.copyfile(builtin_bundle_dir() / name, folder / name)
    return folder


def settings_with(state_dir: Path, *bundle_dirs: Path, builtin: bool = True) -> Settings:
    """Unrestricted settings with the given bundle folders (built-in folder first unless told not to)."""
    dirs = ((builtin_bundle_dir(),) if builtin else ()) + tuple(bundle_dirs)
    return Settings(allowed_roots=None, state_dir=state_dir, bundle_dirs=dirs, lang="en")


def joined(texts: list[str]) -> str:
    return "\n".join(texts)


# --------------------------------------------------------------------------- shipped state


def test_regression_unknown_condition_texts_claim_no_calibration(
    protenix_copy: Path, tmp_path: Path
) -> None:
    """rules-3 / interfaces-3: a Protenix folder when no installed bundle lists protenix-v2.

    The bundle set of version 0.1.0 (the synthetic bundle alone). Before, every folder
    without a declared condition got "Calibration was established only for
    holo_receptor_template_given", although no bundle was fitted to anything. What is true
    and is said now: the condition is not declared, and no installed bundle covers the
    engine. The condition question is not asked, because no installed bundle lists engine
    protenix-v2, so no answer could give a probability.
    """
    settings = settings_with(
        tmp_path / "state", synthetic_only(tmp_path / "bundles"), builtin=False
    )
    result = core.validate_case(str(protenix_copy), settings=settings)
    assert result.status == "unsupported"
    assert result.case_handle is not None
    assert (result.engine, result.condition) == (PROTENIX, "unknown")
    assert result.questions == []
    text = joined(result.warnings) + result.next_step
    for phrase in FORBIDDEN:
        assert phrase not in text
    assert any("recorded as unknown" in w for w in result.warnings)
    assert any(
        f"No installed model bundle covers engine '{PROTENIX}'" in w for w in result.warnings
    )
    # One rule for "unsupported with a handle": say it, go on, present as evidence-only.
    assert result.next_step == core.UNSUPPORTED_NEXT_STEP
    assert "no probabilities exist for this input" in result.next_step
    assert "analyze_case" in result.next_step and "get_report" in result.next_step
    assert "evidence-only" in result.next_step

    run = core.analyze_case(result.case_handle, settings=settings)
    assert (run.status, run.bundle_id, run.scored_count) == ("partial", None, 0)
    assert any(
        w.startswith("Evidence-only run") and f"covers engine '{PROTENIX}'" in w
        for w in run.warnings
    )
    for phrase in FORBIDDEN:
        assert phrase not in joined(run.warnings)
    assert "evidence-only" in run.next_step and (run.run_id or "?") in run.next_step


def test_shipped_bundles_ask_for_the_condition_of_a_protenix_folder(
    protenix_copy: Path, settings: Settings
) -> None:
    """The shipped state: the built-in B2 bundle covers protenix-v2 under one condition.

    A Protenix folder records no condition, so validation stops with the declare_condition
    question (options: the B2 condition and ``unknown``, each explained in plain words) and
    issues no handle. ``holo_receptor_template_given`` makes the B2 bundle the default;
    ``unknown`` gives the evidence-only path with advice that names the condition.
    """
    asked = core.validate_case(str(protenix_copy), settings=settings)
    assert (asked.status, asked.case_handle, asked.default_bundle) == ("needs_input", None, None)
    assert (asked.engine, asked.condition) == (PROTENIX, "unknown")
    (question,) = asked.questions
    assert (question.id, question.options) == ("declare_condition", [HOLO, "unknown"])
    assert f"{HOLO} = " in question.text and "as a template" in question.text
    assert "unknown = " in question.text and "evidence-only" in question.text
    assert {b.bundle_id: b.compatible for b in asked.bundles} == {
        B2_BUNDLE: False,
        "rp-ring-dev-protenix-v2-s20261205": False,
        SYNTHETIC_BUNDLE: False,
    }
    assert "condition" in next(b.why_not or "" for b in asked.bundles if b.bundle_id == B2_BUNDLE)
    assert any("recorded as unknown" in w for w in asked.warnings)
    assert any("restricted to a condition" in w for w in asked.warnings)
    for phrase in FORBIDDEN:
        assert phrase not in joined(asked.warnings) + question.text + asked.next_step

    holo = core.validate_case(str(protenix_copy), settings=settings, condition=HOLO)
    assert (holo.status, holo.default_bundle, holo.condition) == (
        "supported",
        "rp-ring-dev-protenix-v2-s20261205",
        HOLO,
    )
    assert holo.case_handle is not None

    unknown = core.validate_case(str(protenix_copy), settings=settings, condition="unknown")
    assert (unknown.status, unknown.default_bundle) == ("unsupported", None)
    assert unknown.case_handle is not None and unknown.case_handle != holo.case_handle
    assert unknown.next_step.startswith(core.UNSUPPORTED_NEXT_STEP)
    assert "another condition" in unknown.next_step
    reason = next(w for w in unknown.warnings if "can score this case" in w)
    assert B2_BUNDLE in reason and HOLO in reason


def test_demo_case_is_supported_without_any_question(cyc8_copy: Path, settings: Settings) -> None:
    """The demo path: case.json declares engine, condition and roles, so nothing is asked."""
    result = core.validate_case(str(cyc8_copy), settings=settings)
    assert (result.status, result.default_bundle) == ("supported", SYNTHETIC_BUNDLE)
    assert result.questions == [] and result.errors == [] and result.warnings == []
    assert result.next_step == "Call analyze_case with the case_handle."


# --------------------------------------------------------------------------- condition


def test_declare_condition_question_and_its_three_answers(
    protenix_copy: Path, tmp_path: Path
) -> None:
    """research-demo-1 and the lead's rule: the condition is asked for, never assumed.

    Installed: the synthetic bundle (engine synthetic-fixture) and ``px-holo-v1``, a bundle
    for engine protenix-v2 restricted to ``holo_receptor_template_given``; the built-in B2
    bundle is left out so that ``px-holo-v1`` is the only bundle for the engine. The
    Protenix folder records no condition.

    * no ``condition``: ``needs_input`` with a ``declare_condition`` question whose options
      are the conditions under which an installed bundle would score the case, plus
      ``unknown``. No handle is issued, so nothing can be analysed before the user answered;
    * ``condition`` = the bundle's condition (any letter case): ``supported``, that bundle
      is the default, and the run says who declared the condition;
    * ``condition="unknown"``: the answer is taken; the result is ``unsupported`` (an
      evidence-only run), not the same question again. The reason names the bundle and the
      condition, not the engine, because a bundle for the engine is installed.

    The three results are three different inputs to analyze_case, so the two handles differ.
    """
    make_bundle(tmp_path / "bundles", "px-holo-v1", engines=[PROTENIX], conditions=[HOLO])
    settings = settings_with(
        tmp_path / "state",
        synthetic_only(tmp_path / "synthetic"),
        tmp_path / "bundles",
        builtin=False,
    )

    asked = core.validate_case(str(protenix_copy), settings=settings)
    assert asked.status == "needs_input"
    assert asked.case_handle is None
    assert [q.id for q in asked.questions] == ["declare_condition"]
    question = asked.questions[0]
    assert question.options == [HOLO, "unknown"]
    assert "condition" in question.how_to_answer
    assert "condition" in asked.next_step and "Do not choose" in asked.next_step
    assert not any("covers engine" in w for w in asked.warnings)
    assert {b.bundle_id: b.compatible for b in asked.bundles} == {
        SYNTHETIC_BUNDLE: False,
        "px-holo-v1": False,
    }
    for phrase in FORBIDDEN:
        assert phrase not in joined(asked.warnings) + question.text

    holo = core.validate_case(str(protenix_copy), settings=settings, condition=HOLO.upper())
    assert (holo.status, holo.condition, holo.default_bundle) == ("supported", HOLO, "px-holo-v1")
    assert holo.questions == []
    assert any("declared by the caller" in w and HOLO in w for w in holo.warnings)
    run = core.analyze_case(holo.case_handle or "", settings=settings)
    assert (run.status, run.bundle_id) == ("completed", "px-holo-v1")
    assert any("declared by the caller" in w for w in run.warnings)
    report = core.get_report(run.run_id or "", settings=settings)
    assert report.header.condition == HOLO

    unknown = core.validate_case(str(protenix_copy), settings=settings, condition="unknown")
    assert (unknown.status, unknown.condition, unknown.default_bundle) == (
        "unsupported",
        "unknown",
        None,
    )
    assert unknown.questions == []
    assert unknown.case_handle is not None and unknown.case_handle != holo.case_handle
    reason = next(w for w in unknown.warnings if "can score this case" in w)
    assert "px-holo-v1" in reason and "condition" in reason
    assert not any("covers engine" in w for w in unknown.warnings)
    assert unknown.next_step.startswith(core.UNSUPPORTED_NEXT_STEP)
    evidence = core.analyze_case(unknown.case_handle, settings=settings)
    assert (evidence.status, evidence.bundle_id, evidence.scored_count) == ("partial", None, 0)
    assert any("px-holo-v1" in w and "condition" in w for w in evidence.warnings)

    # Any other statement about the run is kept as given; no bundle applies to it.
    other = core.validate_case(str(protenix_copy), settings=settings, condition="  apo   run ")
    assert (other.status, other.condition, other.questions) == ("unsupported", "apo run", [])


def test_condition_is_not_asked_when_no_answer_could_give_a_probability(
    protenix_copy: Path, tmp_path: Path
) -> None:
    """The question is asked only if an answer can change the result.

    The only bundle for the engine needs ``full_data_sample_0`` too, which the example
    folder does not hold. Whatever the condition, that bundle cannot score the case, so
    the user is not asked; the stated reason is the bundle's own ``why_not``.
    """
    make_bundle(
        tmp_path / "bundles",
        "px-full-v1",
        engines=[PROTENIX],
        conditions=[HOLO],
        required_inputs=["poses", "full_data_sample_0"],
    )
    # Without the built-in B2 bundle, which could score the case under its condition.
    settings = settings_with(
        tmp_path / "state",
        synthetic_only(tmp_path / "synthetic"),
        tmp_path / "bundles",
        builtin=False,
    )
    result = core.validate_case(str(protenix_copy), settings=settings)
    assert (result.status, result.questions) == ("unsupported", [])
    assert result.case_handle is not None
    assert any("px-full-v1" in w and "can score this case" in w for w in result.warnings)


def test_condition_argument_does_not_replace_a_condition_declared_in_case_json(
    cyc8_copy: Path, settings: Settings
) -> None:
    """case.json states ``condition: synthetic``; the argument is reported as unused."""
    plain = core.validate_case(str(cyc8_copy), settings=settings)
    given = core.validate_case(str(cyc8_copy), settings=settings, condition=HOLO)
    assert (given.status, given.condition) == ("supported", "synthetic")
    assert given.case_handle == plain.case_handle
    assert any("was not used" in w and "case.json" in w for w in given.warnings)
    # A blank argument is the same as none.
    blank = core.validate_case(str(cyc8_copy), settings=settings, condition="   ")
    assert blank.warnings == [] and blank.case_handle == plain.case_handle


# --------------------------------------------------------------------------- real reasons


def test_regression_reason_names_the_excluded_bundle_not_the_engine(
    cyc8_copy: Path, tmp_path: Path
) -> None:
    """predict-7: a bundle for the engine exists but is restricted to another condition.

    Before: "No installed model bundle covers engine 'synthetic-fixture'" and "for this
    engine yet", although the one installed bundle lists that engine. The condition comes
    from case.json here, so no question is asked and the advice points at case.json.
    """
    make_bundle(tmp_path / "only", "sf-holo-v1", conditions=[HOLO])
    settings = settings_with(tmp_path / "state", tmp_path / "only", builtin=False)
    result = core.validate_case(str(cyc8_copy), settings=settings)
    assert (result.status, result.questions) == ("unsupported", [])
    reason = next(w for w in result.warnings if "evidence-only table" in w)
    assert "sf-holo-v1" in reason and "condition" in reason and "synthetic" in reason
    assert "covers engine" not in joined(result.warnings)
    assert "for this engine" not in result.next_step
    assert "case.json" in result.next_step


def test_regression_summaries_without_a_ranking_score_fail_a_bundle_that_needs_them(
    cyc8_copy: Path, tmp_path: Path
) -> None:
    """io-5: ``has_summaries`` means "the poses can be ranked", not "summary files are listed".

    The bundle requires the input ``summaries``. With five usable summaries it is the
    default. After one summary lost its ``ranking_score`` the top-ranked pose is undefined
    for the whole case (the missing score could be the highest), so the bundle is reported
    as incompatible with the reason "needs input(s) ... summaries" at validation and at
    analysis, instead of being called compatible and finding its feature empty.
    """
    make_bundle(tmp_path / "only", "sf-rank-v1", required_inputs=["poses", "summaries"])
    settings = settings_with(tmp_path / "state", tmp_path / "only", builtin=False)
    usable = core.validate_case(str(cyc8_copy), settings=settings)
    assert (usable.status, usable.default_bundle) == ("supported", "sf-rank-v1")

    (cyc8_copy / "summary_2.json").write_text('{"plddt": 80.0}\n', encoding="utf-8")
    result = core.validate_case(str(cyc8_copy), settings=settings)
    assert (result.status, result.default_bundle) == ("unsupported", None)
    assert any("summary_2.json" in w and "ranking_score" in w for w in result.warnings)
    reason = next(w for w in result.warnings if "can score this case" in w)
    assert "sf-rank-v1" in reason and "summaries" in reason
    assert "input files the bundle needs" in result.next_step

    run = core.analyze_case(result.case_handle or "", settings=settings)
    assert (run.status, run.bundle_id) == ("partial", None)
    assert any("summaries" in w and "sf-rank-v1" in w for w in run.warnings)
    assert any("summary_2.json" in w for w in run.warnings)
    explicit = core.analyze_case(
        result.case_handle or "", settings=settings, bundle_id="sf-rank-v1"
    )
    assert [e.code for e in explicit.errors] == ["incompatible_bundle"]


def test_regression_identical_pose_files_are_noted_at_validation_and_in_the_run(
    cyc8_copy: Path, settings: Settings
) -> None:
    """io-4: two byte-identical pose files are one pose counted twice, and the user is told.

    pose_1.cif is overwritten with pose_0.cif. The note names both files; the case is
    still analysed, because the distances and counts are what the files say.
    """
    shutil.copyfile(cyc8_copy / "pose_0.cif", cyc8_copy / "pose_1.cif")
    result = core.validate_case(str(cyc8_copy), settings=settings)
    assert result.status == "supported"
    note = next(w for w in result.warnings if "identical content" in w)
    assert "pose_0.cif" in note and "pose_1.cif" in note
    run = core.analyze_case(result.case_handle or "", settings=settings)
    assert run.status == "completed"
    assert note in run.warnings


def test_regression_refused_bundle_file_is_named_and_the_engine_is_not_blamed(
    cyc8_copy: Path, tmp_path: Path
) -> None:
    """predict-1: a bundle that fails its SHA-256 check must not read as "engine not covered".

    The folder holds the released SHA256SUMS and a copy of the built-in bundle with one
    calibrator value edited, so the file is refused. Before: validate said "No installed
    model bundle covers engine 'synthetic-fixture'" and asking for the bundle by id gave
    ``bundle_missing``. Now the file and its refusal are in the warnings of validation and
    of the evidence-only run, and the id gives ``bundle_invalid`` with the refusal's hint.
    """
    folder = tmp_path / "only"
    folder.mkdir()
    shutil.copyfile(builtin_bundle_dir() / "SHA256SUMS", folder / "SHA256SUMS")
    released = (builtin_bundle_dir() / f"{SYNTHETIC_BUNDLE}.bundle.json").read_text("utf-8")
    assert "0.65" in released
    edited = folder / f"{SYNTHETIC_BUNDLE}.bundle.json"
    edited.write_text(released.replace("0.65", "0.66"), encoding="utf-8", newline="\n")
    settings = settings_with(tmp_path / "state", folder, builtin=False)

    result = core.validate_case(str(cyc8_copy), settings=settings)
    assert (result.status, result.bundles, result.default_bundle) == ("unsupported", [], None)
    refusal = next(w for w in result.warnings if "was refused" in w)
    assert edited.name in refusal and "SHA-256" in refusal
    assert "No installed model bundle covers engine" not in joined(result.warnings)
    reason = next(w for w in result.warnings if "evidence-only table" in w)
    assert edited.name in reason and "refused" in reason
    assert "refused bundle file" in result.next_step

    run = core.analyze_case(result.case_handle or "", settings=settings)
    assert (run.status, run.bundle_id) == ("partial", None)
    assert any(w.startswith("Evidence-only run") and edited.name in w for w in run.warnings)
    assert "No installed model bundle covers engine" not in joined(run.warnings)

    by_id = core.analyze_case(
        result.case_handle or "", settings=settings, bundle_id=SYNTHETIC_BUNDLE
    )
    assert by_id.status == "failed"
    assert [e.code for e in by_id.errors] == ["bundle_invalid"]
    assert by_id.errors[0].hint and "Reinstall" in by_id.errors[0].hint


def test_regression_several_compatible_bundles_of_one_kind_give_a_warning(
    cyc8_copy: Path, tmp_path: Path
) -> None:
    """predict-6: the tie rule (smallest id as text) is not "the newest", so it is announced.

    Three compatible bundles of kind synthetic_fixture: ``synthetic-fixture-v1`` (built in),
    ``synthetic-fixture-v10`` and ``synthetic-fixture-v2``. As text, "...-v1" < "...-v10" <
    "...-v2", so v1 is chosen. The warning names the chosen id and the two that were
    passed over and tells how to select another. A caller that names a bundle made the
    choice itself and gets no such warning.
    """
    make_bundle(tmp_path / "extra", "synthetic-fixture-v10")
    make_bundle(tmp_path / "extra", "synthetic-fixture-v2")
    settings = settings_with(tmp_path / "state", tmp_path / "extra")
    result = core.validate_case(str(cyc8_copy), settings=settings)
    assert (result.status, result.default_bundle) == ("supported", SYNTHETIC_BUNDLE)
    warning = next(w for w in result.warnings if "Several compatible model bundles" in w)
    assert f"{SYNTHETIC_BUNDLE} was chosen" in warning
    assert "synthetic-fixture-v10, synthetic-fixture-v2" in warning
    assert "bundle_id" in warning

    run = core.analyze_case(result.case_handle or "", settings=settings)
    assert run.bundle_id == SYNTHETIC_BUNDLE and warning in run.warnings
    chosen = core.analyze_case(
        result.case_handle or "", settings=settings, bundle_id="synthetic-fixture-v2"
    )
    assert chosen.bundle_id == "synthetic-fixture-v2"
    assert not any("Several compatible" in w for w in chosen.warnings)

    # Control: with the built-in bundle alone there is nothing to announce.
    alone = core.validate_case(str(cyc8_copy), settings=settings_with(tmp_path / "state"))
    assert alone.warnings == []


# --------------------------------------------------------------------------- several cases


class OpenSpy:
    """Records every file opened through ``open``, ``io.open`` or ``Path.open``."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.opened: list[Path] = []
        real_open = builtins.open
        real_path_open = Path.open

        def spy_open(file: object, *args: object, **kwargs: object) -> object:
            self._record(file)
            return real_open(file, *args, **kwargs)  # type: ignore[call-overload]

        def spy_path_open(path: Path, *args: object, **kwargs: object) -> object:
            self._record(path)
            return real_path_open(path, *args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(builtins, "open", spy_open)
        monkeypatch.setattr(io, "open", spy_open)
        monkeypatch.setattr(Path, "open", spy_path_open)

    def _record(self, file: object) -> None:
        if isinstance(file, str | os.PathLike):
            self.opened.append(Path(os.fspath(file)))

    def pose_folders(self, root: Path) -> set[str]:
        """First folder below ``root`` of every opened ``.cif`` file."""
        return {
            path.relative_to(root).parts[0]
            for path in self.opened
            if path.suffix.lower() == ".cif" and path.is_relative_to(root)
        }


def test_regression_listing_cases_opens_no_pose_and_a_choice_opens_only_its_case(
    protenix_demo_dir: Path, tmp_path: Path, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """rules-8 and interfaces-6 (case choice), on a parent folder that holds two cases.

    The tool has no knowledge of a DEV/TEST split, so what it opens is decided by where
    it is pointed and by this rule: listing cases for the user to choose from opens no
    pose file, and a choice opens the files of the chosen case only. Before, the first
    pose of every case was opened on every call to read the engine name.

    A wrong ``case_choice`` used to return the same question with no sign that the answer
    had been rejected; now the reply carries an error that says so.
    """
    parent = tmp_path / "runs_of_the_lab"
    ignore = shutil.ignore_patterns(DEFAULT_OUTPUT_DIRNAME)
    for name in ("first", "second"):
        shutil.copytree(protenix_demo_dir, parent / name, ignore=ignore)
    parent = parent.resolve()
    spy = OpenSpy(monkeypatch)

    asked = core.validate_case(str(parent), settings=settings)
    assert asked.status == "needs_input" and asked.errors == []
    assert [q.id for q in asked.questions] == ["choose_case"]
    options = asked.questions[0].options
    assert len(options) == 2 and "first" in options[0] and "second" in options[1]
    assert spy.pose_folders(parent) == set()

    wrong = core.validate_case(str(parent), settings=settings, case_choice="third")
    assert wrong.status == "needs_input"
    assert [q.id for q in wrong.questions] == ["choose_case"]
    assert [e.code for e in wrong.errors] == ["manifest_missing"]
    assert "'third' is not one of the 2 cases" in wrong.errors[0].message
    assert wrong.errors[0].hint and "exactly as written" in wrong.errors[0].hint
    assert spy.pose_folders(parent) == set()

    # "unknown" answers the condition question that the built-in B2 bundle would ask.
    chosen = core.validate_case(
        str(parent), settings=settings, case_choice=options[1], condition="unknown"
    )
    assert (chosen.status, chosen.engine) == ("unsupported", PROTENIX)  # the engine was read
    assert chosen.case_handle is not None
    assert spy.pose_folders(parent) == {"second"}

    # On a folder with one case a choice that names nothing is reported, not silently dropped.
    single = core.validate_case(
        str(parent / "first"), settings=settings, case_choice="third", condition="unknown"
    )
    assert single.status == "unsupported"
    assert any("case_choice 'third' was not used" in w for w in single.warnings)


def test_settings_fixture_has_the_built_in_bundle_only(settings: Settings) -> None:
    """Guard for the tests above: the shared fixture reads no ambient bundle folder."""
    assert settings.bundle_dirs == (builtin_bundle_dir(),)
    assert load_settings(restrict_paths=False, env={}).output_root is None
