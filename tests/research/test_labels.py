"""Synthetic tests only. No reference coordinate files needed."""

from types import SimpleNamespace

import gemmi
import pytest

from ringpepcert.research.labels import complete, labels_for, load_ccd
from ringpepcert.research.reference import build_correspondence, pose_files, read_ref
from ringpepcert.research.splits import SplitRow, SplitViolation

pytestmark = pytest.mark.research
CCD = {"ALA": ["CA"]}


def residue(x, occ=1.0, alt="", name="CA"):
    res = gemmi.Residue()
    res.name = "ALA"
    atom = gemmi.Atom()
    atom.name = name
    atom.element = gemmi.Element("C")
    atom.pos = gemmi.Position(x, 0, 0)
    atom.occ = occ
    if alt:
        atom.altloc = alt
    res.add_atom(atom)
    return res


@pytest.mark.parametrize(
    ("d", "occ", "expected"), [(4.5, 0.5, 1), (4.5, 0.49, -1), (4.501, 1, 0), (7, 1, 0)]
)
def test_distance_and_occupancy(d, occ, expected):
    """With a single atom on each side, both contact boundaries are inclusive."""
    assert labels_for([residue(0)], [residue(d, occ)], [4.5], CCD)[4.5].item() == expected


def test_disagreement_is_unknown():
    r = residue(2, alt="A")
    r.add_atom(residue(9, alt="B")[0])
    assert labels_for([residue(0)], [r], [4.5], CCD)[4.5].item() == -1


@pytest.mark.regression
def test_missing_and_leaving_atoms():
    """A leaving atom in the expected set would turn a determinate zero into -1."""
    strict = {"ALA": ["CA", "OXT"]}
    assert labels_for([residue(0)], [residue(7)], [4.5], strict)[4.5].item() == -1
    assert labels_for([residue(0)], [residue(2)], [4.5], strict)[4.5].item() == 1
    assert labels_for([residue(0)], [residue(7)], [4.5], CCD)[4.5].item() == 0
    assert complete(residue(0, name="OXT"), CCD)  # historical count comparison


def test_reject_unverified_inputs(tmp_path):
    with pytest.raises(ValueError, match="Cutoffs"):
        labels_for([residue(0)], [residue(8)], [6.01], CCD)
    ccd = tmp_path / "ccd.json"
    ccd.write_text("invalid")
    with pytest.raises(ValueError, match="digest"):
        load_ccd(ccd, "0" * 64)
    table = {
        ("AAAA", "P"): SplitRow("AAAA", "P", "1", "DEV", ""),
        ("AAAA", "B"): SplitRow("AAAA", "B", "2", "TEST", ""),
    }
    with pytest.raises(SplitViolation):
        read_ref(tmp_path, ("AAAA", "P"), table)
    with pytest.raises(SplitViolation):
        pose_files(tmp_path, ("AAAA", "B"), table)


@pytest.mark.regression
def test_author_chain_does_not_replace_label_chain():
    declared = SimpleNamespace(
        model_peptide_chains="P",
        model_ligand_chains="",
        model_receptor_chains="R",
        ref_receptor_chains="L",
    )
    build = {
        "segments": [{"positions": [1]}],
        "residues": [{"label_seq_id": 1, "key": ["P", 1, ""]}],
        "targets": [{"chain": "AUTH"}],
    }
    correct, other = residue(1), residue(2)
    model = residue(2)
    model.seqid = gemmi.SeqId(1, " ")
    pairs, _, ok = build_correspondence(
        declared,
        build,
        {("P", 1, ""): residue(0)},
        {("L", 1): correct, ("AUTH", 1): other},
        [{"R": [model]}],
    )
    assert ok and pairs[-1][1] is correct
