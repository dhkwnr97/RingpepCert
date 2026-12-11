"""Discovery of cases in a folder tree. The tests only need file names and first lines."""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import os
from pathlib import Path

import pytest

from ringpepcert.errors import RingpepCertError
from ringpepcert.io.discover import ENGINE_PENDING, detect_engine, discover


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _protenix_set(
    folder: Path, prefix: str, *, ranks: tuple[int, ...] = (0, 1, 2, 3, 4), summaries: bool = True
) -> None:
    """Files with the Protenix names; discovery reads only the first line of one pose."""
    for k in ranks:
        _write(
            folder / f"{prefix}_sample_{k}.cif",
            f"data_{prefix}_sample_{k}_predicted_by_protenix\n#\n",
        )
        if summaries:
            _write(
                folder / f"{prefix}_summary_confidence_sample_{k}.json", '{"ranking_score": 0.5}\n'
            )


def _snapshot(root: Path) -> dict[str, str]:
    """Relative path -> content digest for every file, and "<dir>" for every folder."""
    out: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        out[rel] = "<dir>" if path.is_dir() else hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def test_discover_protenix_tree_and_folder_stays_byte_identical(tmp_path: Path) -> None:
    name = "9XYZ_B_seq_Protenix"
    predictions = tmp_path / name / "seed_101" / "predictions"
    _protenix_set(predictions, name)
    _write(predictions / f"{name}_full_data_sample_0.json", "{}\n")
    _write(predictions / f"{name}_sample_0_wounresol.cif", "data_x\n")  # side product, not a pose
    before = _snapshot(tmp_path)

    found = discover(tmp_path)

    assert _snapshot(tmp_path) == before
    assert len(found.manifests) == 1
    manifest, base_dir = found.manifests[0]
    assert base_dir == predictions
    assert manifest.case_id == name
    assert manifest.engine == "protenix-v2"
    assert manifest.engine_version is None
    assert manifest.condition == "unknown"
    assert manifest.poses == [f"{name}_sample_{k}.cif" for k in range(5)]
    assert manifest.summaries == [f"{name}_summary_confidence_sample_{k}.json" for k in range(5)]
    assert manifest.full_data_sample_0 == f"{name}_full_data_sample_0.json"
    assert manifest.roles is None
    assert any("engine version" in note and "receptor template" in note for note in found.notes)


def test_discover_orders_by_rank_and_reports_missing_summaries(tmp_path: Path) -> None:
    _protenix_set(tmp_path, "job", ranks=(10, 2, 0, 1, 3), summaries=False)
    _write(tmp_path / "job_summary_confidence_sample_0.json", "{}\n")  # incomplete set of summaries
    _write(tmp_path / "job_sample_0.cif", "data_job\n")  # block name without the Protenix suffix
    found = discover(tmp_path)
    manifest, base_dir = found.manifests[0]
    assert base_dir == tmp_path
    assert manifest.poses == [
        f"job_sample_{k}.cif" for k in (0, 1, 2, 3, 10)
    ]  # numeric, not text order
    assert manifest.summaries is None
    assert manifest.engine == "unknown"
    assert any("ranking scores are not used" in note for note in found.notes)


def test_discover_flat_folder_with_five_cifs(tmp_path: Path) -> None:
    folder = tmp_path / "my poses"
    for name in ("e.cif", "a.cif", "c.cif", "b.cif", "d.cif"):
        _write(folder / name, "data_model\n")
    _write(folder / "notes.txt", "not a pose\n")
    found = discover(folder)
    assert len(found.manifests) == 1
    manifest, base_dir = found.manifests[0]
    assert base_dir == folder
    assert manifest.case_id == "my poses"
    assert manifest.engine == "unknown"
    assert manifest.poses == ["a.cif", "b.cif", "c.cif", "d.cif", "e.cif"]
    assert manifest.summaries is None
    assert any("name order" in note for note in found.notes)


def test_discover_two_cases_get_distinct_ids_and_skipped_folders_stay_out(tmp_path: Path) -> None:
    _protenix_set(tmp_path / "run_a" / "predictions", "job")
    _protenix_set(tmp_path / "run_b" / "predictions", "job")  # same prefix in a second folder
    _protenix_set(tmp_path / "other", "second")
    _protenix_set(tmp_path / ".cache", "hidden")
    _protenix_set(tmp_path / "ringpepcert_out" / "run_1", "old_output")
    _protenix_set(tmp_path / "1" / "2" / "3" / "4", "deep_ok")  # depth 4: searched
    _protenix_set(tmp_path / "1" / "2" / "3" / "4" / "5", "too_deep")  # depth 5: not searched

    found = discover(tmp_path)
    ids = sorted(manifest.case_id for manifest, _ in found.manifests)
    assert ids == ["deep_ok", "job@run_a/predictions", "job@run_b/predictions", "second"]
    by_id = {manifest.case_id: base_dir for manifest, base_dir in found.manifests}
    assert by_id["job@run_b/predictions"] == tmp_path / "run_b" / "predictions"


def test_discover_nothing_found_returns_empty_list(tmp_path: Path) -> None:
    assert discover(tmp_path).manifests == []
    for name in ("a.cif", "b.cif", "c.cif"):  # three files are not a pose set
        _write(tmp_path / "sub" / name, "data_x\n")
    assert discover(tmp_path).manifests == []
    assert discover(tmp_path / "does_not_exist").manifests == []


def test_discover_prefers_case_json(tmp_path: Path) -> None:
    payload = {
        "schema_version": "ringpepcert.case.v1",
        "case_id": "declared",
        "engine": "synthetic-fixture",
        "poses": [f"p{k}.cif" for k in range(5)],
    }
    _write(tmp_path / "case.json", json.dumps(payload))
    _protenix_set(tmp_path, "ignored")
    for target in (tmp_path, tmp_path / "case.json"):
        found = discover(target)
        assert [(m.case_id, d) for m, d in found.manifests] == [("declared", tmp_path)]

    # A sub-folder that declares its own case.json is found from the parent as well.
    parent = tmp_path / "parent"
    _write(parent / "nested" / "case.json", json.dumps(payload | {"case_id": "nested"}))
    _protenix_set(parent / "nested", "ignored")
    assert [m.case_id for m, _ in discover(parent).manifests] == ["nested"]

    _write(tmp_path / "case.json", "{not json")
    with pytest.raises(RingpepCertError) as excinfo:
        discover(tmp_path)
    assert excinfo.value.item.code == "manifest_invalid"


def test_regression_only_the_tools_own_output_folder_is_skipped(tmp_path: Path) -> None:
    """``ringpepcert_out`` is skipped by its whole name; a user folder that starts like it is not."""
    _protenix_set(tmp_path / "ringpepcert_out" / "run_1", "old_output")
    _protenix_set(tmp_path / "ringpepcert_outputs_of_lab", "lab_set")
    _protenix_set(tmp_path / "ringpepcert_out_2", "second_lab_set")
    ids = sorted(manifest.case_id for manifest, _ in discover(tmp_path).manifests)
    assert ids == ["lab_set", "second_lab_set"]


def test_regression_pose_file_inside_a_case_json_folder_uses_the_manifest(tmp_path: Path) -> None:
    """Pointing at one pose of a declared case must not drop what its ``case.json`` declares."""
    roles = {"peptide_chains": ["H"], "receptor_chains": ["A"]}
    payload = {
        "schema_version": "ringpepcert.case.v1",
        "case_id": "declared",
        "engine": "synthetic-fixture",
        "condition": "holo_receptor_template_given",
        "poses": [f"p{k}.cif" for k in range(5)],
        "roles": roles,
    }
    _write(tmp_path / "case.json", json.dumps(payload))
    for k in range(5):
        _write(tmp_path / f"p{k}.cif", "data_model\n")
    _write(tmp_path / "notes.txt", "not a pose\n")

    for name in ("p3.cif", "notes.txt"):  # any non-JSON file stands for its folder
        found = discover(tmp_path / name)
        assert len(found.manifests) == 1
        manifest, base_dir = found.manifests[0]
        assert base_dir == tmp_path
        assert (manifest.case_id, manifest.engine) == ("declared", "synthetic-fixture")
        assert manifest.condition == "holo_receptor_template_given"
        assert manifest.roles is not None
        assert found.notes == [f"{name} is a single file; the case.json of its folder was used."]

    # Without a case.json the folder of the file is searched, as before.
    plain = tmp_path / "plain"
    _protenix_set(plain, "job")
    found = discover(plain / "job_sample_2.cif")
    assert [m.case_id for m, _ in found.manifests] == ["job"]
    assert (
        found.notes[0]
        == "job_sample_2.cif is a single file; its folder was searched for the pose set."
    )


class _OpenSpy:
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

    def poses(self) -> list[str]:
        return sorted({path.name for path in self.opened if path.suffix.lower() == ".cif"})


def test_regression_search_of_a_parent_folder_opens_no_pose_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Listing the cases of a parent folder must not open the predictions it lists.

    Three Protenix-named sets in the layout <case>/seed_101/predictions, as under a
    cofold output folder. With ``detect_engines=False`` no ``.cif`` is opened and the
    engine is pending; ``detect_engine`` then opens the first pose of the one chosen case
    and nothing of the other two. The default form is the control: it opens the first
    pose of every set, which is the behaviour the finding is about.
    """
    names = ["AAAA_B_seq_Protenix", "BBBB_C_seq_Protenix", "CCCC_D_seq_Protenix"]
    for name in names:
        _protenix_set(tmp_path / name / "seed_101" / "predictions", name)
    spy = _OpenSpy(monkeypatch)

    found = discover(tmp_path, detect_engines=False)
    assert spy.poses() == []
    assert [m.case_id for m, _ in found.manifests] == names
    assert {m.engine for m, _ in found.manifests} == {ENGINE_PENDING}
    assert [m.summaries is not None for m, _ in found.manifests] == [True, True, True]
    assert any("engine version" in note for note in found.notes)

    manifest, base_dir = found.manifests[1]
    chosen = detect_engine(manifest, base_dir)
    assert chosen.engine == "protenix-v2"
    assert chosen.model_copy(update={"engine": ENGINE_PENDING}) == manifest  # nothing else changed
    assert spy.poses() == ["BBBB_C_seq_Protenix_sample_0.cif"]

    spy.opened.clear()
    eager = discover(tmp_path)  # control: the default reads one pose per set
    assert spy.poses() == [f"{name}_sample_0.cif" for name in names]
    assert [m.engine for m, _ in eager.manifests] == ["protenix-v2"] * 3


def test_detect_engine_leaves_stated_engines_alone_and_never_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A set whose first pose has no Protenix block name: unknown after detection.
    _protenix_set(tmp_path / "other", "job")
    _write(tmp_path / "other" / "job_sample_0.cif", "# comment\n\ndata_job\n")
    manifest, base_dir = discover(tmp_path / "other", detect_engines=False).manifests[0]
    assert manifest.engine == ENGINE_PENDING
    assert detect_engine(manifest, base_dir).engine == "unknown"

    # Five files without the Protenix naming: unknown by rule, never pending, never opened.
    flat = tmp_path / "flat"
    for name in ("a.cif", "b.cif", "c.cif", "d.cif", "e.cif"):
        _write(flat / name, "data_x_predicted_by_protenix\n")
    spy = _OpenSpy(monkeypatch)
    manifest, base_dir = discover(flat, detect_engines=False).manifests[0]
    assert manifest.engine == "unknown"
    assert detect_engine(manifest, base_dir) is manifest
    stated = manifest.model_copy(update={"engine": "synthetic-fixture"})
    assert detect_engine(stated, base_dir) is stated  # a case.json states its engine
    assert spy.poses() == []

    # A pending manifest whose pose is missing, or referenced outside the folder: unknown.
    pending = manifest.model_copy(update={"engine": ENGINE_PENDING, "poses": ["gone.cif"]})
    assert detect_engine(pending, flat).engine == "unknown"
    outside = pending.model_copy(update={"poses": ["../other/job_sample_1.cif"]})
    assert detect_engine(outside, flat).engine == "unknown"
    # Only the attempt on the missing file is seen; the pose outside the folder is not opened.
    assert spy.poses() == ["gone.cif"]
