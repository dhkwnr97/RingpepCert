"""A1(D) same-entry re-refinement sensitivity. DEV references only."""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ringpepcert.io.hashing import sha256_file
from ringpepcert.research.dev_inputs import (
    CCD,
    CFG,
    RAW,
    dev_declarations,
    run_record,
    verified_inputs,
    verify_file,
    write_json,
)
from ringpepcert.research.label_reproducibility import (
    GRID,
    count_tables,
    kappa_from_table,
    per_group_tables,
    polymer_by_label_seq,
    read_structure,
)
from ringpepcert.research.labels import load_ccd
from ringpepcert.research.reference import split_list
from ringpepcert.research.splits import require_dev


def positions(a, b, chains):
    """Within-entry match using author chain, number, insertion code and CCD.

    REDO can reassign label_asym_id, renumber label_seq_id, or move a
    modified residue into a non-polymer record. Audit all unmatched residues.
    """
    left, right = [], []
    dropped_a = dropped_b = 0
    for chain in split_list(chains):
        auth = {
            ch.name for ch in a[0][0] for r in ch if r.subchain == chain and r.label_seq is not None
        }
        if len(auth) != 1:
            raise ValueError(f"Ambiguous reference chain {chain}")
        author = auth.pop()
        ref = polymer_by_label_seq(a[0], chain)

        def key(r):
            return r.seqid.num, r.seqid.icode, r.name

        by_id = {key(r): r for r in ref.values()}
        if len(by_id) != len(ref):
            raise ValueError(f"Ambiguous reference position {chain}")
        if author not in {ch.name for ch in b[0][0]}:
            candidates = {ch.name for ch in b[0][0] if set(by_id).issubset({key(r) for r in ch})}
            if len(candidates) != 1:
                raise ValueError(f"No unique full author correspondence {author}")
            author = candidates.pop()
            print("Renamed chain", chain, author, flush=True)
        redo = {}
        for ch in b[0][0]:
            if ch.name == author:
                for r in ch:
                    if r.label_seq is None and key(r) not in by_id:
                        continue
                    if key(r) in redo:
                        raise ValueError(f"Duplicate author residue {author} {key(r)}")
                    redo[key(r)] = r
        shared = sorted(by_id.keys() & redo.keys())
        if not shared:
            raise ValueError(f"No common author positions {author}")
        dropped_a += len(by_id) - len(shared)
        dropped_b += len(redo) - len(shared)
        left.extend(by_id[x] for x in shared)
        right.extend(redo[x] for x in shared)
    return (left, right), dropped_a, dropped_b


def analyze(out, expected):
    start = time.perf_counter()
    verify_file(CFG / "FREEZE_v4.sha256", expected)
    table, spec, _ = verified_inputs()
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    folder = RAW / "PDB-REDO"
    manifest = folder / "manifest.sha256.csv"
    hashes = pd.read_csv(manifest).set_index("path").sha256.to_dict()
    cases = []
    files = [manifest]
    for key, d in sorted(dev_declarations(table).items()):
        row = require_dev(key, table)
        for other in table:
            if other[0] == row.pdb:
                require_dev(other, table)
        ref = RAW / "RCSB/entries" / f"{row.pdb}.cif.gz"
        name = f"final_cif/{row.pdb.lower()}_final.cif"
        entry = dict(group_id=row.group_id, eval_pdb=row.pdb, eval_chain=row.chain)
        a = read_structure(ref)
        entry["method"] = dict(a[0].info).get("_exptl.method", "unknown")
        files.append(ref)
        if name not in hashes:
            if (folder / name).exists():
                raise ValueError("Untracked re-refinement")
            cases.append(dict(**entry, status="absent"))
            continue
        verify_file(folder / name, hashes[name])
        files.append(folder / name)
        b = read_structure(folder / name)
        print(row.pdb, flush=True)
        pep, pa, pb = positions(a, b, d.ref_peptide_chains)
        rec, ra, rb = positions(a, b, d.ref_receptor_chains)
        cases.append(
            dict(
                **entry,
                status="matched",
                only_ref_pep=pa,
                only_redo_pep=pb,
                only_ref_rec=ra,
                only_redo_rec=rb,
                **count_tables(pep, rec, ccd),
            )
        )
    df = pd.DataFrame(cases)
    valid = df.loc[df.status == "matched"]
    summary = []
    for c in GRID:
        groups = per_group_tables(valid, c)
        k, agree, p, q = kappa_from_table(np.mean(list(groups.values()), axis=0))
        summary.append(
            dict(
                cutoff=c,
                kappa=k,
                agreement=agree,
                d_over_2=(1 - agree) / 2,
                pos_ref=p,
                pos_redo=q,
                groups=len(groups),
                cases=int((valid.n_common > 0).sum()),
                pdb=valid.loc[valid.n_common > 0, "eval_pdb"].nunique(),
            )
        )
    out.mkdir(exist_ok=False, parents=True)
    df.to_csv(out / "a1d_pdbredo_cases_dev.csv", index=False)
    pd.DataFrame(summary).to_csv(out / "a1d_pdbredo_dev.csv", index=False)
    run = run_record(start, files, table, spec)
    run["outputs"] = {p.name: sha256_file(p) for p in out.iterdir()}
    write_json(out / "run.json", run)
    print(json.dumps(summary[1]), df.status.value_counts().to_dict())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--freeze-sha256", required=True)
    args = p.parse_args()
    analyze(args.out, args.freeze_sha256)
