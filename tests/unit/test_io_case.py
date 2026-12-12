"""Manifests, hashing and loading of a five-pose case."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from ringpepcert.contracts import CaseManifest, Roles
from ringpepcert.errors import RingpepCertError
from ringpepcert.io.case import (
    chain_table,
    input_notes,
    load_case,
    sequence_preview,
    summaries_usable,
)
from ringpepcert.io.hashing import sha256_file, sha256_text
from ringpepcert.io.manifest import load_manifest, load_roles, normalize_reference

_ATOM_SITE = [
    "group_PDB",
    "type_symbol",
    "label_atom_id",
    "label_alt_id",
    "label_comp_id",
    "label_asym_id",
    "label_entity_id",
    "label_seq_id",
    "pdbx_PDB_ins_code",
    "auth_seq_id",
    "auth_comp_id",
    "auth_asym_id",
    "auth_atom_id",
    "B_iso_or_equiv",
    "Cartn_x",
    "Cartn_y",
    "Cartn_z",
    "pdbx_PDB_model_num",
    "id",
    "occupancy",
]

PEPTIDE = ["GLY", "MLE", "ALA"]  # chain H
RECEPTOR = ["ALA"] * 10  # chain A


def pose_text(sample: int) -> str:
    """Two polymer chains (H: 3 residues, A: 10) and a head-to-tail link, Protenix layout."""
    out = [f"data_demo_sample_{sample}_predicted_by_protenix", "#", "_entry.id demo", "#"]
    out += [
        "loop_",
        "_entity.id",
        "_entity.pdbx_description",
        "_entity.type",
        "1 . polymer",
        "2 . polymer",
        "#",
    ]
    conn = {
        "id": "1", "conn_type_id": "covale", "pdbx_value_order": "sing",
        "ptnr1_label_asym_id": "H", "ptnr2_label_asym_id": "H",
        "ptnr1_label_comp_id": "GLY", "ptnr2_label_comp_id": "ALA",
        "ptnr1_label_seq_id": "1", "ptnr2_label_seq_id": "3",
        "ptnr1_label_atom_id": "N", "ptnr2_label_atom_id": "C",
    }  # fmt: skip
    out += [f"_struct_conn.{tag} {value}" for tag, value in conn.items()]
    out += ["#", "loop_", *[f"_atom_site.{tag}" for tag in _ATOM_SITE]]
    serial = 0
    for entity, (chain, comps) in enumerate((("H", PEPTIDE), ("A", RECEPTOR)), 1):
        for seq, comp in enumerate(comps, 1):
            for atom, element in (("N", "N"), ("CA", "C"), ("C", "C"), ("O", "O")):
                serial += 1
                xyz = f"{1.5 * serial + sample:.3f} {0.5 * seq:.3f} {float(entity):.3f}"
                out.append(
                    f"ATOM {element} {atom} . {comp} {chain} {entity} {seq} . {seq} {comp} "
                    f"{chain} {atom} 80.00 {xyz} 1 {serial} 1.0"
                )
    out.append("#")
    return "\n".join(out) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def make_case(
    folder: Path, *, n_poses: int = 5, summaries: bool = True, **extra: object
) -> CaseManifest:
    poses = [f"demo_sample_{k}.cif" for k in range(n_poses)]
    names = [f"demo_summary_confidence_sample_{k}.json" for k in range(n_poses)]
    for k in range(n_poses):
        _write(folder / poses[k], pose_text(k))
        if summaries:
            _write(folder / names[k], json.dumps({"ranking_score": 0.9 - 0.1 * k}))
    return CaseManifest(
        case_id="demo",
        engine="protenix-v2",
        poses=poses,
        summaries=names if summaries else None,
        **extra,
    )


def _code(excinfo: pytest.ExceptionInfo[RingpepCertError]) -> str:
    return excinfo.value.item.code


def test_sha256_helpers(tmp_path: Path) -> None:
    # FIPS 180-2 test vector for "abc".
    abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert sha256_text("abc") == abc
    path = tmp_path / "abc.bin"
    path.write_bytes(b"abc")
    assert sha256_file(path) == abc
    big = tmp_path / "big.bin"
    big.write_bytes(b"\x00\xff" * 1_500_000)  # larger than one read chunk
    assert sha256_file(big) == hashlib.sha256(big.read_bytes()).hexdigest()


def test_load_case_reads_five_poses_and_maps_hashes(tmp_path: Path) -> None:
    folder = tmp_path / "café cases 1"  # non-ASCII characters and a space in the path
    manifest = make_case(folder)
    case = load_case(manifest, folder)

    assert [pose.sample for pose in case.poses] == [0, 1, 2, 3, 4]
    assert case.pose_paths == [folder / name for name in manifest.poses]
    assert [pose.ranking_score for pose in case.poses] == pytest.approx([0.9, 0.8, 0.7, 0.6, 0.5])
    assert case.roles is None
    # The hash map covers poses and summaries, keyed by relative posix path, and nothing else.
    expected = {
        name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
        for name in [*manifest.poses, *(manifest.summaries or [])]
    }
    assert case.input_sha256 == expected
    assert len(set(case.input_sha256.values())) == 10  # every file differs

    table = chain_table(case)
    assert [(c.chain_id, c.kind, c.n_residues, c.n_heavy_atoms, c.role) for c in table] == [
        ("H", "polymer", 3, 12, "unassigned"),
        ("A", "polymer", 10, 40, "unassigned"),
    ]
    assert table[0].sequence_preview == "GLY-MLE-ALA"
    assert table[1].sequence_preview == "ALA-ALA-ALA-ALA-ALA-ALA-ALA-ALA...(+2)"


def test_sequence_preview_boundaries() -> None:
    assert sequence_preview([]) == ""
    assert sequence_preview(["A1C8P"]) == "A1C8P"
    assert sequence_preview(["ALA"] * 8) == "-".join(["ALA"] * 8)  # exactly the limit: no ellipsis
    assert sequence_preview(["ALA"] * 9).endswith("...(+1)")


def test_load_case_pose_count_and_missing_file(tmp_path: Path) -> None:
    four = make_case(tmp_path / "four", n_poses=4)
    with pytest.raises(RingpepCertError) as excinfo:
        load_case(four, tmp_path / "four")
    assert _code(excinfo) == "pose_count"
    assert "found 4" in (excinfo.value.item.hint or "")

    folder = tmp_path / "five"
    manifest = make_case(folder)
    (folder / manifest.poses[2]).unlink()
    with pytest.raises(RingpepCertError) as excinfo:
        load_case(manifest, folder)
    assert _code(excinfo) == "path_not_found"
    assert manifest.poses[2] in excinfo.value.item.message

    twice = manifest.model_copy(update={"poses": [manifest.poses[0]] * 5, "summaries": None})
    with pytest.raises(RingpepCertError) as excinfo:
        load_case(twice, folder)
    assert _code(excinfo) == "manifest_invalid"


def test_roles_file_is_hashed_and_override_wins(tmp_path: Path) -> None:
    folder = tmp_path / "case"
    roles = {"peptide_chains": ["H"], "receptor_chains": ["A"]}
    _write(folder / "meta" / "roles.json", json.dumps(roles))
    _write(folder / "big_full_data.json", "not even JSON: must never be opened")
    manifest = make_case(
        folder, summaries=False, roles="meta\\roles.json", full_data_sample_0="big_full_data.json"
    )

    case = load_case(manifest, folder)
    assert case.roles == Roles(peptide_chains=["H"], receptor_chains=["A"])
    assert case.roles.source == "declared"
    assert set(case.input_sha256) == {*manifest.poses, "meta/roles.json"}  # full_data is not hashed
    assert case.input_sha256["meta/roles.json"] == sha256_file(folder / "meta" / "roles.json")

    override = Roles(peptide_chains=["A"], receptor_chains=["H"], source="arguments")
    again = load_case(manifest, folder, roles_override=override)
    assert again.roles == override
    assert again.input_sha256 == case.input_sha256  # same map with and without the override

    _write(
        folder / "meta" / "roles.json",
        json.dumps({"peptide_chains": ["H"], "receptor_chains": ["H"]}),
    )
    with pytest.raises(RingpepCertError) as excinfo:
        load_roles(manifest, folder)
    assert _code(excinfo) == "roles_invalid"


def test_load_manifest_accepts_bom_and_reports_schema_errors(tmp_path: Path) -> None:
    payload = {"case_id": "demo", "engine": "protenix-v2", "poses": [f"p{k}.cif" for k in range(5)]}
    path = tmp_path / "case.json"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(payload).encode("utf-8"))
    manifest, base_dir = load_manifest(path)
    assert (manifest.case_id, base_dir) == ("demo", tmp_path)
    assert load_roles(manifest, base_dir) is None

    bad = {"case_id": "", "poses": "p0.cif", "unknown_field": 1}
    _write(path, json.dumps(bad))
    with pytest.raises(RingpepCertError) as excinfo:
        load_manifest(path)
    assert _code(excinfo) == "manifest_invalid"
    message = excinfo.value.item.message
    assert (
        "case_id:" in message and "engine:" in message and "(+1 more)" in message
    )  # first 3 of 4 errors

    for text in ("{not json", "[1, 2]"):
        _write(path, text)
        with pytest.raises(RingpepCertError) as excinfo:
            load_manifest(path)
        assert _code(excinfo) == "manifest_invalid"


def test_regression_manifest_reference_must_stay_inside_base_dir(tmp_path: Path) -> None:
    """An absolute path or a ``..`` escape in a manifest must not reach files outside its folder."""
    assert (
        normalize_reference("./sub\\a/../pose.cif", field="poses[0]").as_posix() == "sub/pose.cif"
    )
    for ref in (
        "../outside.cif",
        "sub/../../outside.cif",
        "/etc/passwd",
        "C:\\x\\pose.cif",
        "\\\\host\\share\\p.cif",
        "~/p.cif",
        "",
    ):
        with pytest.raises(RingpepCertError) as excinfo:
            normalize_reference(ref, field="poses[0]")
        assert _code(excinfo) == "manifest_invalid", ref

    folder = tmp_path / "case"
    manifest = make_case(folder)
    _write(tmp_path / "outside.cif", pose_text(0))
    escaped = manifest.model_copy(update={"poses": ["../outside.cif", *manifest.poses[1:]]})
    with pytest.raises(RingpepCertError) as excinfo:
        load_case(escaped, folder)
    assert _code(excinfo) == "manifest_invalid"

    _write(folder / "case.json", escaped.model_dump_json())
    with pytest.raises(RingpepCertError) as excinfo:
        load_manifest(folder / "case.json")
    assert _code(excinfo) == "manifest_invalid"


def test_regression_input_notes_flags_identical_pose_files(tmp_path: Path) -> None:
    """Byte-identical pose files are one pose counted several times; the run is not refused.

    Case 1: files 0, 2 and 4 hold the same bytes, 1 and 3 differ from them and from each
    other -> one note that names exactly those three, in pose order, and says "3 times".
    Case 2: two separate pairs (0 = 1, 2 = 3) -> two notes, in pose order.
    Case 3: five different files -> no note.
    The check is on bytes: the same coordinates under another data block name are not found.
    """
    folder = tmp_path / "triple"
    manifest = make_case(folder, summaries=False)
    for k in (2, 4):
        _write(folder / manifest.poses[k], pose_text(0))
    case = load_case(manifest, folder)  # still loads: a warning, not a refusal
    notes = input_notes(case)
    assert len(notes) == 1
    assert "demo_sample_0.cif, demo_sample_2.cif, demo_sample_4.cif" in notes[0]
    assert "demo_sample_1.cif" not in notes[0] and "demo_sample_3.cif" not in notes[0]
    assert "identical content" in notes[0] and "counted 3 times" in notes[0]
    assert "k of 5" in notes[0]

    folder = tmp_path / "pairs"
    manifest = make_case(folder, summaries=False)
    _write(folder / manifest.poses[1], pose_text(0))
    _write(folder / manifest.poses[3], pose_text(2))
    notes = input_notes(load_case(manifest, folder))
    assert len(notes) == 2
    assert "demo_sample_0.cif, demo_sample_1.cif" in notes[0]
    assert "demo_sample_2.cif, demo_sample_3.cif" in notes[1]

    folder = tmp_path / "distinct"
    manifest = make_case(folder)
    assert input_notes(load_case(manifest, folder)) == []

    # Same coordinates, another block name: different bytes, so not reported (stated limit).
    renamed = pose_text(0).replace("data_demo_sample_0", "data_other_name")
    _write(folder / manifest.poses[1], renamed)
    assert input_notes(load_case(manifest, folder)) == []


def test_regression_input_notes_names_summaries_without_ranking_score(tmp_path: Path) -> None:
    """A listed summary without a finite ``ranking_score`` makes the ranking unusable, and says so.

    One missing score is enough: the top-ranked pose is the one with the highest of five
    scores, and the pose without a score could be that one.
    """
    folder = tmp_path / "case"
    manifest = make_case(folder)
    assert manifest.summaries is not None
    usable = load_case(manifest, folder)
    assert summaries_usable(usable) is True
    assert input_notes(usable) == []

    _write(folder / manifest.summaries[1], json.dumps({"iptm": 0.8}))  # key missing
    _write(folder / manifest.summaries[3], '{"ranking_score": NaN}')  # not a finite number
    case = load_case(manifest, folder)
    assert [pose.ranking_score is None for pose in case.poses] == [False, True, False, True, False]
    assert summaries_usable(case) is False
    notes = input_notes(case)
    assert len(notes) == 1
    assert "ranking_score" in notes[0] and "cannot be ranked" in notes[0]
    assert (
        "demo_summary_confidence_sample_1.json, demo_summary_confidence_sample_3.json" in notes[0]
    )
    assert "sample_0.json" not in notes[0]

    # No summaries listed: not usable for ranking, and nothing to warn about here
    # (discovery already says that ranking scores are not used).
    bare = manifest.model_copy(update={"summaries": None})
    without = load_case(bare, folder)
    assert summaries_usable(without) is False
    assert input_notes(without) == []
