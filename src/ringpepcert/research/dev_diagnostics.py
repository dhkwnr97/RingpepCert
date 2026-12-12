"""Post-fit diagnostics. No exploratory category enters cross-fitting."""

import json
import time

import numpy as np
import pandas as pd

from ..geometry.agreement import pose_agreement
from ..names import FEATURE_COLUMNS
from ..types import PairTable
from .baselines import pose_dist
from .compare import load_oof
from .dev_audit import BUILDS, mapped_reference
from .dev_fit import model_inputs
from .dev_inputs import CCD, dev_declarations, run_record, verify_file, write_json
from .labels import load_ccd
from .metrics import hierarchical_weights
from .reference import split_list
from .splits import case_key, read_dev_table, require_dev

STANDARD = set(
    [
        "ALA",
        "ARG",
        "ASN",
        "ASP",
        "CYS",
        "GLU",
        "GLN",
        "GLY",
        "HIS",
        "ILE",
        "LEU",
        "LYS",
        "MET",
        "PHE",
        "PRO",
        "SER",
        "THR",
        "TRP",
        "TYR",
        "VAL",
    ]
)


def pair_table(df, spec):
    return PairTable(
        peptide_ids=df.peptide_residue_id.tolist(),
        receptor_ids=df.receptor_residue_id.tolist(),
        distances=df[[f"d_pose{i}" for i in range(spec["n_poses"])]].to_numpy(float),
        k_label=df.k_label.to_numpy(),
        k8=df.k8.to_numpy(),
        features={k: df[k].to_numpy(float) for k in FEATURE_COLUMNS},
        status=df.status.tolist(),
        reason_codes=[[] for _ in range(len(df))],
        c_star_A=spec["c_star_A"],
        candidate_radius_A=spec["candidate_radius_A"],
        n_poses=spec["n_poses"],
        schema=spec["feature_schema"],
    )


def fitted_rmsd(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 3 or x.shape != y.shape or x.ndim != 2 or x.shape[1] != 3:
        return None
    a, b = x - x.mean(axis=0), y - y.mean(axis=0)
    if min(np.linalg.matrix_rank(a), np.linalg.matrix_rank(b)) < 2:
        return None
    u, _, v = np.linalg.svd(a.T @ b)
    u[:, -1] *= np.sign(np.linalg.det(u @ v))
    return float(np.sqrt(np.mean(np.sum((a @ u @ v - b) ** 2, axis=1))))


def interface_rmsd(pep, rec, pose):
    # Recompute on DEV only, using the frozen correspondence and rank-1 pose.
    d = pose_dist(
        {"p": [r[0] for r in pep], "r": [r[0] for r in rec]},
        [("p", i) for i in range(len(pep))],
        [("r", i) for i in range(len(rec))],
        len(pep),
        len(rec),
        10.0,
    )
    x, y = [], []
    for items, interface in ((pep, np.isfinite(d).any(axis=1)), (rec, np.isfinite(d).any(axis=0))):
        start = len(x)
        for j in np.flatnonzero(interface):
            residue, chain, ordinal = items[j]
            for name in ("N", "CA", "C", "O"):
                atoms = [r.find_atom(name, "*") for r in (residue, pose[chain][ordinal])]
                if all(a is not None for a in atoms):
                    x.append(atoms[0].pos.tolist())
                    y.append(atoms[1].pos.tolist())
        if len(x) == start:
            return None
    return fitted_rmsd(x, y)


def analyze(folder, pred, out, freeze):
    start = time.perf_counter()
    folder, pred = folder.resolve(), pred.resolve()
    df, _, table, spec = model_inputs(folder, freeze)
    df = df.reset_index(drop=True)
    df["case"] = df.case_pdb + "_" + df.case_chain
    run = json.loads((pred / "run.json").read_text())
    for name, digest in run["outputs"].items():
        verify_file(pred / name, digest)
    scores = load_oof(df, pred, table, run, spec)
    cases = []
    features = read_dev_table(folder / "features_DEV.parquet", table)
    declarations = dev_declarations(table)
    manifest = {
        case_key(r["pdb"], r["chain"]): r
        for r in json.loads(BUILDS.read_text(encoding="utf-8"))
        if case_key(r["pdb"], r["chain"]) in declarations
    }
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    for key, f in features.groupby(["case_pdb", "case_chain"]):
        require_dev(key, table)
        j = pose_agreement(pair_table(f, spec)).jaccard_median
        dec = declarations[key]
        info = manifest[key]
        pep, rec, _, poses, *_ = mapped_reference(key, table, dec, info["build"], ccd)
        rank = int(f.rank1_pose.iloc[0])
        rms = interface_rmsd(pep, rec, poses[rank])
        nonstandard = any(
            r.name not in STANDARD for r, c, i in pep if c in split_list(dec.model_peptide_chains)
        )
        cases.append(
            dict(
                case="_".join(key),
                jaccard=j,
                agreement="missing"
                if j is None
                else "low"
                if j < 1 / 3
                else "mid"
                if j < 2 / 3
                else "high",
                cyclization="|".join(sorted(set(info["cyclization_methods"]))) or "unknown",
                nonstandard=nonstandard,
                rank1_irmsd=rms,
                docking="missing" if rms is None else "under_4" if rms < 4 else "at_least_4",
            )
        )
    meta = pd.DataFrame(cases)
    rows = []
    for col in ("agreement", "cyclization", "nonstandard", "docking"):
        for category, part in meta.groupby(col):
            mask = df.case.isin(part.case).to_numpy()
            sub = df.loc[mask]
            if not len(sub):
                continue
            w = hierarchical_weights(sub)
            result = {
                k: float((((scores[k][:, mask] - sub.y.to_numpy()) ** 2) @ w).mean())
                for k in ("RING", "GEN", "B2")
            }
            rows.append(
                dict(
                    factor=col,
                    category=category,
                    n_groups=sub.group_id.nunique(),
                    n_cases=len(part),
                    n_rows=len(sub),
                    **result,
                )
            )
    out.mkdir(exist_ok=False, parents=True)
    meta.to_csv(out / "case_diagnostics_DEV.csv", index=False)
    pd.DataFrame(rows).to_csv(out / "exploratory_DEV.csv", index=False)
    write_json(
        out / "run.json",
        run_record(start, [BUILDS, pred / "run.json", folder / "run.json"], table, spec),
    )
    print(len(cases), len(rows), meta.docking.value_counts().to_dict())
