"""predict/bundle.py: reading, checking, listing and choosing model bundles.

A bundle is one ``<bundle_id>.bundle.json`` file. Its digest is the SHA-256 of the file
content with CRLF turned into LF, so a Windows checkout and the released file agree.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

import ringpepcert.predict.bundle as bundle_module
from ringpepcert.contracts import Bundle, BundleRef, ErrorItem
from ringpepcert.errors import RingpepCertError
from ringpepcert.predict import (
    bundle_refs,
    choose_bundle,
    compatibility,
    get_bundle,
    list_bundles,
    load_bundle,
)
from ringpepcert.predict.bundle import (
    BUNDLE_SUFFIX,
    KIND_ORDER,
    SUMS_NAME,
    rejected_bundles,
    same_kind_alternatives,
)
from ringpepcert.settings import Settings, load_settings


def _payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": "ringpepcert.bundle.v1",
        "bundle_id": "unit-b2",
        "bundle_kind": "baseline_b2_dev",
        "label_basis": "provisional",
        "notice": "Unit-test bundle. Not for interpretation.",
        "engines": ["protenix-v2"],
        "conditions": ["holo_receptor_template_given"],
        "n_poses": 5,
        "candidate_radius_A": 8.0,
        "c_star_A": 4.5,
        "feature_schema": "ringpepcert.pairs.v1",
        "features": ["k_label_frac"],
        "required_inputs": ["poses"],
        "members": [
            {
                "scorer": {"kind": "feature", "feature": "k_label_frac"},
                "calibrator": {"kind": "isotonic", "x": [0.0, 1.0], "y": [0.05, 0.9]},
            }
        ],
        "created": "2026-12-08",
    }
    payload.update(overrides)
    return payload


def _write(folder: Path, payload: Any, *, name: str | None = None, newline: str = "\n") -> Path:
    """Write a bundle file with the given line ending; return its path."""
    folder.mkdir(parents=True, exist_ok=True)
    if name is None:
        name = f"{payload['bundle_id']}.bundle.json"
    text = payload if isinstance(payload, str) else json.dumps(payload, indent=2) + "\n"
    path = folder / name
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return path


def _settings(tmp_path: Path, *folders: Path) -> Settings:
    """Settings that look for bundles only in ``folders`` (not in the packaged folder)."""
    base = load_settings(restrict_paths=False, state_dir=str(tmp_path / "state"), env={})
    return dataclasses.replace(base, bundle_dirs=tuple(folders))


def _fails(path: Path, code: str, *, at: Path | None = None) -> RingpepCertError:
    """``load_bundle(path)`` must fail with ``code``; ``at`` is the file the error points to."""
    with pytest.raises(RingpepCertError) as caught:
        load_bundle(path)
    assert caught.value.item.code == code
    assert caught.value.item.path == str(at or path)
    assert caught.value.item.hint  # every failure names the next action
    return caught.value


def _lf_digest(path: Path) -> str:
    """The digest ``load_bundle`` reports: SHA-256 of the content with CRLF turned into LF."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _sums_line(path: Path) -> str:
    return f"{_lf_digest(path)}  {path.name}\n"


def _ref(bundle_id: str, *, compatible: bool, kind: str = "baseline_b2_dev") -> BundleRef:
    return BundleRef(
        bundle_id=bundle_id,
        bundle_kind=kind,
        label_basis="provisional",
        engines=["protenix-v2"],
        compatible=compatible,
        why_not=None if compatible else "not for this engine",
        notice="n",
    )


# --------------------------------------------------------------------------- load_bundle


def test_load_bundle_gives_the_same_sha256_for_lf_and_crlf(tmp_path: Path) -> None:
    lf = _write(
        tmp_path / "café models lf", _payload()
    )  # a folder with a space and accented letters
    crlf = _write(tmp_path / "crlf", _payload(), newline="\r\n")
    assert b"\r\n" not in lf.read_bytes()
    assert b"\r\n" in crlf.read_bytes()

    bundle_lf, digest_lf = load_bundle(lf)
    bundle_crlf, digest_crlf = load_bundle(crlf)
    assert digest_lf == digest_crlf == hashlib.sha256(lf.read_bytes()).hexdigest()
    assert digest_crlf != hashlib.sha256(crlf.read_bytes()).hexdigest()
    assert bundle_lf == bundle_crlf == Bundle.model_validate(_payload())
    assert bundle_lf.c_star_A == 4.5


def test_sha256sums_is_checked_when_present(tmp_path: Path) -> None:
    folder = tmp_path / "bundles"
    path = _write(folder, _payload(), newline="\r\n")
    digest = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    sums = folder / "SHA256SUMS"

    # Registered digest of the LF content; "*name" (binary mode) and upper case are accepted.
    sums.write_text(f"{digest.upper()} *{path.name}\n", encoding="utf-8", newline="\n")
    assert load_bundle(path)[1] == digest

    # A folder with SHA256SUMS vouches for its files: a bundle the list does not name was
    # added afterwards and is refused (it used to load unchecked).
    sums.write_text(f"{'0' * 64}  other.bundle.json\n", encoding="utf-8", newline="\n")
    error = _fails(path, "bundle_invalid")
    assert "not listed" in error.item.message

    sums.write_text(f"{'0' * 64}  {path.name}\n", encoding="utf-8", newline="\n")
    error = _fails(path, "bundle_invalid")
    assert "SHA-256" in error.item.message

    # One edited byte is enough.
    sums.write_text(f"{digest}  {path.name}\n", encoding="utf-8", newline="\n")
    edited = _payload()
    edited["members"][0]["calibrator"]["y"] = [0.05, 0.91]
    _write(folder, edited)
    _fails(path, "bundle_invalid")


@pytest.mark.parametrize(
    "sums_text",
    [
        pytest.param("", id="empty"),
        pytest.param(" \n\t\n\n", id="whitespace_only"),
        pytest.param("# checksums of the release files\n", id="comment_only"),
        pytest.param(f"{'0' * 64}  other.bundle.json\n", id="other_file_only"),
        pytest.param(f"{'0' * 64}  some other name.bundle.json\n", id="name_with_spaces_only"),
    ],
)
def test_sha256sums_presence_is_the_switch(tmp_path: Path, sums_text: str) -> None:
    """A folder that holds ``SHA256SUMS`` is checked, whatever could be parsed from the file.

    Rule: file absent -> no check; file present -> a bundle loads only if the file lists it
    with the right digest. The old code used "at least one line was parsed" as the switch,
    so an empty file, blank lines or a comment of several words switched the check off and
    an unlisted (or edited) bundle loaded. The bundle here is valid; only the list varies.
    """
    folder = tmp_path / "bundles"
    path = _write(folder, _payload())
    assert load_bundle(path)[0].bundle_id == "unit-b2"  # no SHA256SUMS: not checked

    (folder / SUMS_NAME).write_bytes(sums_text.encode("utf-8"))
    error = _fails(path, "bundle_invalid")
    assert "not listed" in error.item.message
    assert SUMS_NAME in error.item.hint

    # Listing the file is what makes it load again, not removing lines.
    (folder / SUMS_NAME).write_bytes((sums_text + _sums_line(path)).encode("utf-8"))
    assert load_bundle(path)[1] == _lf_digest(path)


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("{digest}", id="one_field"),
        pytest.param("sha256 {digest} {name}", id="three_fields_digest_second"),
        pytest.param("{name}  {digest}", id="name_before_digest"),
        pytest.param("SHA256 ({name}) = {digest}", id="bsd_style"),
        pytest.param("{sha1}  {name}", id="forty_hex_digits"),
        pytest.param("{digest}x  {name}", id="sixty_five_characters"),
    ],
)
def test_a_sha256sums_line_that_cannot_be_read_refuses_the_folder(
    tmp_path: Path, line: str
) -> None:
    """A list that cannot be read in full cannot vouch for the folder.

    Each line holds the right digest of the bundle, but not as ``<sha256>  <name>``. The old
    code dropped such lines without a word; the bundle then counted as "not listed" at
    best, and with no other line the whole check was off. Now the error names
    ``SHA256SUMS`` and the line, because that is the file the user has to repair.
    """
    folder = tmp_path / "bundles"
    path = _write(folder, _payload())
    text = f"{'0' * 64}  other.bundle.json\n" + line.format(
        digest=_lf_digest(path), name=path.name, sha1="a" * 40
    )
    sums = folder / SUMS_NAME
    sums.write_text(text + "\n", encoding="utf-8", newline="\n")
    error = _fails(path, "bundle_invalid", at=sums)
    assert SUMS_NAME in error.item.message
    assert "line 2" in error.item.message
    assert path.name in error.item.message  # says which bundle could not be checked


def test_sha256sums_with_two_digests_for_one_file_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "bundles"
    path = _write(folder, _payload())
    sums = folder / SUMS_NAME
    # The same line twice says nothing new and is accepted.
    sums.write_text(_sums_line(path) * 2, encoding="utf-8", newline="\n")
    assert load_bundle(path)[1] == _lf_digest(path)
    # Two different digests: no way to know which one is meant, so neither is used
    # (taking the last one would let an appended line override the released one).
    for text in (
        _sums_line(path) + f"{'0' * 64}  {path.name}\n",
        f"{'0' * 64}  {path.name}\n" + _sums_line(path),
    ):
        sums.write_text(text, encoding="utf-8", newline="\n")
        error = _fails(path, "bundle_invalid", at=sums)
        assert "two different digests" in error.item.message


@pytest.mark.parametrize(
    ("head", "newline"),
    [
        pytest.param(b"\xef\xbb\xbf", "\n", id="utf8_bom"),  # Notepad "UTF-8 with BOM"
        pytest.param(b"", "\r\n", id="crlf"),
        pytest.param(b"\xef\xbb\xbf", "\r\n", id="utf8_bom_crlf"),
    ],
)
def test_sha256sums_saved_by_a_windows_editor_still_vouches(
    tmp_path: Path, head: bytes, newline: str
) -> None:
    """A byte order mark or CRLF in ``SHA256SUMS`` changes nothing.

    The old code decoded with ``utf-8``, so the mark became the first character of the
    first digest (65 characters, never equal to a digest) and the first listed bundle was
    refused although nothing was wrong with it. Comment and blank lines are skipped.
    """
    folder = tmp_path / "café folder"
    path = _write(folder, _payload())
    body = f"{_sums_line(path)}\n# released 2026-12-08\n{'0' * 64}  other.bundle.json\n"
    sums = folder / SUMS_NAME
    sums.write_bytes(head + body.replace("\n", newline).encode("utf-8"))
    assert load_bundle(path)[1] == _lf_digest(path)

    # The check is on, not skipped: one edited value is still refused.
    edited = _payload()
    edited["members"][0]["calibrator"]["y"] = [0.05, 0.91]
    _write(folder, edited)
    error = _fails(path, "bundle_invalid")
    assert "SHA-256" in error.item.message


@pytest.mark.parametrize(
    "encoding",
    [
        pytest.param("utf-16", id="utf16_with_bom"),  # Windows PowerShell 5.1 ``>`` writes this
        pytest.param("utf-16-le", id="utf16_le"),
        pytest.param("cp949", id="cp949"),
    ],
)
def test_sha256sums_in_another_encoding_is_bundle_invalid(tmp_path: Path, encoding: str) -> None:
    """Not UTF-8 -> ``bundle_invalid`` that names ``SHA256SUMS`` (it was UnicodeDecodeError).

    UTF-16 text either is no valid UTF-8 (BOM 0xFF 0xFE) or decodes to characters
    separated by NUL, which is no ``<sha256>  <name>`` line; the cp949 text holds a non-ASCII
    comment whose bytes are not valid UTF-8. All three end in the same coded error.
    """
    folder = tmp_path / "bundles"
    path = _write(folder, _payload())
    sums = folder / SUMS_NAME
    sums.write_bytes(f"# Release list Ω\n{_sums_line(path)}".encode(encoding))
    error = _fails(path, "bundle_invalid", at=sums)
    assert SUMS_NAME in error.item.message
    assert "UTF-8" in error.item.hint


def test_wrong_file_name_is_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, _payload(), name="renamed.bundle.json")
    error = _fails(path, "bundle_invalid")
    assert "unit-b2" in error.item.message


def _drop(key: str) -> dict[str, Any]:
    payload = _payload()
    del payload[key]
    return payload


def _wrong_scorer_feature() -> dict[str, Any]:
    payload = _payload()
    payload["members"][0]["scorer"]["feature"] = "k8_frac"  # not in "features"
    return payload


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("{not json", id="not_json"),
        pytest.param("[1, 2, 3]\n", id="top_level_list"),
        pytest.param(_payload(surprise=1), id="extra_key"),
        pytest.param(_drop("notice"), id="missing_notice"),
        pytest.param(_drop("c_star_A"), id="missing_c_star"),
        pytest.param(_payload(n_poses=4), id="n_poses_4"),
        pytest.param(_payload(n_poses=25), id="n_poses_25"),
        pytest.param(_payload(candidate_radius_A=7.5), id="radius_7.5"),
        pytest.param(_payload(c_star_A=0.0), id="c_star_0"),
        pytest.param(_payload(bundle_kind="final"), id="unknown_kind"),
        pytest.param(_payload(schema_version="ringpepcert.bundle.v2"), id="other_schema"),
        pytest.param(_payload(members=[]), id="no_members"),
        pytest.param(_wrong_scorer_feature(), id="scorer_feature_not_listed"),
    ],
)
def test_schema_errors_are_bundle_invalid(tmp_path: Path, content: Any) -> None:
    path = _write(tmp_path, content, name="unit-b2.bundle.json")
    _fails(path, "bundle_invalid")


def _raw_json(payload: dict[str, Any]) -> str:
    """JSON text of ``payload`` with the placeholders turned into bare number tokens.

    ``"@NaN@"`` becomes ``NaN``, ``"@Infinity@"`` becomes ``Infinity`` and
    ``"@-Infinity@"`` becomes ``-Infinity``. The files are written as text on purpose:
    these tokens are not JSON, yet Python's ``json`` module reads them as float nan / inf,
    so a bundle file on disk can hold them and nothing but the bundle schema refuses them.
    """
    text = json.dumps(payload, indent=2) + "\n"
    for token in ("NaN", "Infinity", "-Infinity"):
        text = text.replace(f'"@{token}@"', token)
    assert "@" not in text
    return text


def _with_calibrator(x: list[Any], y: list[Any]) -> dict[str, Any]:
    payload = _payload()
    payload["members"][0]["calibrator"] = {"kind": "isotonic", "x": x, "y": y}
    return payload


def _logistic(**scorer_overrides: Any) -> dict[str, Any]:
    """A valid two-feature logistic bundle; ``scorer_overrides`` replace scorer fields."""
    scorer: dict[str, Any] = {
        "kind": "logistic",
        "intercept": 0.0,
        "coef": [1.0, -1.0],
        "mean": [0.5, 5.0],
        "scale": [0.25, 2.0],
    }
    scorer.update(scorer_overrides)
    member = {
        "scorer": scorer,
        "calibrator": {"kind": "isotonic", "x": [-4.0, 4.0], "y": [0.05, 0.9]},
    }
    return _payload(features=["k_label_frac", "min_distance_A"], members=[member])


def _one_feature(name: str) -> dict[str, Any]:
    """A bundle that is consistent in itself and scores by the feature ``name``."""
    payload = _payload(features=[name])
    payload["members"][0]["scorer"]["feature"] = name
    return payload


def test_the_payloads_the_rejection_table_varies_are_valid(tmp_path: Path) -> None:
    # Control for the table below: without the one changed value every payload loads, so
    # each refusal there is caused by that value and by nothing else.
    for number, payload in enumerate(
        (_payload(), _with_calibrator([0.0, 0.5, 1.0], [0.0, 0.5, 1.0]), _logistic())
    ):
        text = _raw_json(payload)
        path = _write(tmp_path / str(number), text, name="unit-b2.bundle.json")
        assert load_bundle(path)[0] == Bundle.model_validate(payload)
    assert load_bundle(_write(tmp_path / "f", _one_feature("k8_frac")))[0].features == ["k8_frac"]


@pytest.mark.parametrize(
    ("payload", "names"),
    [
        # A feature the pair table does not have: scoring would fail with KeyError.
        pytest.param(_one_feature("plddt_mean"), "plddt_mean", id="unknown_feature"),
        pytest.param(
            _payload(features=["k_label_frac", "plddt_mean"]),
            "plddt_mean",
            id="unknown_feature_unused",
        ),
        pytest.param(
            _payload(features=["k_label_frac", "k_label_frac"]), "twice", id="feature_twice"
        ),
        # c* is the label definition: 4.5 A and nothing else, and never above the 8 A radius.
        pytest.param(_payload(c_star_A=5.0), "c_star_A", id="c_star_5.0"),
        pytest.param(_payload(c_star_A=9.0), "c_star_A", id="c_star_above_radius"),
        pytest.param(_payload(c_star_A="@Infinity@"), "c_star_A", id="c_star_inf"),
        pytest.param(_payload(c_star_A="@NaN@"), "c_star_A", id="c_star_nan"),
        # Calibrator knots. NaN passes every comparison-based check (nan <= a, nan < 0 and
        # nan > 1 are all False), and [0, inf] is strictly increasing.
        pytest.param(
            _with_calibrator([0.0, 0.5, 1.0], [0.0, "@NaN@", 1.0]), "calibrator.y", id="nan_knot_y"
        ),
        pytest.param(
            _with_calibrator([0.0, "@NaN@", 1.0], [0.0, 0.5, 1.0]), "calibrator.x", id="nan_knot_x"
        ),
        pytest.param(
            _with_calibrator([0.0, "@Infinity@"], [0.05, 0.9]), "calibrator.x", id="inf_knot_x"
        ),
        pytest.param(
            _with_calibrator(["@-Infinity@", 1.0], [0.05, 0.9]),
            "calibrator.x",
            id="neg_inf_knot_x",
        ),
        # Logistic scorer. scale = inf maps every row to the same logit (p constant, no
        # flag); NaN in coef or mean makes every probability NaN ("missing_feature").
        pytest.param(_logistic(scale=[0.25, "@Infinity@"]), "scale", id="inf_scale"),
        pytest.param(_logistic(scale=["@NaN@", 2.0]), "scale", id="nan_scale"),
        pytest.param(_logistic(coef=[1.0, "@NaN@"]), "coef", id="nan_coef"),
        pytest.param(_logistic(mean=["@NaN@", 5.0]), "mean", id="nan_mean"),
        pytest.param(_logistic(intercept="@-Infinity@"), "intercept", id="neg_inf_intercept"),
    ],
)
def test_unscorable_or_non_finite_bundles_are_bundle_invalid(
    tmp_path: Path, payload: dict[str, Any], names: str
) -> None:
    """A bundle that could not be scored, or that holds NaN / Infinity, is refused on load.

    Before the schema was tightened each of these files loaded, was offered as compatible
    and failed (or gave meaningless numbers) only when a case was scored. Now the refusal
    happens at load time, carries ``bundle_invalid`` and names the field.
    """
    text = _raw_json(payload)
    json.loads(text)  # the JSON reader takes the file as it is; only the schema says no
    path = _write(tmp_path, text, name="unit-b2.bundle.json")
    error = _fails(path, "bundle_invalid")
    assert names in error.item.message


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("[" * 200_000, id="open_brackets"),
        pytest.param("[" * 200_000 + "]" * 200_000, id="balanced_brackets"),
        pytest.param('{"a":' * 200_000 + "1" + "}" * 200_000, id="nested_objects"),
    ],
)
def test_deeply_nested_json_is_bundle_invalid(tmp_path: Path, text: str) -> None:
    # json.loads raises RecursionError here, which is not a ValueError; it used to leave
    # load_bundle and end as internal_error for every case.
    path = _write(tmp_path, text, name="unit-b2.bundle.json")
    error = _fails(path, "bundle_invalid")
    assert "unit-b2.bundle.json" in error.item.message


def test_a_bundle_file_that_is_not_utf8_is_bundle_invalid(tmp_path: Path) -> None:
    folder = tmp_path / "bundles"
    folder.mkdir()
    path = folder / "unit-b2.bundle.json"
    path.write_bytes(json.dumps(_payload()).encode("utf-16"))
    _fails(path, "bundle_invalid")


def test_unreadable_file_is_bundle_missing(tmp_path: Path) -> None:
    _fails(tmp_path / "absent.bundle.json", "bundle_missing")


def test_a_bundle_path_that_is_a_folder_is_bundle_invalid(tmp_path: Path) -> None:
    # Something is there under the bundle's name, so "not installed" would mislead.
    path = tmp_path / "unit-b2.bundle.json"
    path.mkdir()
    _fails(path, "bundle_invalid")


# --------------------------------------------------------------------------- compatibility


def test_compatibility_reasons() -> None:
    bundle = Bundle.model_validate(_payload(required_inputs=["poses", "summaries", "closures"]))
    case = {
        "engine": "protenix-v2",
        "condition": "holo_receptor_template_given",
        "has_summaries": True,
        "has_closures": True,
        "has_full_data": False,
    }
    assert compatibility(bundle, **case) is None

    why = compatibility(bundle, **{**case, "engine": "boltz-2"})
    assert why is not None
    assert "engine" in why
    assert "boltz-2" in why
    assert "protenix-v2" in why

    why = compatibility(bundle, **{**case, "condition": "unknown"})
    assert why is not None
    assert "condition" in why
    assert "unknown" in why

    why = compatibility(bundle, **{**case, "has_summaries": False, "has_closures": False})
    assert why is not None
    assert "summaries" in why
    assert "closures" in why

    needs_full = Bundle.model_validate(_payload(required_inputs=["poses", "full_data_sample_0"]))
    why = compatibility(needs_full, **case)
    assert why is not None
    assert "full_data_sample_0" in why

    any_condition = Bundle.model_validate(_payload(conditions=["*"]))
    assert compatibility(any_condition, **{**case, "condition": "unknown"}) is None
    # The engine is checked first: an unsupported engine is the reason even if inputs lack too.
    why = compatibility(bundle, **{**case, "engine": "boltz-2", "has_summaries": False})
    assert why is not None
    assert "engine" in why
    assert "summaries" not in why


# --------------------------------------------------------------------------- choose_bundle


def test_choose_bundle_default_is_the_only_compatible_bundle() -> None:
    assert choose_bundle(None, []) is None
    assert choose_bundle(None, [_ref("aaa", compatible=False)]) is None
    refs = [
        _ref("aaa", compatible=False),
        _ref("bbb", compatible=True),
        _ref("ccc", compatible=False),
    ]
    assert choose_bundle(None, refs) == "bbb"


def test_choose_bundle_with_several_compatible_prefers_the_most_released_kind() -> None:
    # Implemented rule (bundle.py docstring, relied on by core.py, where None means "no
    # bundle covers this case"): frozen_release > provisional_dev > baseline_b2_dev >
    # synthetic_fixture. ARCHITECTURE.md section 3.4 says "exactly one compatible bundle";
    # the disagreement is reported, the implemented rule is what is pinned here.
    refs = [
        _ref("fixture", compatible=True, kind="synthetic_fixture"),
        _ref("b2", compatible=True, kind="baseline_b2_dev"),
        _ref("release", compatible=False, kind="frozen_release"),
        _ref("dev", compatible=True, kind="provisional_dev"),
    ]
    assert choose_bundle(None, refs) == "dev"
    assert choose_bundle(None, refs[:2]) == "b2"
    # The choice does not depend on the order in which the bundles were found.
    same_kind = [_ref("zzz", compatible=True), _ref("mmm", compatible=True)]
    assert choose_bundle(None, same_kind) == choose_bundle(None, same_kind[::-1])
    assert choose_bundle(None, refs) == choose_bundle(None, refs[::-1])


def test_choose_bundle_same_kind_tie_is_by_id() -> None:
    """Rule 2 of ``choose_bundle``: within the winning kind, the smallest id as text.

    The sort key is ``(position of the kind in KIND_ORDER, bundle_id)``. Bundle ids are
    unique in ``refs`` (``list_bundles`` keeps one bundle per id), so the key is a strict
    total order, its minimum is unique, and the result cannot depend on the input order.

    By hand, comparing character by character: "rpc-b2-v1" is a prefix of "rpc-b2-v10",
    so it is smaller; "rpc-b2-v10" < "rpc-b2-v2" because "1" < "2" at the ninth character.
    Order: v1 < v10 < v2. So the default is v1, the oldest, and without v1 it is v10 and
    not v2: the rule is "deterministic", not "newest", which is why the caller must name
    the alternatives (``same_kind_alternatives``).
    """
    assert sorted(["rpc-b2-v2", "rpc-b2-v10", "rpc-b2-v1"]) == [
        "rpc-b2-v1",
        "rpc-b2-v10",
        "rpc-b2-v2",
    ]
    refs = [
        _ref("rpc-b2-v2", compatible=True, kind="frozen_release"),
        _ref("rpc-b2-v10", compatible=True, kind="frozen_release"),
        _ref("rpc-b2-v1", compatible=True, kind="frozen_release"),
        _ref("aaa-dev", compatible=True, kind="provisional_dev"),  # smaller id, lower kind
        _ref("rpc-b2-v0", compatible=False, kind="frozen_release"),  # smallest id, cannot score
    ]
    orders = [refs, refs[::-1], refs[2:] + refs[:2], sorted(refs, key=lambda r: r.bundle_id)]
    for order in orders:
        assert choose_bundle(None, order) == "rpc-b2-v1"
        assert same_kind_alternatives(order, "rpc-b2-v1") == ["rpc-b2-v10", "rpc-b2-v2"]
    without_v1 = [r for r in refs if r.bundle_id != "rpc-b2-v1"]
    assert choose_bundle(None, without_v1) == "rpc-b2-v10"
    assert same_kind_alternatives(without_v1, "rpc-b2-v10") == ["rpc-b2-v2"]

    # The kind decides before the id does: rule 1 is not a tie, so nothing is "passed over".
    assert KIND_ORDER == (
        "frozen_release",
        "provisional_dev",
        "baseline_b2_dev",
        "synthetic_fixture",
    )
    only_dev = [r for r in refs if r.bundle_kind != "frozen_release" or not r.compatible]
    assert choose_bundle(None, only_dev) == "aaa-dev"
    assert same_kind_alternatives(only_dev, "aaa-dev") == []


def test_same_kind_alternatives_lists_only_selectable_bundles_of_that_kind() -> None:
    refs = [
        _ref("b2-b", compatible=True),
        _ref("b2-a", compatible=True),
        _ref("b2-c", compatible=False),  # same kind, but cannot score this case
        _ref("fixture", compatible=True, kind="synthetic_fixture"),
    ]
    assert choose_bundle(None, refs) == "b2-a"
    assert same_kind_alternatives(refs, "b2-a") == ["b2-b"]
    # Also for a bundle the caller selected by id: the relation is symmetric.
    assert same_kind_alternatives(refs, choose_bundle("b2-b", refs)) == ["b2-a"]
    assert same_kind_alternatives(refs, "fixture") == []  # the only one of its kind
    # No bundle chosen (evidence-only run), or an id that is not in the list: nothing to say.
    assert same_kind_alternatives(refs, None) == []
    assert same_kind_alternatives(refs, "not-installed") == []
    assert same_kind_alternatives([], None) == []
    assert same_kind_alternatives(refs, choose_bundle(None, [])) == []
    # A single compatible bundle never produces a notice.
    assert same_kind_alternatives(refs[:1], "b2-b") == []


def test_choose_bundle_with_an_explicit_id() -> None:
    refs = [_ref("aaa", compatible=False), _ref("bbb", compatible=True)]
    assert choose_bundle("bbb", refs) == "bbb"

    with pytest.raises(RingpepCertError) as caught:
        choose_bundle("nope", refs)
    assert caught.value.item.code == "bundle_missing"
    assert "aaa" in caught.value.item.hint
    assert "bbb" in caught.value.item.hint

    with pytest.raises(RingpepCertError) as caught:
        choose_bundle("aaa", refs)
    assert caught.value.item.code == "incompatible_bundle"
    assert "not for this engine" in caught.value.item.message
    assert caught.value.item.hint


# --------------------------------------------------------------------------- listing


def test_list_bundles_skips_broken_files_and_the_first_folder_wins(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second folder"
    _write(first, _payload())
    _write(first, "{broken", name="broken.bundle.json")
    _write(first, _payload(bundle_id="not-a-bundle"), name="not-a-bundle.json")  # wrong suffix
    _write(second, _payload(notice="shadow copy"))  # same id as in the first folder
    _write(second, _payload(bundle_id="unit-fixture", engines=["synthetic-fixture"]))
    settings = _settings(tmp_path, first, tmp_path / "absent", second)

    found = list_bundles(settings)
    assert [(b.bundle_id, path.parent.name) for b, _digest, path in found] == [
        ("unit-b2", "first"),
        ("unit-fixture", "second folder"),
    ]
    assert found[0][0].notice != "shadow copy"
    assert found[0][1] == load_bundle(first / "unit-b2.bundle.json")[1]

    refs = bundle_refs(
        settings,
        engine="protenix-v2",
        condition="holo_receptor_template_given",
        has_summaries=True,
        has_closures=False,
        has_full_data=False,
    )
    assert [(r.bundle_id, r.compatible) for r in refs] == [
        ("unit-b2", True),
        ("unit-fixture", False),
    ]
    assert refs[0].why_not is None
    assert refs[1].why_not
    assert (refs[0].bundle_kind, refs[0].label_basis, refs[0].notice) == (
        "baseline_b2_dev",
        "provisional",
        "Unit-test bundle. Not for interpretation.",
    )
    assert choose_bundle(None, refs) == "unit-b2"

    bundle, digest = get_bundle(settings, "unit-fixture")
    assert bundle.engines == ["synthetic-fixture"]
    assert len(digest) == 64
    # A file for this id exists but was refused: that is "damaged", not "not installed".
    with pytest.raises(RingpepCertError) as caught:
        get_bundle(settings, "broken")
    assert caught.value.item.code == "bundle_invalid"
    assert caught.value.item.path == str(first / "broken.bundle.json")
    assert caught.value.item.hint
    assert [path.name for path, _item in rejected_bundles(settings)] == ["broken.bundle.json"]
    # No file for this id in any folder: only then "not installed".
    with pytest.raises(RingpepCertError) as caught:
        get_bundle(settings, "never-there")
    assert caught.value.item.code == "bundle_missing"
    assert "unit-b2" in caught.value.item.hint
    assert "unit-fixture" in caught.value.item.hint

    assert list_bundles(_settings(tmp_path)) == []
    assert rejected_bundles(_settings(tmp_path)) == []
    assert (
        choose_bundle(
            None,
            bundle_refs(
                _settings(tmp_path),
                engine="x",
                condition="y",
                has_summaries=False,
                has_closures=False,
                has_full_data=False,
            ),
        )
        is None
    )


# --------------------------------------------------------------------------- refused files


def _tampered_folder(folder: Path) -> Path:
    """A released folder (bundle + matching ``SHA256SUMS``) whose bundle was edited afterwards."""
    path = _write(folder, _payload())
    (folder / SUMS_NAME).write_text(_sums_line(path), encoding="utf-8", newline="\n")
    assert load_bundle(path)[1] == _lf_digest(path)  # as released: accepted
    edited = _payload()
    edited["members"][0]["calibrator"]["y"] = [0.05, 0.91]
    return _write(folder, edited)


def test_rejected_bundle_is_reported_by_id(tmp_path: Path) -> None:
    """A refused bundle is not listed, but it is reported, and asked for by id it says why.

    Before: the file vanished (``list_bundles`` dropped it), ``get_bundle`` answered
    ``bundle_missing`` "is not installed ... Installed bundles: none", and the caller told
    the user that the engine was not covered. The code ``bundle_invalid`` and its hint
    ("Reinstall the tool ...") never reached anyone.
    """
    folder = tmp_path / "released"
    path = _tampered_folder(folder)
    settings = _settings(tmp_path, folder)

    assert list_bundles(settings) == []
    rejected = rejected_bundles(settings)
    assert [(p, item.code) for p, item in rejected] == [(path, "bundle_invalid")]
    item = rejected[0][1]
    assert isinstance(item, ErrorItem)
    assert "SHA-256" in item.message
    assert "unit-b2.bundle.json" in item.message
    assert item.hint
    assert item.path == str(path)

    # By id: the stored refusal, unchanged, instead of "not installed".
    with pytest.raises(RingpepCertError) as caught:
        get_bundle(settings, "unit-b2")
    assert caught.value.item == item

    # Another id: really not installed; the hint still says that a file was refused, so
    # "Installed bundles: none" cannot be read as "nothing is there".
    with pytest.raises(RingpepCertError) as caught:
        get_bundle(settings, "other-id")
    assert caught.value.item.code == "bundle_missing"
    assert "unit-b2.bundle.json" in caught.value.item.hint

    # The refused file is matched by file name, since its content cannot be trusted to
    # state an id: a file whose name and bundle_id disagree is reported under its name.
    renamed = _write(tmp_path / "renamed", _payload(), name="other-id.bundle.json")
    settings = _settings(tmp_path, folder, renamed.parent)
    with pytest.raises(RingpepCertError) as caught:
        get_bundle(settings, "other-id")
    assert caught.value.item.code == "bundle_invalid"
    assert caught.value.item.path == str(renamed)
    assert [p.name for p, _item in rejected_bundles(settings)] == [
        "unit-b2.bundle.json",
        "other-id.bundle.json",
    ]


def test_an_accepted_copy_in_a_later_folder_is_used_and_the_refusal_stays_visible(
    tmp_path: Path,
) -> None:
    # Folder order decides between accepted bundles only. A refused file is not a bundle,
    # so it does not shadow a sound file with the same id further down the list; it is
    # still returned by rejected_bundles, so the caller can warn about it.
    damaged = _tampered_folder(tmp_path / "first")
    sound = _write(tmp_path / "second", _payload(notice="sound copy"))
    settings = _settings(tmp_path, damaged.parent, sound.parent)

    assert [(b.notice, p) for b, _digest, p in list_bundles(settings)] == [("sound copy", sound)]
    bundle, digest = get_bundle(settings, "unit-b2")
    assert (bundle.notice, digest) == ("sound copy", _lf_digest(sound))
    assert [p for p, _item in rejected_bundles(settings)] == [damaged]


def test_list_bundles_survives_undecodable_sums_and_deep_json(tmp_path: Path) -> None:
    """One bad file or one bad ``SHA256SUMS`` costs that folder's files, nothing else.

    Before: a UTF-16 ``SHA256SUMS`` (UnicodeDecodeError) or a bundle file of 200000 nested
    brackets (RecursionError) in an extra folder left ``list_bundles`` as an exception, so
    every validate_case ended in ``internal_error`` although the built-in bundle was fine.
    """
    utf16 = tmp_path / "utf16 sums"
    listed = _write(utf16, _payload(bundle_id="unit-listed"))
    (utf16 / SUMS_NAME).write_bytes(_sums_line(listed).encode("utf-16"))
    deep = tmp_path / "deep"
    _write(deep, "[" * 200_000, name="deep-one" + BUNDLE_SUFFIX)
    _write(deep, _payload(bundle_id="unit-neighbour"))  # same folder as the bad file

    settings = load_settings(
        restrict_paths=False,
        state_dir=str(tmp_path / "state"),
        bundle_dirs=[str(utf16), str(deep)],
        env={},
    )
    assert len(settings.bundle_dirs) == 3  # the packaged folder comes first

    assert [b.bundle_id for b, _digest, _path in list_bundles(settings)] == [
        "b2-dev-protenix-v2-v1",  # Built-in bundles appear in filename order.
        "rp-ring-dev-protenix-v2-s20261205",
        "synthetic-fixture-v1",
        "unit-neighbour",
    ]
    rejected = rejected_bundles(settings)
    assert [(p.name, item.code) for p, item in rejected] == [
        ("unit-listed.bundle.json", "bundle_invalid"),
        ("deep-one.bundle.json", "bundle_invalid"),
    ]
    assert rejected[0][1].path == str(utf16 / SUMS_NAME)  # the file to repair
    assert all(item.hint for _p, item in rejected)

    # The default for the demo engine is unaffected.
    refs = bundle_refs(
        settings,
        engine="synthetic-fixture",
        condition="unknown",
        has_summaries=False,
        has_closures=False,
        has_full_data=False,
    )
    assert choose_bundle(None, refs) == "synthetic-fixture-v1"
    assert get_bundle(settings, "synthetic-fixture-v1")[0].bundle_kind == "synthetic_fixture"
    with pytest.raises(RingpepCertError) as caught:
        get_bundle(settings, "deep-one")
    assert caught.value.item.code == "bundle_invalid"


def test_an_unforeseen_failure_in_one_file_is_isolated_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The promise "one bad file cannot stop the tool" must not depend on having listed
    # every exception type in advance. A failure of an unknown kind is simulated here.
    folder = tmp_path / "bundles"
    _write(folder, _payload())
    odd = _write(folder, _payload(bundle_id="odd-one"))
    real_load = bundle_module.load_bundle

    def flaky(path: Path) -> tuple[Bundle, str]:
        if path == odd:
            raise RuntimeError("disk hiccup")
        return real_load(path)

    monkeypatch.setattr(bundle_module, "load_bundle", flaky)
    settings = _settings(tmp_path, folder)
    assert [b.bundle_id for b, _digest, _path in list_bundles(settings)] == ["unit-b2"]
    ((path, item),) = rejected_bundles(settings)
    assert (path, item.code, item.path) == (odd, "bundle_invalid", str(odd))
    assert "RuntimeError" in item.message
    assert "disk hiccup" in item.message
    assert item.hint
    with pytest.raises(RingpepCertError) as caught:
        get_bundle(settings, "odd-one")
    assert caught.value.item.code == "bundle_invalid"


def test_a_folder_listed_twice_reports_its_refused_file_once(tmp_path: Path) -> None:
    folder = tmp_path / "bundles"
    _write(folder, "{broken", name="broken.bundle.json")
    settings = _settings(tmp_path, folder, folder)
    assert [p.name for p, _item in rejected_bundles(settings)] == ["broken.bundle.json"]
