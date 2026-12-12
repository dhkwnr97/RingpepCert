"""Asymmetric-unit correspondence with the historical label and chain tie rules."""

from __future__ import annotations

import collections
from pathlib import Path

import gemmi

from ..names import N_POSES
from .splits import CaseKey, SplitTable, SplitViolation, case_id, prediction_dir, require_dev


def read_ref(entries: Path, key: CaseKey, table: SplitTable):
    pdb = require_dev(key, table).pdb
    if any(r.pdb == pdb and r.split != "DEV" for r in table.values()):
        raise SplitViolation("Reference entry spans multiple splits")
    st = gemmi.read_structure(str(entries / f"{pdb}.cif.gz"))
    st.setup_entities()
    return st


def pose_files(root: Path, key: CaseKey, table: SplitTable):
    folder = prediction_dir(root, key, table)
    prefix = f"{case_id(key)}_seq_Protenix"
    return (
        [folder / f"{prefix}_sample_{i}.cif" for i in range(N_POSES)],
        [folder / f"{prefix}_summary_confidence_sample_{i}.json" for i in range(N_POSES)],
        folder / f"{prefix}_full_data_sample_0.json",
    )


def index_ref(st):
    by_key, by_label = {}, {}
    for ch in st[0]:
        for r in ch:
            sc = r.subchain
            by_key[(sc, r.seqid.num, (r.seqid.icode or "").strip())] = r
            if r.label_seq is not None:
                by_label[(sc, int(r.label_seq))] = r
    return by_key, by_label


def index_pose(path):
    st = gemmi.read_structure(str(path))
    st.setup_entities()
    out = {}
    for ch in st[0]:
        out[ch.name] = list(ch)
    return out


def split_list(v):
    if v is None or (isinstance(v, float) and v != v):
        return []
    return [x for x in str(v).replace(";", ",").split(",") if x.strip()]


def build_correspondence(rec, build, by_key, by_label, poses):
    """-> (pairs, codes, ok_structure)

    pairs is a list of (role, reference_residue, model_chain, model_index) with
    role in {"peptide", "receptor"}. model_index indexes the pose chain's
    residue list, so the same index is valid in all five poses.
    """
    mpep = split_list(rec.model_peptide_chains)
    mlig = split_list(rec.model_ligand_chains)
    mrec = split_list(rec.model_receptor_chains)
    segments = build.get("segments") or []
    ligands = build.get("ligands") or []
    targets = build.get("targets") or []

    pairs, codes = [], collections.Counter()
    ok_structure = True
    if len(segments) != len(mpep):
        codes["SEGMENT_CHAIN_COUNT"] += 1
        ok_structure = False
    if len(ligands) != len(mlig):
        codes["LIGAND_CHAIN_COUNT"] += 1
        ok_structure = False
    if len(targets) != len(mrec):
        codes["TARGET_CHAIN_COUNT"] += 1
        ok_structure = False

    # peptide polymer segments
    for si, seg in enumerate(segments):
        if si >= len(mpep):
            break
        mc = mpep[si]
        for j, pos in enumerate(seg["positions"]):
            # reference residue: the peptide label chain carrying this label_seq_id
            cand = [r for r in build.get("residues", []) if r.get("label_seq_id") == pos]
            if not cand:
                codes["REF_POSITION_MISSING"] += 1
                continue
            key = tuple(cand[0]["key"])
            refres = by_key.get((key[0], int(key[1]), (key[2] or "").strip()))
            if refres is None:
                codes["REF_RESIDUE_UNOBSERVED"] += 1
                continue
            pairs.append(("peptide", refres, mc, j))
    # peptide-attached ligands
    for li, lg in enumerate(ligands):
        if li >= len(mlig):
            break
        key = tuple(lg["key"])
        refres = by_key.get((key[0], int(key[1]), (key[2] or "").strip()))
        if refres is None:
            codes["REF_LIGAND_UNOBSERVED"] += 1
            continue
        pairs.append(("peptide", refres, mlig[li], 0))
    # receptor: reference chains come from chain_map.ref_receptor_chains, which
    # are label_asym_id (verified 713/713). build.targets[].chain is the AUTH
    # chain and must not be used here. Model seqid == reference label_seq_id.
    reclabels = split_list(rec.ref_receptor_chains)

    def agreement(lab, mc):
        mres = poses[0].get(mc, [])
        tot = ag = 0
        for mr in mres:
            rr = by_label.get((lab, int(mr.seqid.num)))
            if rr is None:
                continue
            tot += 1
            ag += rr.name == mr.name
        return (ag / tot if tot else 0.0), tot

    used = set()
    for ti, mc in enumerate(mrec):
        best, best_lab = -1.0, None
        for lab in reclabels:
            if lab in used:
                continue
            a, t = agreement(lab, mc)
            if t and a > best:
                best, best_lab = a, lab
        if best_lab is None:
            codes["RECEPTOR_LABEL_UNRESOLVED"] += 1
            ok_structure = False
            continue
        if best < 0.98:
            codes["RECEPTOR_COMPID_AGREEMENT_LOW"] += 1
            ok_structure = False
        if reclabels and ti < len(reclabels) and best_lab != reclabels[ti]:
            codes["RECEPTOR_LABEL_REORDERED"] += 1
        used.add(best_lab)
        for j, mr in enumerate(poses[0].get(mc, [])):
            refres = by_label.get((best_lab, int(mr.seqid.num)))
            if refres is None:
                codes["REF_RECEPTOR_UNOBSERVED"] += 1
                continue
            pairs.append(("receptor", refres, mc, j))

    return pairs, codes, ok_structure
