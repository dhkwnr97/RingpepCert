"""Recreate each archived DEV shard from its source coordinates, without opening any mixed table."""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..io.hashing import sha256_file
from ..names import C_STAR_A, CANDIDATE_RADIUS_A, N_POSES
from . import baselines as base
from . import reference as ref
from .dev_inputs import (
    CCD,
    PRETZEL,
    RAW,
    ROOT,
    dev_declarations,
    run_record,
    verified_inputs,
    verify_file,
    write_json,
)
from .labels import labels_for, load_ccd
from .splits import case_id, case_key, dev_cases, read_dev_table, require_dev

ARCHIVE = ROOT / "results/20261211_r04_dev_pairs/MANIFEST.json"
BUILDS = PRETZEL / "peptide_manifest.json"
ENTRIES = RAW / "RCSB/entries"


def dev_builds(table):
    allowed = set(dev_cases(table))
    return {
        case_key(row["pdb"], row["chain"]): row["build"]
        for row in json.loads(BUILDS.read_text(encoding="utf-8"))
        if case_key(row["pdb"], row["chain"]) in allowed
    }


def mapped_reference(key, table, declared, build, ccd):
    require_dev(key, table)
    files, summaries, full = ref.pose_files(PRETZEL, key, table)
    structure = ref.read_ref(ENTRIES, key, table)
    poses = [ref.index_pose(path) for path in files]
    pairs, codes, ok = ref.build_correspondence(declared, build, *ref.index_ref(structure), poses)
    if not ok:
        raise ValueError(f"{key}: invalid chain mapping {codes}")
    pep = [p[1:] for p in pairs if p[0] == "peptide"]
    rec = [p[1:] for p in pairs if p[0] == "receptor"]
    if not pep or not rec:
        raise ValueError(f"{key}: empty mapping")
    truth = labels_for([p[0] for p in pep], [p[0] for p in rec], [C_STAR_A], ccd)[C_STAR_A]
    return pep, rec, truth, poses, codes, files, summaries, full


def reproduce_case(key, table, declared, build, ccd, archive, exclusion):
    row = require_dev(key, table)
    case = case_id(key)
    shard = ROOT / archive["shards_folder"] / f"{case}.csv"
    verify_file(shard, archive["dev_shard_sha256"][shard.name])
    saved = read_dev_table(shard, table, pdb_col="pdb", chain_col="chain")
    if not (saved.pdb.eq(key[0]) & saved.chain.eq(key[1]) & saved.split.eq("DEV")).all():
        raise ValueError("Foreign rows in DEV shard")
    pep, rec, y, poses, codes, files, summaries, full = mapped_reference(
        key, table, declared, build, ccd
    )
    pitems = [p[1:] for p in pep]
    ritems = [p[1:] for p in rec]
    chains = ref.split_list(declared.model_peptide_chains)
    mismatch = [
        dict(chain=c, index=j, reference=r.name, model=poses[0][c][j].name)
        for r, c, j in pep
        if c in chains and r.name != poses[0][c][j].name
    ]
    distances = np.stack(
        [base.pose_dist(p, pitems, ritems, *y.shape, CANDIDATE_RADIUS_A) for p in poses]
    )
    positive = y == 1
    cand = (distances <= CANDIDATE_RADIUS_A).any(axis=0)
    i, j = np.where(cand & (y >= 0))
    rank, _ = base.rank1_index(summaries)
    b3 = base.residue_tokens(full, pitems, ritems, *y.shape, poses[0])
    actual = {
        "i_pep": i,
        "j_rec": j,
        "label": y[i, j],
        "rank1_pose": np.full(len(i), rank),
        "b1_score": -np.minimum(distances[rank, i, j], base.B1_CAP),
        "b2_k45": (distances[:, i, j] <= C_STAR_A).sum(axis=0) / N_POSES,
        "b2_k80": (distances[:, i, j] <= CANDIDATE_RADIUS_A).sum(axis=0) / N_POSES,
        "b3_prob": np.full(len(i), np.nan) if b3 is None else b3[i, j],
    }
    differences = {}
    if len(saved) != len(i):
        differences["rows"] = [len(saved), len(i)]
    else:
        for name, value in actual.items():
            if name == "b3_prob" and case == exclusion:
                continue
            if name.startswith("b"):
                value = value.astype(np.float32)
            other = saved[name].to_numpy(dtype=value.dtype)
            bad = ~((value == other) | (np.isnan(value) & np.isnan(other)))
            if bad.any():
                differences[name] = np.flatnonzero(bad).tolist()
    hashes = {
        p.name: sha256_file(p)
        for p in [*files, *summaries, full, ENTRIES / f"{row.pdb}.cif.gz"]
        if p.exists()
    }
    return dict(
        case=case,
        group=row.group_id,
        rows=len(i),
        positives=int(y[i, j].sum()),
        truth=int(positive.sum()),
        recall=float(positive[cand].sum() / positive.sum()) if positive.any() else None,
        mapping_codes=dict(codes),
        multichain=len(chains) > 1,
        component_mismatch=mismatch,
        b3_recovered=b3 is not None,
        b3_excluded=case == exclusion,
        differences=differences,
        sha256=hashes,
        shard_sha256=archive["dev_shard_sha256"][shard.name],
    )


def audit(out: Path):
    start = time.perf_counter()
    table, spec, targets = verified_inputs()
    archive = json.loads(ARCHIVE.read_text(encoding="utf-8"))["inputs"]
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    declarations = dev_declarations(table)
    builds = dev_builds(table)
    out.mkdir(exist_ok=False, parents=True)
    records = []
    for k, key in enumerate(dev_cases(table), 1):
        record = reproduce_case(
            key, table, declarations[key], builds[key], ccd, archive, spec["excluded_gate_case"]
        )
        records.append(record)
        write_json(out / f"{case_id(key)}.json", record)
        if k % 10 == 0 or k == 1:
            print(k, case_id(key), round(time.perf_counter() - start, 2), flush=True)
    errors = [r["case"] for r in records if r["differences"]]
    mismatches = [r["case"] for r in records if r["multichain"] and r["component_mismatch"]]
    stats = pd.DataFrame(records)
    summary = {
        "rows": int(stats.rows.sum()),
        "positives": int(stats.positives.sum()),
        "groups": int(stats.group.nunique()),
        "cases": len(stats),
        "multichain": int(stats.multichain.sum()),
        "recall_median": float(stats.recall.median()),
        "zero_cases": int((stats.recall == 0).sum()),
        "b3_exception": stats.loc[stats.b3_excluded, ["case", "b3_recovered"]].to_dict("records"),
        "shard_differences": errors,
        "multichain_mismatches": mismatches,
    }
    success = (
        not errors
        and not mismatches
        and all(summary[k] == targets["dev"][k] for k in ("rows", "positives", "groups", "cases"))
        and round(summary["recall_median"], 4) == targets["g2"]["quantiles"][2]
        and summary["zero_cases"] == targets["g2"]["zero_cases"]
    )
    write_json(
        out / "run.json",
        {
            **run_record(start, [ARCHIVE, BUILDS, CCD], table, spec),
            "summary": summary,
            "passed": success,
        },
    )
    print(summary)
    if not success:
        raise ValueError("DEV control failed. Inspect per-case records before further analysis.")
