"""runs.py: the on-disk state that links validate_case, analyze_case and get_report.

Everything is a file under the state folder, so a second ``StateStore`` on the same folder
(another process, a restarted server) must see exactly what the first one wrote.

What ``core.analyze_case`` relies on:

* ``find_run(case, bundle, request)`` returns a run id only for the same triple that was
  passed to ``register_run`` and only while that run's folder still holds ``result.json``;
* ``bundle`` may be ``None`` (evidence-only run) and ``request`` may be ``None`` (no
  idempotency key); ``None`` is a key value of its own, not a wildcard.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ringpepcert.errors import RingpepCertError
from ringpepcert.runs import StateStore, canonical_digest, new_run_id, read_json, write_json_atomic

RECORD = {
    "schema": "ringpepcert.case_record.v1",
    "manifest": {"case_id": "demo", "engine": "synthetic-fixture", "poses": ["a.cif", "b.cif"]},
    "base_dir": "/data/café input/demo case",
    "roles": {"peptide_chains": ["B"], "receptor_chains": ["A"]},
    "input_sha256": {"a.cif": "0" * 64, "b.cif": "1" * 64},
}


def _store(tmp_path: Path) -> StateStore:
    return StateStore(tmp_path / "café state state")  # space and accented letters in the path


def _run_folder(tmp_path: Path, name: str, *, with_result: bool = True) -> Path:
    folder = tmp_path / "out" / name
    folder.mkdir(parents=True)
    if with_result:
        (folder / "result.json").write_text("{}\n", encoding="utf-8", newline="\n")
    return folder


def _code(exc: pytest.ExceptionInfo[RingpepCertError]) -> str:
    assert exc.value.item.hint
    return exc.value.item.code


# --------------------------------------------------------------------------- cases


def test_save_case_is_deterministic_and_round_trips(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.save_case(RECORD)
    assert re.fullmatch(r"case_[0-9a-f]{16}", handle)
    assert handle == "case_" + canonical_digest(RECORD)[:16]

    # Same content -> same handle: again, with another key order, from another store object.
    reordered = dict(reversed(list(RECORD.items())))
    assert list(reordered) != list(RECORD)
    assert store.save_case(RECORD) == handle
    assert store.save_case(reordered) == handle
    assert StateStore(store.root).save_case(json.loads(json.dumps(RECORD))) == handle
    assert [p.name for p in (store.root / "cases").iterdir()] == [f"{handle}.json"]

    # Any change of content (here one input hash) -> another handle.
    changed = {**RECORD, "input_sha256": {**RECORD["input_sha256"], "a.cif": "f" * 64}}
    assert store.save_case(changed) != handle

    assert StateStore(store.root).load_case(handle) == RECORD
    raw = (store.root / "cases" / f"{handle}.json").read_bytes()
    assert "café input".encode() in raw  # stored as UTF-8 text, not as ASCII escapes
    assert b"\r" not in raw


@pytest.mark.parametrize(
    "handle", ["case_0123456789abcdef", "case_xyz", "", "../cases/x", "run_20261208_000000_abcdef"]
)
def test_load_case_of_an_unknown_handle(tmp_path: Path, handle: str) -> None:
    store = _store(tmp_path)
    store.save_case(RECORD)
    with pytest.raises(RingpepCertError) as caught:
        store.load_case(handle)
    assert _code(caught) == "unknown_handle"


# What a damaged JSON record can look like on disk. Each entry is the raw file content.
_DAMAGED = [
    pytest.param(b"", id="empty_file"),
    pytest.param(b"{not json", id="not_json"),
    pytest.param(b"\xff\xfe{\x00}\x00", id="utf16"),
    pytest.param(b"[" * 200_000, id="nested_too_deep"),
    pytest.param(b"[]", id="a_list"),
    pytest.param(b"null", id="null"),
    pytest.param(b'"text"', id="a_string"),
    pytest.param(b"{}", id="empty_object"),
]


@pytest.mark.parametrize("content", _DAMAGED)
def test_a_damaged_case_record_is_an_unknown_handle(tmp_path: Path, content: bytes) -> None:
    """A stored case that is not the record its handle stands for is answered in code.

    The handle is ``"case_" + sha256(canonical JSON of the record)[:16]``, so the record
    can be checked against its own name. Reading it back and hashing it again gives the
    same text (JSON objects, strings, integers and finite floats survive the round trip),
    so an untouched record always matches; anything else is ``unknown_handle`` with the
    way out (validate again), instead of JSONDecodeError or KeyError further up.
    """
    store = _store(tmp_path)
    handle = store.save_case(RECORD)
    path = store.root / "cases" / f"{handle}.json"
    path.write_bytes(content)
    with pytest.raises(RingpepCertError) as caught:
        store.load_case(handle)
    assert _code(caught) == "unknown_handle"
    assert caught.value.item.path == str(path)
    assert "validate_case" in caught.value.item.hint

    # validate_case writes the same record under the same handle: that repairs the file.
    assert store.save_case(RECORD) == handle
    assert store.load_case(handle) == RECORD


def test_a_case_record_edited_after_it_was_written_is_an_unknown_handle(tmp_path: Path) -> None:
    store = _store(tmp_path)
    handle = store.save_case(RECORD)
    path = store.root / "cases" / f"{handle}.json"
    # Valid JSON, valid shape, one input hash changed: analyze_case would compare the
    # input files with a hash that validate_case never saw.
    edited = {**RECORD, "input_sha256": {**RECORD["input_sha256"], "a.cif": "f" * 64}}
    write_json_atomic(path, edited)
    with pytest.raises(RingpepCertError) as caught:
        store.load_case(handle)
    assert _code(caught) == "unknown_handle"
    assert "does not match" in caught.value.item.message

    # Rewriting the same content in another layout is not a change of the record.
    path.write_text(json.dumps(RECORD, ensure_ascii=True), encoding="utf-8")
    assert store.load_case(handle) == RECORD


def test_save_case_reports_an_unwritable_state_folder(tmp_path: Path) -> None:
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(RingpepCertError) as caught:
        StateStore(blocker).save_case(RECORD)
    assert _code(caught) == "output_not_writable"
    assert caught.value.item.path == str(blocker)


# --------------------------------------------------------------------------- runs


def test_find_run_matches_the_exact_request_and_needs_a_stored_result(tmp_path: Path) -> None:
    store = _store(tmp_path)
    case = "case_0123456789abcdef"
    first = "run_20261208_090000_aaaaaa"
    assert store.find_run(case, "unit-b2", None) is None  # nothing registered yet

    folder = _run_folder(tmp_path, first, with_result=False)
    store.register_run(first, folder, case, "unit-b2", None)
    assert store.run_dir(first) == folder
    assert store.find_run(case, "unit-b2", None) is None  # registered, but no result.json
    (folder / "result.json").write_text("{}\n", encoding="utf-8", newline="\n")
    assert store.find_run(case, "unit-b2", None) == first
    assert StateStore(store.root).find_run(case, "unit-b2", None) == first  # no memory state

    # Another case, another bundle, no bundle, or a request id: all different requests.
    assert store.find_run("case_fedcba9876543210", "unit-b2", None) is None
    assert store.find_run(case, "other-bundle", None) is None
    assert store.find_run(case, None, None) is None
    assert store.find_run(case, "unit-b2", "req-1") is None

    # A run registered under a request id is found by that id only.
    second = "run_20261208_090100_bbbbbb"
    store.register_run(second, _run_folder(tmp_path, second), case, "unit-b2", "req-1")
    assert store.find_run(case, "unit-b2", "req-1") == second
    assert store.find_run(case, "unit-b2", "req-2") is None
    assert store.find_run(case, "unit-b2", None) == first

    # Evidence-only runs (bundle None) have their own key.
    third = "run_20261208_090200_cccccc"
    store.register_run(third, _run_folder(tmp_path, third), case, None, None)
    assert store.find_run(case, None, None) == third
    assert store.find_run(case, "unit-b2", None) == first

    # Registering the same request again points it at the newer run; the older run stays readable.
    fourth = "run_20261208_090300_dddddd"
    store.register_run(fourth, _run_folder(tmp_path, fourth), case, "unit-b2", None)
    assert store.find_run(case, "unit-b2", None) == fourth
    assert store.run_dir(first) == folder


def test_a_deleted_run_folder_is_not_reused(tmp_path: Path) -> None:
    store = _store(tmp_path)
    case = "case_0123456789abcdef"
    run_id = "run_20261208_090000_aaaaaa"
    folder = _run_folder(tmp_path, run_id)
    store.register_run(run_id, folder, case, None, None)
    assert store.find_run(case, None, None) == run_id

    (folder / "result.json").unlink()
    folder.rmdir()
    assert store.find_run(case, None, None) is None  # analyze_case then computes a new run
    with pytest.raises(RingpepCertError) as caught:
        store.run_dir(run_id)
    assert _code(caught) == "unknown_run"
    assert caught.value.item.path == str(folder)


@pytest.mark.parametrize(
    "run_id", ["run_20261208_090000_aaaaaa", "run_1", "", "../runs/x", "case_0123456789abcdef"]
)
def test_run_dir_of_an_unknown_id(tmp_path: Path, run_id: str) -> None:
    store = _store(tmp_path)
    known = "run_20261208_090000_bbbbbb"
    store.register_run(known, _run_folder(tmp_path, known), "case_0123456789abcdef", None, None)
    with pytest.raises(RingpepCertError) as caught:
        store.run_dir(run_id)
    assert _code(caught) == "unknown_run"


@pytest.mark.parametrize(
    "content",
    [
        *_DAMAGED,
        pytest.param(b'{"run_id": "run_20261208_090000_aaaaaa"}', id="no_run_dir"),
        pytest.param(b'{"run_dir": null}', id="run_dir_null"),
        pytest.param(b'{"run_dir": 5}', id="run_dir_number"),
        pytest.param(b'{"run_dir": ["a"]}', id="run_dir_list"),
        pytest.param(b'{"run_dir": ""}', id="run_dir_empty"),
        pytest.param(b'{"run_dir": "  "}', id="run_dir_blank"),
    ],
)
def test_run_pointer_without_run_dir_is_unknown_run(tmp_path: Path, content: bytes) -> None:
    """A run record that cannot say where the run is counts as "no such run".

    Before: ``read_json(path)["run_dir"]`` was unguarded, so ``{}`` raised KeyError; the
    MCP layer showed a tool error without text, and analyze_case hit the same record on
    every call for that case and bundle and failed each time. Now ``run_dir`` raises the
    coded ``unknown_run`` and ``find_run`` treats the request as not yet computed, so the
    next analyze_case writes a fresh run and both records.

    The empty ``run_dir`` is in the list because ``Path("")`` is the current folder, which
    exists: without a check the store would answer with whatever folder the process runs in.
    """
    store = _store(tmp_path)
    case = "case_0123456789abcdef"
    run_id = "run_20261208_090000_aaaaaa"
    folder = _run_folder(tmp_path, run_id)
    store.register_run(run_id, folder, case, "unit-b2", None)
    assert store.find_run(case, "unit-b2", None) == run_id

    pointer = store.root / "runs" / f"{run_id}.json"
    pointer.write_bytes(content)
    with pytest.raises(RingpepCertError) as caught:
        store.run_dir(run_id)
    assert _code(caught) == "unknown_run"
    assert caught.value.item.path == str(pointer)
    assert "analyze_case" in caught.value.item.hint
    assert store.find_run(case, "unit-b2", None) is None  # nothing to reuse, no exception

    # The next run for the same request repairs the state; the result folder was never touched.
    newer = "run_20261208_090500_bbbbbb"
    store.register_run(newer, _run_folder(tmp_path, newer), case, "unit-b2", None)
    assert store.find_run(case, "unit-b2", None) == newer
    assert (folder / "result.json").is_file()


@pytest.mark.parametrize(
    "content",
    [
        *_DAMAGED,
        pytest.param(b'{"run": "run_20261208_090000_aaaaaa"}', id="no_run_id"),
        pytest.param(b'{"run_id": null}', id="run_id_null"),
        pytest.param(b'{"run_id": 7}', id="run_id_number"),
        pytest.param(b'{"run_id": "../runs/x"}', id="run_id_not_an_id"),
        pytest.param(b'{"run_id": "run_20261208_090000_ffffff"}', id="run_id_not_recorded"),
    ],
)
def test_a_damaged_request_record_means_nothing_to_reuse(tmp_path: Path, content: bytes) -> None:
    store = _store(tmp_path)
    case = "case_0123456789abcdef"
    run_id = "run_20261208_090000_aaaaaa"
    store.register_run(run_id, _run_folder(tmp_path, run_id), case, None, "req-1")
    (request,) = (store.root / "requests").iterdir()
    request.write_bytes(content)
    assert store.find_run(case, None, "req-1") is None
    assert store.run_dir(run_id).name == run_id  # the run itself is still readable by id


def test_find_run_does_not_judge_the_content_of_the_result(tmp_path: Path) -> None:
    # Division of work with core.analyze_case: the store answers "is a result file there",
    # the core reads it and computes a new run when it cannot be read. A store that parsed
    # the file here would hide a damaged result from get_report's own, clearer error.
    store = _store(tmp_path)
    case = "case_0123456789abcdef"
    run_id = "run_20261208_090000_aaaaaa"
    folder = _run_folder(tmp_path, run_id)
    store.register_run(run_id, folder, case, None, None)
    (folder / "result.json").write_text("{not json", encoding="utf-8")
    assert store.find_run(case, None, None) == run_id
    assert store.run_dir(run_id) == folder


def test_new_run_id_format() -> None:
    run_id = new_run_id(datetime(2026, 12, 8, 9, 5, 7, tzinfo=UTC))
    assert re.fullmatch(r"run_20261208_090507_[0-9a-f]{6}", run_id)


def test_new_run_id_is_accepted_by_the_store(tmp_path: Path) -> None:
    store = _store(tmp_path)
    run_id = new_run_id(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))
    store.register_run(run_id, _run_folder(tmp_path, run_id), "case_0123456789abcdef", None, None)
    assert store.run_dir(run_id).name == run_id


# --------------------------------------------------------------------------- atomic write


def test_write_json_atomic_leaves_no_temp_file(tmp_path: Path) -> None:
    target = tmp_path / "café output" / "sub dir" / "data.json"
    write_json_atomic(target, {"b": 1, "a": "é"})
    assert [p.name for p in target.parent.iterdir()] == ["data.json"]
    assert target.read_bytes() == '{\n  "a": "é",\n  "b": 1\n}\n'.encode()
    assert read_json(target) == {"a": "é", "b": 1}

    write_json_atomic(target, [1, 2])  # replaces an existing file
    assert read_json(target) == [1, 2]
    assert [p.name for p in target.parent.iterdir()] == ["data.json"]

    # A payload that cannot be serialised: the error surfaces, the old content stays, and
    # no temporary file is left behind.
    with pytest.raises(TypeError):
        write_json_atomic(target, {"bad": object()})
    assert read_json(target) == [1, 2]
    assert [p.name for p in target.parent.iterdir()] == ["data.json"]
