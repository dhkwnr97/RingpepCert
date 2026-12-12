"""S-05. Only re-refinement of reference coordinates after verified v5."""

import argparse
import csv
import json
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from p3_redo_dev import (
    GRID,
    count_tables,
    kappa_from_table,
    load_ccd,
    per_group_tables,
    positions,
    read_structure,
)

from ringpepcert.io.hashing import sha256_file
from ringpepcert.research.dev_inputs import (
    CCD,
    CFG,
    PRETZEL,
    RAW,
    ROOT,
    run_record,
    verified_inputs,
    verify_file,
    write_json,
)
from ringpepcert.research.splits import case_key


def analyze(out, expected):
    start = time.perf_counter()
    freeze = CFG / "FREEZE_v5.sha256"
    verify_file(freeze, expected)
    for line in freeze.read_text().splitlines():
        if line and not line.startswith("#"):
            digest, name = line.split("  ")
            verify_file(ROOT / name, digest)
    table, spec, _ = verified_inputs()
    keys = {k for k, v in table.items() if v.split == "TEST"}
    if not keys or any(r.split != "TEST" and r.pdb in {k[0] for k in keys} for r in table.values()):
        raise ValueError("Reference entry spans multiple splits")
    declarations = {}
    with (PRETZEL / "chain_map.csv").open(encoding="utf-8-sig", newline="") as f:
        for d in csv.DictReader(f):
            key = case_key(d["pdb"], d["chain"])
            if key in keys and d["model"] == "Protenix":
                if key in declarations:
                    raise ValueError("Duplicate declaration")
                declarations[key] = SimpleNamespace(**d)
    if keys != declarations.keys():
        raise ValueError("Incomplete declarations")
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    folder = RAW / "PDB-REDO"
    manifest = folder / "manifest.sha256.csv"
    hashes = pd.read_csv(manifest).set_index("path").sha256.to_dict()
    cases = []
    files = [manifest]
    for key, d in sorted(declarations.items()):
        row = table[key]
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
    df.to_csv(out / "a1d_pdbredo_cases_test.csv", index=False)
    pd.DataFrame(summary).to_csv(out / "a1d_pdbredo_test.csv", index=False)
    run = run_record(start, files, table, spec)
    run.update(
        freeze_v5=expected,
        cases=len(keys),
        groups=len({table[k].group_id for k in keys}),
        scope="S-05 reference-only",
    )
    run["outputs"] = {p.name: sha256_file(p) for p in out.iterdir()}
    write_json(out / "run.json", run)
    print(json.dumps(summary[1]), df.status.value_counts().to_dict())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--freeze-sha256", required=True)
    args = p.parse_args()
    analyze(args.out, args.freeze_sha256)
