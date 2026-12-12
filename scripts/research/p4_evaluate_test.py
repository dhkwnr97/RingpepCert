"""One-shot, locked Protenix-v2 evaluation. No fitting in this command."""

import argparse
import csv
import json
import time
from pathlib import Path
from types import SimpleNamespace

import gemmi
import numpy as np
import pandas as pd

from ringpepcert.contracts import CaseManifest, IsotonicCalibrator, Roles
from ringpepcert.geometry import build_mapped_case, featurize
from ringpepcert.geometry.agreement import pose_agreement
from ringpepcert.io.case import chain_table, load_case
from ringpepcert.io.hashing import sha256_file, sha256_text
from ringpepcert.io.roles import check_roles, closures_from_links
from ringpepcert.names import C_STAR_A, CANDIDATE_RADIUS_A
from ringpepcert.predict.bundle import load_bundle
from ringpepcert.predict.score import calibrate, score_pairs
from ringpepcert.research import reference as ref
from ringpepcert.research.baselines import residue_tokens
from ringpepcert.research.compare import per_group_calibration, summarize, user_metrics
from ringpepcert.research.dev_diagnostics import STANDARD, interface_rmsd, pair_table
from ringpepcert.research.dev_inputs import CCD, PRETZEL, RAW, ROOT, verified_inputs, write_json
from ringpepcert.research.dev_labels import positions
from ringpepcert.research.labels import labels_for, load_ccd
from ringpepcert.research.metrics import hierarchical_weights, reliability_table
from ringpepcert.research.reference import split_list
from ringpepcert.research.splits import case_id, case_key
from ringpepcert.research.test_lock import consume, require_test

BUNDLES = ROOT / "results/20261213_p3_bundles_v2"


def extract(row, declared, build, spec, ccd):
    case = case_id(row.key)
    prefix = case + "_seq_Protenix"
    folder = PRETZEL / "cofold_outputs" / "protenix" / prefix / "seed_101/predictions"
    poses = [folder / f"{prefix}_sample_{i}.cif" for i in range(5)]
    summaries = [folder / f"{prefix}_summary_confidence_sample_{i}.json" for i in range(5)]
    full = folder / f"{prefix}_full_data_sample_0.json"
    roles = Roles(
        peptide_chains=split_list(declared.model_peptide_chains),
        receptor_chains=split_list(declared.model_receptor_chains),
    )
    manifest = CaseManifest(
        case_id=case,
        engine=spec["engine"],
        condition=spec["condition"],
        roles=roles,
        poses=[p.name for p in poses],
        summaries=[p.name for p in summaries],
    )
    hashes = {p.name: sha256_file(p) for p in [*poses, *summaries]}
    digest = sha256_text(json.dumps(hashes, sort_keys=True))
    loaded = load_case(manifest, poses[0].parent, roles_override=roles)
    if loaded.input_sha256 != hashes:
        raise ValueError(f"{case}: file hashes changed during read")
    chains = chain_table(loaded)
    check_roles(roles, chains)
    roles = roles.model_copy(
        update={"closures": closures_from_links(loaded.poses[0].links, roles, chains)}
    )
    mapped = build_mapped_case(loaded.poses, roles)
    pairs = featurize(mapped, roles, c_star_A=C_STAR_A, radius_A=CANDIDATE_RADIUS_A)
    frame = pd.DataFrame(
        dict(
            row_id=[
                f"{case}|{p}|{r}"
                for p, r in zip(pairs.peptide_ids, pairs.receptor_ids, strict=True)
            ],
            case_pdb=row.pdb,
            case_chain=row.chain,
            group_id=row.group_id,
            peptide_residue_id=pairs.peptide_ids,
            receptor_residue_id=pairs.receptor_ids,
            status=pairs.status,
            reason_codes=["|".join(codes) for codes in pairs.reason_codes],
            **{f"d_pose{i}": d for i, d in enumerate(pairs.distances.T)},
            k_label=pairs.k_label,
            k8=pairs.k8,
            rank1_pose=mapped.rank1_pose,
            **pairs.features,
            n_peptide_chains=len(roles.peptide_chains),
            c_star_A=C_STAR_A,
            feature_schema=pairs.schema,
            input_hash=digest,
        )
    )

    path = RAW / "RCSB/entries" / f"{row.pdb}.cif.gz"
    st = gemmi.read_structure(str(path))
    st.setup_entities()
    ps = [ref.index_pose(p) for p in poses]
    corr, codes, ok = ref.build_correspondence(declared, build, *ref.index_ref(st), ps)
    if not ok:
        raise ValueError(f"Correspondence failed {case}")
    pep = [r[1:] for r in corr if r[0] == "peptide"]
    rec = [r[1:] for r in corr if r[0] == "receptor"]
    truth = labels_for([r[0] for r in pep], [r[0] for r in rec], [C_STAR_A], ccd)[C_STAR_A]
    pmap = positions(pep, ps[0], roles.peptide_chains)
    rmap = positions(rec, ps[0], roles.receptor_chains, receptor=True)
    b3 = residue_tokens(full, [p[1:] for p in pep], [r[1:] for r in rec], *truth.shape, ps[0])
    changed = {i for i, (r, c, j) in enumerate(rec) if r.name != ps[0][c][j].name}
    indices = [
        (pmap.get(p), rmap.get(r))
        for p, r in zip(pairs.peptide_ids, pairs.receptor_ids, strict=True)
    ]
    frame["y"] = [
        truth[i, j] if i is not None and j is not None and truth[i, j] >= 0 else np.nan
        for i, j in indices
    ]
    frame["receptor_component_mismatch"] = [j in changed for i, j in indices]
    frame["b3_prob"] = [
        float(np.float32(b3[i, j]))
        if b3 is not None and i is not None and j is not None
        else np.nan
        for i, j in indices
    ]
    frame["case"] = case
    frame["common"] = frame.b3_prob.notna()
    n = int((truth[list(pmap.values())] == 1).sum())
    valid = frame.loc[frame.status.eq("ok") & frame.y.notna()].copy()
    hits = int(valid.y.sum())
    j = pose_agreement(pairs).jaccard_median
    rms = interface_rmsd(pep, rec, ps[mapped.rank1_pose])
    return frame, dict(
        case=case,
        jaccard=j,
        agreement="missing"
        if j is None
        else "low"
        if j < 1 / 3
        else "mid"
        if j < 2 / 3
        else "high",
        nonstandard=any(r.name not in STANDARD for r, c, i in pep if c in roles.peptide_chains),
        cyclization="unknown",
        rank1_irmsd=rms,
        docking="missing" if rms is None else "under_4" if rms < 4 else "at_least_4",
        group_id=row.group_id,
        candidates=len(frame),
        determinate=len(valid),
        unmapped=int(frame.status.ne("ok").sum()),
        unknown=int(frame.y.isna().sum()),
        truth=n,
        positive=hits,
        recall=hits / n if n else None,
        common=int(valid.common.sum()),
        component_changes=int(valid.receptor_component_mismatch.sum()),
        mapping=json.dumps(dict(codes)),
        reference_sha256=sha256_file(path),
        input_digest=digest,
    )


def score(df, spec):
    table = pair_table(df, spec)
    predictions = df[["row_id", "case", "group_id"]].copy()
    scores = {}
    for path in sorted(BUNDLES.glob("*.bundle.json")):
        model, _ = load_bundle(path)
        arm = model.training["arm"]
        p, clip = score_pairs(table, model)
        if not np.isfinite(p).all():
            raise ValueError("Non-finite probability")
        scores.setdefault(arm, []).append(p)
        predictions[model.bundle_id] = p
        predictions[model.bundle_id + "_clipped"] = clip
    for arm in ["B1", "B3"]:
        record = json.loads((BUNDLES / f"{arm}_None.json").read_text())
        cal = IsotonicCalibrator.model_validate(record["models"][0]["calibrator"])
        raw = (
            df.b3_prob.to_numpy()
            if arm == "B3"
            else -np.where(df.rank1_distance_A <= 8, df.rank1_distance_A, 20)
        )
        scores[arm] = [calibrate(raw, cal)[0]]
        predictions[arm] = scores[arm][0]
    if any(len(scores[k]) != len(spec["seeds"]) for k in ("GEN", "RING")):
        raise ValueError("Incomplete seed set")
    return {k: np.stack(v) for k, v in scores.items()}, predictions


def evaluate(df, coverage, spec, out):
    scores, pred = score(df, spec)
    coverage.to_csv(out / "coverage_TEST.csv", index=False)
    meta = coverage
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
    pd.DataFrame(rows).to_csv(out / "exploratory_TEST.csv", index=False)
    pred.to_parquet(out / "predictions_TEST.parquet", index=False)
    results = {}
    groups = []
    seeds = []
    for name, mask in [
        ("service", np.ones(len(df), bool)),
        ("common", df.common.to_numpy()),
        ("without_component_changes", ~df.receptor_component_mismatch.to_numpy()),
    ]:
        selected = {k: v[:, mask] for k, v in scores.items() if k != "B3" or name == "common"}
        summary, s, g = summarize(df.loc[mask], selected, spec, name)
        results[name] = summary
        seeds.append(s)
        groups.append(g)
    pd.concat(seeds).to_csv(out / "per_seed_TEST.csv", index=False)
    pd.concat(groups).to_csv(out / "per_group_TEST.csv", index=False)
    write_json(out / "common_table_TEST.json", results["common"])
    reliability = []
    gaps = []
    metrics = {}
    w = hierarchical_weights(df)
    for arm in ("B2", "RING", "GEN"):
        for i, p in enumerate(scores[arm]):
            seed = spec["seeds"][i] if arm != "B2" else 0
            gaps.append(per_group_calibration(df, p).assign(arm=arm, seed=seed))
            reliability.append(
                reliability_table(p, df.y, bins=10, sample_weight=w).assign(arm=arm, seed=seed)
            )
            m, _ = user_metrics(df, p, coverage, spec["diagnostics"])
            metrics[f"{arm}_{seed}"] = m
    pd.concat(gaps).to_csv(out / "calibration_by_group_TEST.csv", index=False)
    pd.concat(reliability).to_csv(out / "reliability_TEST.csv", index=False)
    write_json(out / "user_metrics_TEST.json", metrics)
    dev = ROOT / "results/20261212_p3_compare"
    reports = []
    for split, case, by_group in [
        (
            "DEV",
            pd.read_csv(dev / "coverage_DEV.csv"),
            pd.read_csv(dev / "per_group_DEV.csv").query("table=='service'"),
        ),
        ("TEST", coverage, groups[0]),
    ]:
        for arm in ("B2", "GEN", "RING"):
            reports.append(
                dict(
                    split=split,
                    arm=arm,
                    mean=by_group[arm].mean(),
                    sd=by_group[arm].std(),
                    median=by_group[arm].median(),
                    median_recall=case.recall.median(),
                    fraction_scored=case.determinate.sum() / case.candidates.sum(),
                )
            )
    pd.DataFrame(reports).to_csv(out / "dev_vs_test_summary.csv", index=False)
    main = results["service"]["contrasts"]["B2-RING"]
    results.update(
        superiority=bool(main["ci95"][0] > 0),
        label_basis="PROVISIONAL",
        confirmed_pdb=18,
        confirmed_kappa=0.7605,
        provisional_pdb=27,
        provisional_kappa=0.7048,
        deploy_seed=spec["deploy_seed"],
        deployed_brier=float(seeds[0].RING.iloc[0]),
        candidates=int(coverage.candidates.sum()),
        determinate=len(df),
        hashes={p.name: sha256_file(p) for p in BUNDLES.glob("*.bundle.json")},
    )
    return results


def main(out):
    start = time.perf_counter()
    table, spec, _ = verified_inputs()
    keys = sorted(k for k, r in table.items() if r.split == "TEST")
    if len(keys) != 142 or any(
        r.split != "TEST" and r.pdb in {k[0] for k in keys} for r in table.values()
    ):
        raise ValueError("Unexpected TEST split")
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    token = consume(ROOT, BUNDLES, out, [case_id(k) for k in keys], Path(__file__))
    approval = json.loads((ROOT / "configs/TEST_OPENING.json").read_text(encoding="utf-8"))
    declarations = {}
    with (PRETZEL / "chain_map.csv").open(encoding="utf-8-sig", newline="") as f:
        for d in csv.DictReader(f):
            key = case_key(d["pdb"], d["chain"])
            if key in keys and d["model"] == "Protenix":
                if key in declarations:
                    raise ValueError("Multiple declarations")
                declarations[key] = SimpleNamespace(**d)
    builds = {
        case_key(d["pdb"], d["chain"]): d
        for d in json.loads((PRETZEL / "peptide_manifest.json").read_text(encoding="utf-8"))
        if case_key(d["pdb"], d["chain"]) in keys
    }
    frames = []
    audits = []
    for key in keys:
        row = require_test(key, table, token)
        frame, audit = extract(row, declarations[key], builds[key]["build"], spec, ccd)
        audit["cyclization"] = (
            "|".join(sorted(set(builds[key]["cyclization_methods"]))) or "unknown"
        )
        frames.append(frame)
        audits.append(audit)
        if len(frames) % 10 == 0:
            print(len(frames), flush=True)
    full = pd.concat(frames, ignore_index=True)
    if full.row_id.duplicated().any():
        raise ValueError("Duplicate row")
    full.to_parquet(out / "pairs_TEST.parquet", index=False)
    df = full.loc[full.y.notna() & full.status.eq("ok")].copy()
    results = evaluate(df, pd.DataFrame(audits), spec, out)
    results["requery_utc"] = json.loads((ROOT / approval["requery"]).read_text())["utc"]
    write_json(out / "metrics_TEST_sourcepaper_seeds20261205-20261214.json", results)
    write_json(
        out / "run.json",
        dict(
            elapsed_s=time.perf_counter() - start,
            approval=approval,
            outputs={p.name: sha256_file(p) for p in out.iterdir()},
        ),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    main(p.parse_args().out.resolve())
