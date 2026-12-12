"""Pose reading. Every mmCIF is written by hand in the Protenix column layout."""

from __future__ import annotations

import gzip
from pathlib import Path

import numpy as np
import pytest

from ringpepcert.contracts import AtomRef
from ringpepcert.errors import RingpepCertError
from ringpepcert.io import poses as poses_module
from ringpepcert.io.poses import read_pose, read_ranking_score
from ringpepcert.types import ResidueKey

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
_STRUCT_CONN = [
    "id",
    "conn_type_id",
    "pdbx_value_order",
    "ptnr1_label_asym_id",
    "ptnr2_label_asym_id",
    "ptnr1_label_comp_id",
    "ptnr2_label_comp_id",
    "ptnr1_label_seq_id",
    "ptnr2_label_seq_id",
    "ptnr1_label_atom_id",
    "ptnr2_label_atom_id",
    "pdbx_ptnr1_PDB_ins_code",
    "pdbx_ptnr2_PDB_ins_code",
]

BACKBONE = [("N", "N"), ("CA", "C"), ("C", "C"), ("O", "O")]


def _quoted(name: str) -> str:
    return f'"{name}"' if "'" in name else name


def cif_text(chains: list[tuple], links: list[tuple] = (), *, name: str = "tiny_sample_0") -> str:
    """Tiny mmCIF as Protenix writes it.

    ``chains``: ``(chain_id, entity_type, residues)``; a residue is ``(comp, atoms)`` or
    ``(comp, atoms, seq)``; an atom is ``(name, element)`` or ``(name, element, altloc)``.
    ``links``: ``((chain, comp, seq, atom), (chain, comp, seq, atom))``, all typed ``covale``.
    One link is written as key-value pairs and several as a loop, like the real files.
    """
    out = [f"data_{name}_predicted_by_protenix", "#", f"_entry.id {name}", "#"]
    out += ["loop_", "_entity.id", "_entity.pdbx_description", "_entity.type"]
    out += [f"{i} . {entity_type}" for i, (_, entity_type, _) in enumerate(chains, 1)]
    out.append("#")
    rows = [
        [
            str(i),
            "covale",
            "sing",
            a[0],
            b[0],
            a[1],
            b[1],
            str(a[2]),
            str(b[2]),
            _quoted(a[3]),
            _quoted(b[3]),
            ".",
            ".",
        ]
        for i, (a, b) in enumerate(links, 1)
    ]
    if len(rows) == 1:
        out += [
            f"_struct_conn.{tag:<28} {value}"
            for tag, value in zip(_STRUCT_CONN, rows[0], strict=True)
        ]
        out.append("#")
    elif rows:
        out += ["loop_", *[f"_struct_conn.{tag}" for tag in _STRUCT_CONN]]
        out += [" ".join(row) for row in rows]
        out.append("#")
    out += ["loop_", *[f"_atom_site.{tag}" for tag in _ATOM_SITE]]
    serial = 0
    for entity, (chain_id, entity_type, residues) in enumerate(chains, 1):
        group = "ATOM" if entity_type == "polymer" else "HETATM"
        for position, residue in enumerate(residues, 1):
            comp, atoms = residue[0], residue[1]
            seq = residue[2] if len(residue) > 2 else position
            for atom in atoms:
                serial += 1
                atom_name, element = _quoted(atom[0]), atom[1]
                alt = atom[2] if len(atom) > 2 else "."
                xyz = f"{1.5 * serial:.3f} {0.5 * seq:.3f} {float(entity):.3f}"
                out.append(
                    f"{group} {element} {atom_name} {alt} {comp} {chain_id} {entity} {seq} . "
                    f"{seq} {comp} {chain_id} {atom_name} 80.00 {xyz} 1 {serial} 1.0"
                )
    out.append("#")
    return "\n".join(out) + "\n"


def write_cif(path: Path, chains: list[tuple], links: list[tuple] = (), **kwargs: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(cif_text(chains, links, **kwargs), encoding="utf-8", newline="\n")
    return path


def _code(excinfo: pytest.ExceptionInfo[RingpepCertError]) -> str:
    return excinfo.value.item.code


CYS = [*BACKBONE, ("CB", "C"), ("SG", "S")]
ALA = [*BACKBONE, ("CB", "C")]


def test_read_pose_keeps_heavy_atoms_only_and_reads_key_value_struct_conn(tmp_path: Path) -> None:
    chains = [
        (
            "H",
            "polymer",
            [
                ("CYS", [*CYS, ("H", "H")]),  # hydrogen: dropped
                (
                    "TYX",
                    [*BACKBONE, ("CG'", "C"), ("D1", "D")],
                ),  # quoted name kept, deuterium dropped
                (
                    "CYS",
                    [*CYS[:4], ("CB", "C", "A"), ("CB", "C", "B"), ("SG", "S")],
                ),  # altloc: first only
            ],
        ),
        ("A", "polymer", [("ALA", ALA), ("ALA", ALA)]),
        ("L", "non-polymer", [("CLX", [("CL1", "Cl")])]),
        ("W", "water", [("HOH", [("O", "O")])]),  # water: dropped with its chain
    ]
    link = (("H", "CYS", 1, "SG"), ("H", "CYS", 3, "SG"))
    text = cif_text(chains, [link])
    assert (
        "_struct_conn.ptnr1_label_asym_id" in text and "ptnr1_auth" not in text
    )  # label-only partners
    assert "loop_\n_struct_conn" not in text  # one link -> key-value form, as Protenix writes it
    # A folder name with a space and non-ASCII characters must not matter.
    path = tmp_path / "café poses" / "tiny_sample_0.cif"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8", newline="\n")

    pose = read_pose(path, 3)

    assert pose.sample == 3 and pose.path == path
    assert pose.residues == [
        ResidueKey("H", 1, "", "CYS"),
        ResidueKey("H", 2, "", "TYX"),
        ResidueKey("H", 3, "", "CYS"),
        ResidueKey("A", 1, "", "ALA"),
        ResidueKey("A", 2, "", "ALA"),
        ResidueKey("L", 1, "", "CLX"),
    ]
    assert pose.chain_ids == ["H", "A", "L"]
    assert pose.chain_kinds == {"H": "polymer", "A": "polymer", "L": "non_polymer"}
    assert len(pose.atom_names) == 6 + 5 + 6 + 5 + 5 + 1
    assert "CG'" in pose.atom_names
    assert set(pose.elements) == {"N", "C", "O", "S", "CL"}  # upper-case, no H, no D
    assert pose.atom_names.count("CB") == 4  # one per CYS/ALA: the second altloc is gone
    assert pose.coords.shape == (28, 3) and pose.coords.dtype == np.float64
    assert pose.res_index.dtype == np.int32
    assert pose.res_index.tolist() == [0] * 6 + [1] * 5 + [2] * 6 + [3] * 5 + [4] * 5 + [5]
    assert pose.coords[0].tolist() == [1.5, 0.5, 1.0]  # first atom: serial 1, seq 1, entity 1
    assert pose.ranking_score is None
    assert pose.links == [
        (
            AtomRef(chain="H", seq=1, atom="SG", comp="CYS"),
            AtomRef(chain="H", seq=3, atom="SG", comp="CYS"),
        )
    ]


def test_read_pose_reads_looped_links_and_drops_unresolvable_ones(tmp_path: Path) -> None:
    chains = [
        ("H", "polymer", [("CYS", CYS), ("GLY", BACKBONE)]),
        ("B", "non-polymer", [("NH2", [("N", "N")])]),
    ]
    links = [
        (("H", "GLY", 2, "C"), ("B", "NH2", 1, "N")),
        (("H", "CYS", 1, "SG"), ("Z", "ZBR", 1, "C9")),  # chain Z is not in the file
    ]
    pose = read_pose(write_cif(tmp_path / "p.cif", chains, links), 0)
    assert pose.links == [
        (
            AtomRef(chain="H", seq=2, atom="C", comp="GLY"),
            AtomRef(chain="B", seq=1, atom="N", comp="NH2"),
        )
    ]
    assert read_pose(write_cif(tmp_path / "q.cif", chains), 0).links == []  # no _struct_conn at all


def test_read_pose_unreadable_inputs(tmp_path: Path) -> None:
    cases = {
        "garbage.cif": "this is not mmCIF\n",
        "empty.cif": "",
        "no_atoms.cif": "data_x\n_entry.id x\n",
        "only_hydrogen.cif": cif_text([("H", "polymer", [("GLY", [("H1", "H"), ("H2", "H")])])]),
        # The same residue twice (file order 1, 2, 1); gemmi merges the rows into one residue.
        "duplicate.cif": cif_text(
            [("H", "polymer", [("GLY", BACKBONE, 1), ("ALA", ALA, 2), ("GLY", BACKBONE, 1)])]
        ),
        # Two different components at the same residue number, not next to each other.
        "same_number.cif": cif_text(
            [("H", "polymer", [("GLY", BACKBONE, 1), ("ALA", ALA, 2), ("SER", BACKBONE, 1)])]
        ),
    }
    for name, text in cases.items():
        path = tmp_path / name
        path.write_text(text, encoding="utf-8", newline="\n")
        with pytest.raises(RingpepCertError) as excinfo:
            read_pose(path, 0)
        assert _code(excinfo) == "pose_unreadable", name
        assert name in excinfo.value.item.message
        assert "mmCIF" in (excinfo.value.item.hint or "")
    with pytest.raises(RingpepCertError) as excinfo:
        read_pose(tmp_path / "missing.cif", 0)
    assert _code(excinfo) == "pose_unreadable"


def test_read_ranking_score(tmp_path: Path) -> None:
    def summary(text: str) -> Path:
        path = tmp_path / "s.json"
        path.write_text(text, encoding="utf-8", newline="\n")
        return path

    assert (
        read_ranking_score(summary('{"ranking_score": 0.9428725838661194, "iptm": 0.95}'))
        == 0.9428725838661194
    )
    with_bom = chr(0xFEFF) + '{"ranking_score": 1}'  # byte order mark tolerated, int accepted
    assert read_ranking_score(summary(with_bom)) == 1.0
    # Missing or unusable value -> None, never an error and never a made-up number.
    for text in (
        '{"iptm": 0.9}',
        '{"ranking_score": NaN}',
        '{"ranking_score": "0.9"}',
        '{"ranking_score": true}',
        "[]",
    ):
        assert read_ranking_score(summary(text)) is None, text
    for path in (summary("{not json"), tmp_path / "missing.json"):
        with pytest.raises(RingpepCertError) as excinfo:
            read_ranking_score(path)
        assert _code(excinfo) == "summary_unreadable"


def test_regression_file_without_content_is_reported_in_plain_words(tmp_path: Path) -> None:
    """Empty, blank and comment-only files: the message says so, without a parser internals text."""
    cases = {
        "zero_bytes.cif": ("", "the file is empty"),
        "blank.cif": ("  \n\n\t\n", "the file is empty"),
        "comments.cif": ("# written by a tool\n#\n", "no mmCIF data block"),
    }
    for name, (text, expected) in cases.items():
        path = tmp_path / name
        path.write_text(text, encoding="utf-8", newline="\n")
        with pytest.raises(RingpepCertError) as excinfo:
            read_pose(path, 0)
        assert _code(excinfo) == "pose_unreadable", name
        message = excinfo.value.item.message
        assert name in message and expected in message
        for internal in ("vector", "IndexError", "range_check"):
            assert internal not in message, name


def test_regression_pose_file_size_is_limited_before_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file over the limit is refused by its size; a ``.gz`` also by what it expands to.

    The limit is lowered to 4000 bytes for the test. The pose text is about 1.1 kB, so:
    one copy is under the limit and reads; the same text padded with comment lines to
    over 4000 bytes is refused; the padded text gzipped is far under 4000 bytes on disk
    (comment padding compresses to almost nothing) but expands past the limit, so it is
    refused as well; the unpadded text gzipped reads.
    """
    assert poses_module._MAX_POSE_BYTES == 200 * 1024 * 1024  # 200 MiB by default
    chains = [("H", "polymer", [("GLY", BACKBONE), ("ALA", ALA)])]
    text = cif_text(chains)
    padded = text + "# padding\n" * 600
    assert len(text) < 4000 < len(padded)
    monkeypatch.setattr(poses_module, "_MAX_POSE_BYTES", 4000)

    small = tmp_path / "small.cif"
    small.write_text(text, encoding="utf-8", newline="\n")
    assert len(read_pose(small, 0).residues) == 2

    big = tmp_path / "big.cif"
    big.write_text(padded, encoding="utf-8", newline="\n")
    with pytest.raises(RingpepCertError) as excinfo:
        read_pose(big, 0)
    assert _code(excinfo) == "pose_unreadable"
    assert "too large" in excinfo.value.item.message and "big.cif" in excinfo.value.item.message

    small_gz = tmp_path / "small.cif.gz"
    small_gz.write_bytes(gzip.compress(text.encode("utf-8")))
    assert len(read_pose(small_gz, 0).residues) == 2

    bomb = tmp_path / "bomb.cif.gz"
    bomb.write_bytes(gzip.compress(padded.encode("utf-8")))
    assert bomb.stat().st_size < 4000  # passes the on-disk test, must fail the expanded one
    with pytest.raises(RingpepCertError) as excinfo:
        read_pose(bomb, 0)
    assert _code(excinfo) == "pose_unreadable"
    assert "decompresses to more than" in excinfo.value.item.message

    not_gzip = tmp_path / "plain_text.cif.gz"
    not_gzip.write_text(text, encoding="utf-8", newline="\n")
    with pytest.raises(RingpepCertError) as excinfo:
        read_pose(not_gzip, 0)
    assert _code(excinfo) == "pose_unreadable"


_INSERTION_CODE_CIF = """data_author_numbered
loop_
_entity.id
_entity.type
1 polymer
2 polymer
#
loop_
_struct_conn.id
_struct_conn.conn_type_id
_struct_conn.ptnr1_label_asym_id
_struct_conn.ptnr1_label_comp_id
_struct_conn.ptnr1_auth_asym_id
_struct_conn.ptnr1_auth_seq_id
_struct_conn.pdbx_ptnr1_PDB_ins_code
_struct_conn.ptnr1_label_atom_id
_struct_conn.ptnr2_label_asym_id
_struct_conn.ptnr2_label_comp_id
_struct_conn.ptnr2_auth_asym_id
_struct_conn.ptnr2_auth_seq_id
_struct_conn.pdbx_ptnr2_PDB_ins_code
_struct_conn.ptnr2_label_atom_id
1 covale P CYS P 1 ? SG P CYS P 5 A SG
2 covale P CYS P 1 ? SG P CYS P 5 ? SG
#
loop_
_atom_site.group_PDB
_atom_site.type_symbol
_atom_site.label_atom_id
_atom_site.label_alt_id
_atom_site.label_comp_id
_atom_site.label_asym_id
_atom_site.label_entity_id
_atom_site.label_seq_id
_atom_site.pdbx_PDB_ins_code
_atom_site.auth_seq_id
_atom_site.auth_asym_id
_atom_site.Cartn_x
_atom_site.Cartn_y
_atom_site.Cartn_z
_atom_site.pdbx_PDB_model_num
_atom_site.id
ATOM S SG . CYS P 1 . ? 1 P 0.0 0.0 0.0 1 1
ATOM C CA . GLY P 1 . ? 2 P 3.8 0.0 0.0 1 2
ATOM S SG . CYS P 1 . A 5 P 3.8 9.0 0.0 1 3
ATOM S SG . CYS P 1 . ? 5 P 7.6 0.0 0.0 1 4
ATOM C CA . GLY P 1 . ? 6 P 7.6 9.0 0.0 1 5
ATOM C CA . ALA A 2 . ? 1 A 20.0 0.0 0.0 1 6
ATOM C CA . ALA A 2 . ? 2 A 23.8 0.0 0.0 1 7
"""


def test_regression_link_end_keeps_the_insertion_code(tmp_path: Path) -> None:
    """Residues 5 and 5A of an author-numbered file are different ends of different links.

    The file has no ``label_seq_id``, so the author numbers are used and two CYS residues
    share the number 5 (5A comes first in the file). Link 1 goes to 5A, link 2 to 5.
    Without the code in ``AtomRef`` both links name the same end (chain P, number 5, CYS)
    and cannot be told apart. A residue without a code gives ``ins=None``, the same value
    a roles file written without the field holds.
    """
    path = tmp_path / "author_numbered.cif"
    path.write_text(_INSERTION_CODE_CIF, encoding="utf-8", newline="\n")
    pose = read_pose(path, 0)
    assert [(key.seq, key.ins) for key in pose.residues if key.chain == "P"] == [
        (1, ""),
        (2, ""),
        (5, "A"),
        (5, ""),
        (6, ""),
    ]
    first = AtomRef(chain="P", seq=1, atom="SG", comp="CYS")
    assert first.ins is None
    assert pose.links == [
        (first, AtomRef(chain="P", seq=5, atom="SG", comp="CYS", ins="A")),
        (first, AtomRef(chain="P", seq=5, atom="SG", comp="CYS")),
    ]
    assert pose.links[0][1] != pose.links[1][1]
