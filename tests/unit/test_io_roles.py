"""Chain roles and ring closures from declared links. Expected values are worked out by hand."""

from __future__ import annotations

from pathlib import Path

import pytest

from ringpepcert.contracts import AtomRef, ChainInfo, Roles
from ringpepcert.errors import RingpepCertError
from ringpepcert.io import roles as roles_module
from ringpepcert.io.poses import read_pose
from ringpepcert.io.roles import (
    accept_inferred_roles,
    attached_components,
    check_roles,
    closures_from_links,
    infer_roles,
)


def chain(chain_id: str, n_residues: int, kind: str = "polymer") -> ChainInfo:
    return ChainInfo(
        chain_id=chain_id,
        kind=kind,
        n_residues=n_residues,
        n_heavy_atoms=5 * n_residues,
        sequence_preview="",
        role="unassigned",
    )


def link(a: str, b: str) -> tuple[AtomRef, AtomRef]:
    """``link("H.1.N", "H.16.C")``: chain.seq.atom on both ends."""

    def ref(text: str) -> AtomRef:
        chain_id, seq, atom = text.split(".")
        return AtomRef(chain=chain_id, seq=int(seq), atom=atom)

    return ref(a), ref(b)


def kinds_and_pairs(closures: list) -> list[tuple[str, str, str]]:
    return [
        (
            c.kind,
            f"{c.atom_a.chain}.{c.atom_a.seq}.{c.atom_a.atom}",
            f"{c.atom_b.chain}.{c.atom_b.seq}.{c.atom_b.atom}",
        )
        for c in closures
    ]


def test_check_roles_names_missing_chain_and_lists_present_ones() -> None:
    chains = [chain("H", 16), chain("A", 108)]
    check_roles(Roles(peptide_chains=["H"], receptor_chains=["A"]), chains)
    with pytest.raises(RingpepCertError) as excinfo:
        check_roles(
            Roles(peptide_chains=["h"], receptor_chains=["A"]), chains
        )  # ids are case-sensitive
    assert excinfo.value.item.code == "roles_invalid"
    assert "h" in excinfo.value.item.message
    assert "H, A" in (excinfo.value.item.hint or "")


def test_head_to_tail_closure_and_ordinary_bonds_are_ignored() -> None:
    chains = [chain("H", 11), chain("A", 250)]
    roles = Roles(peptide_chains=["H"], receptor_chains=["A"])
    # Peptide bonds listed because of non-standard residues (as in 9UPJ_C), then the closure.
    links = [link(f"H.{i}.C", f"H.{i + 1}.N") for i in range(1, 11)] + [link("H.1.N", "H.11.C")]
    assert kinds_and_pairs(closures_from_links(links, roles, chains)) == [
        ("head_to_tail", "H.1.N", "H.11.C")
    ]
    assert attached_components(links, roles, chains) == []
    assert infer_roles(chains, links) == Roles(
        peptide_chains=["H"], receptor_chains=["A"], source="inferred"
    )
    # Only ordinary bonds: no closure, and no ring chain, so the length rule decides (11 vs 250).
    assert closures_from_links(links[:10], roles, chains) == []
    assert infer_roles(chains, links[:10]) == Roles(
        peptide_chains=["H"], receptor_chains=["A"], source="inferred"
    )


def test_two_residue_ring_direction_of_the_amide_decides() -> None:
    """C(1)-N(2) is the ordinary bond; N(1)-C(2) is a second bond between the same two residues."""
    chains = [chain("H", 2), chain("A", 100)]
    roles = Roles(peptide_chains=["H"], receptor_chains=["A"])
    assert closures_from_links([link("H.1.C", "H.2.N")], roles, chains) == []
    both = [link("H.1.C", "H.2.N"), link("H.2.C", "H.1.N")]
    assert kinds_and_pairs(closures_from_links(both, roles, chains)) == [
        ("head_to_tail", "H.2.C", "H.1.N")
    ]


def test_regression_all_links_are_covale(tmp_path: Path) -> None:
    """Protenix types every bond ``covale``; a disulfide is recognised by its SG-SG atoms."""
    text = """data_ss_sample_0_predicted_by_protenix
loop_
_entity.id
_entity.type
1 polymer
2 polymer
#
_struct_conn.id                   1
_struct_conn.conn_type_id         covale
_struct_conn.pdbx_value_order     sing
_struct_conn.ptnr1_label_asym_id  H
_struct_conn.ptnr2_label_asym_id  H
_struct_conn.ptnr1_label_comp_id  CYS
_struct_conn.ptnr2_label_comp_id  CYS
_struct_conn.ptnr1_label_seq_id   2
_struct_conn.ptnr2_label_seq_id   4
_struct_conn.ptnr1_label_atom_id  SG
_struct_conn.ptnr2_label_atom_id  SG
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
_atom_site.Cartn_x
_atom_site.Cartn_y
_atom_site.Cartn_z
_atom_site.pdbx_PDB_model_num
_atom_site.id
ATOM C CA . GLY H 1 1 0.0 0.0 0.0 1 1
ATOM S SG . CYS H 1 2 3.8 0.0 0.0 1 2
ATOM C CA . GLY H 1 3 7.6 0.0 0.0 1 3
ATOM S SG . CYS H 1 4 3.8 9.0 0.0 1 4
ATOM C CA . GLY H 1 5 7.6 9.0 0.0 1 5
ATOM C CA . ALA A 2 1 20.0 0.0 0.0 1 6
ATOM C CA . ALA A 2 2 23.8 0.0 0.0 1 7
"""
    path = tmp_path / "ss_sample_0.cif"
    path.write_text(text, encoding="utf-8", newline="\n")
    pose = read_pose(path, 0)
    assert len(pose.links) == 1
    chains = [chain("H", 5), chain("A", 2)]
    roles = Roles(peptide_chains=["H"], receptor_chains=["A"])
    # The two sulfur atoms are 9 A apart in this pose: the declaration counts, not the distance.
    assert kinds_and_pairs(closures_from_links(pose.links, roles, chains)) == [
        ("disulfide", "H.2.SG", "H.4.SG")
    ]


def test_regression_cap_is_not_a_closure() -> None:
    """7ZRR_B layout: three cysteines on one linker residue (rings) and an NH2 cap (no ring)."""
    chains = [
        chain("H", 16),
        chain("A", 284),
        chain("B", 1, "non_polymer"),
        chain("C", 1, "non_polymer"),
    ]
    roles = Roles(peptide_chains=["H"], receptor_chains=["A"])
    cap = link("H.16.C", "B.1.N")
    links = [
        link("H.1.SG", "C.1.C9"),
        link("H.8.SG", "C.1.C7"),
        link("H.15.SG", "C.1.C8"),
        cap,
        cap,
    ]
    assert kinds_and_pairs(closures_from_links(links, roles, chains)) == [
        ("linker", "H.1.SG", "C.1.C9"),
        ("linker", "H.8.SG", "C.1.C7"),
        ("linker", "H.15.SG", "C.1.C8"),
    ]  # the cap is a bridge of the residue graph, also when its record is repeated
    assert attached_components(links, roles, chains) == ["B", "C"]
    # A single linker bond is a bridge too: one attachment does not close a ring.
    assert closures_from_links(links[:1], roles, chains) == []
    inferred = infer_roles(chains, links)
    assert inferred == Roles(peptide_chains=["H"], receptor_chains=["A"], source="inferred")
    # With the linker declared as a peptide chain it is no longer reported as merely attached.
    with_linker = Roles(peptide_chains=["H", "C"], receptor_chains=["A"])
    assert attached_components(links, with_linker, chains) == ["B"]
    assert len(closures_from_links(links, with_linker, chains)) == 3


def test_regression_split_peptide_chains(monkeypatch: pytest.MonkeyPatch) -> None:
    """10SB_D layout: the ring runs H - C - I - D - back to H, through two non-polymer chains."""
    chains = [
        chain("H", 2),
        chain("I", 4),
        chain("A", 120),
        chain("C", 1, "non_polymer"),
        chain("D", 1, "non_polymer"),
        chain("E", 1, "non_polymer"),  # free ligand: no link
    ]
    links = [
        link("H.2.C", "C.1.N"),
        link("C.1.C", "I.1.N"),
        link("I.4.C", "D.1.N"),
        link("D.1.C", "H.1.N"),
    ]
    inferred = infer_roles(chains, links)
    assert inferred == Roles(peptide_chains=["H", "I"], receptor_chains=["A"], source="inferred")
    assert attached_components(links, inferred, chains) == ["C", "D"]
    closures = closures_from_links(links, inferred, chains)
    assert [c.kind for c in closures] == ["linker"] * 4  # every bond lies on the one ring
    # Opening the ring anywhere turns the remaining three bonds into bridges.
    assert closures_from_links(links[:3], inferred, chains) == []

    monkeypatch.setattr(roles_module, "INCLUDE_ATTACHED_COMPONENTS", True)
    assert infer_roles(chains, links).peptide_chains == ["H", "I", "C", "D"]


def test_infer_roles_returns_none_when_ambiguous() -> None:
    # Two equal chains, no links: no single shortest chain.
    assert infer_roles([chain("A", 30), chain("B", 30)], []) is None
    assert infer_roles([chain("A", 10), chain("B", 10), chain("C", 300)], []) is None
    # One polymer chain only, or none: there is nothing to split.
    assert infer_roles([chain("A", 10), chain("L", 1, "non_polymer")], []) is None
    # Two separate ring systems (cyclic peptide + a receptor with its own disulfide).
    two_rings = [link("H.1.N", "H.8.C"), link("A.5.SG", "A.40.SG")]
    assert infer_roles([chain("H", 8), chain("A", 200)], two_rings) is None
    # Peptide covalently bound to its only receptor chain: no receptor candidate is left.
    bound = [link("H.1.N", "H.8.C"), link("H.3.SG", "A.40.SG")]
    assert infer_roles([chain("H", 8), chain("A", 200)], bound) is None
    # The only ring chain is far too long to be the peptide (glycosylated receptor, linear peptide).
    glycan = [link("A.20.ND2", "G.1.C1")]
    assert (
        infer_roles([chain("H", 8), chain("A", 200), chain("G", 1, "non_polymer")], glycan) is None
    )


def test_accept_inferred_roles_boundaries() -> None:
    # MAX_PEPTIDE_RESIDUES = 60 is inclusive.
    assert accept_inferred_roles(60, [500], from_links=True) is True
    assert accept_inferred_roles(61, [500], from_links=True) is False
    # Links need no 2x margin, but the linked group may not be longer than any chain it
    # would call receptor (equal length is accepted; the shortest receptor sets the bound).
    assert accept_inferred_roles(20, [25], from_links=True) is True
    assert accept_inferred_roles(20, [20], from_links=True) is True
    assert accept_inferred_roles(21, [20], from_links=True) is False
    assert accept_inferred_roles(50, [12], from_links=True) is False
    assert accept_inferred_roles(20, [300, 19], from_links=True) is False
    assert accept_inferred_roles(20, [300, 20], from_links=True) is True
    # The length rule needs every receptor >= 2.0 x peptide.
    assert accept_inferred_roles(20, [40, 300], from_links=False) is True
    assert accept_inferred_roles(20, [39, 300], from_links=False) is False
    # Degenerate input is refused.
    assert accept_inferred_roles(0, [100], from_links=True) is False
    assert accept_inferred_roles(10, [], from_links=True) is False
    # Seen through infer_roles: 10 vs 20 is accepted, 10 vs 19 is not.
    assert infer_roles([chain("P", 10), chain("R", 20)], []) is not None
    assert infer_roles([chain("P", 10), chain("R", 19)], []) is None


def test_regression_linked_receptor_is_not_taken_as_the_peptide() -> None:
    """A link marks the chain that carries it, which is not always the cyclic peptide.

    Peptide P (12 residues) declares no link; receptor R (50 residues) declares one.
    Rule 1 proposes R as the peptide; the linked group (50) is longer than the chain it
    would call receptor (12), so the split is refused and the user is asked. The mirror
    case, the ring on P, is accepted as before (12 <= 50).
    """
    chains = [chain("P", 12), chain("R", 50)]
    # The receptor's own disulfide: a ring, but not the peptide's.
    assert infer_roles(chains, [link("R.5.SG", "R.30.SG")]) is None
    # The receptor bonded to a one-residue ligand: not even a ring.
    with_ligand = [*chains, chain("L", 1, "non_polymer")]
    assert infer_roles(with_ligand, [link("R.7.SG", "L.1.C1")]) is None
    # Without the link the length rule decides, and it is P (50 >= 2 x 12).
    assert infer_roles(chains, []) == Roles(
        peptide_chains=["P"], receptor_chains=["R"], source="inferred"
    )
    # The intended case is unchanged: the ring is on the short chain.
    assert infer_roles(chains, [link("P.1.N", "P.12.C")]) == Roles(
        peptide_chains=["P"], receptor_chains=["R"], source="inferred"
    )
    # Boundary of the link rule, seen through infer_roles: equal length is accepted.
    ring = [link("P.2.SG", "P.9.SG")]
    assert infer_roles([chain("P", 20), chain("R", 20)], ring) is not None
    assert infer_roles([chain("P", 21), chain("R", 20)], ring) is None
    # Several receptor chains: the shortest one sets the bound.
    assert infer_roles([chain("P", 20), chain("R", 300), chain("S", 19)], ring) is None
    assert infer_roles([chain("P", 20), chain("R", 300), chain("S", 20)], ring) is not None


def at(chain_id: str, seq: int, atom: str, ins: str | None = None) -> AtomRef:
    return AtomRef(chain=chain_id, seq=seq, atom=atom, ins=ins)


def test_regression_residues_are_told_apart_by_insertion_code() -> None:
    """5 and 5A are two residues: a bond between them is a link, not "inside one residue".

    Chain H (author-numbered, 8 residues incl. 5A) and receptor A. Expected by hand:

    * SG(5)-SG(5A): two different residues that are backbone neighbours, so the link is
      parallel to the backbone edge between them -> a closure (disulfide). With residues
      compared by number only, both ends are "residue 5" and the link is dropped.
    * C(5)-N(5A) is the peptide bond between those neighbours -> ordinary, ignored.
      N(5)-C(5A), the reverse direction, is not ordinary -> a closure, kind ``other``.
    * the same atom pair on 5 and on 5A are two links: SG(1)-SG(5) and SG(1)-SG(5A) are
      both kept and both lie on a cycle with the backbone.
    * ``ins=None`` and ``ins=""`` mean the same residue: a repeated record written both
      ways counts once.
    """
    chains = [chain("H", 8), chain("A", 100)]
    roles = Roles(peptide_chains=["H"], receptor_chains=["A"])

    disulfide = [(at("H", 5, "SG"), at("H", 5, "SG", "A"))]
    found = closures_from_links(disulfide, roles, chains)
    assert [(c.kind, c.atom_a.ins, c.atom_b.ins) for c in found] == [("disulfide", None, "A")]

    assert closures_from_links([(at("H", 5, "C"), at("H", 5, "N", "A"))], roles, chains) == []
    reverse = closures_from_links([(at("H", 5, "N"), at("H", 5, "C", "A"))], roles, chains)
    assert [c.kind for c in reverse] == ["other"]

    two = [(at("H", 1, "SG"), at("H", 5, "SG")), (at("H", 1, "SG"), at("H", 5, "SG", "A"))]
    assert [c.atom_b.ins for c in closures_from_links(two, roles, chains)] == [None, "A"]

    repeated = [(at("H", 1, "SG"), at("H", 5, "SG")), (at("H", 5, "SG", ""), at("H", 1, "SG"))]
    assert len(closures_from_links(repeated, roles, chains)) == 1

    # A link inside one residue is still dropped, with or without a code.
    assert (
        closures_from_links([(at("H", 5, "SG", "A"), at("H", 5, "CB", "A"))], roles, chains) == []
    )
    # Roles: a bond between 5 and 5A makes H a ring chain, as any non-ordinary link does.
    assert infer_roles(chains, disulfide) == Roles(
        peptide_chains=["H"], receptor_chains=["A"], source="inferred"
    )
