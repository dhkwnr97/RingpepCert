"""Build private DEV refits after paired comparison and publication re-audit."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ringpepcert.contracts import Bundle
from ringpepcert.io.hashing import sha256_file, sha256_text
from ringpepcert.predict.bundle import load_bundle
from ringpepcert.predict.score import score_pairs
from ringpepcert.research.bundle_builder import write_bundle
from ringpepcert.research.crossfit import fit_arm
from ringpepcert.research.dev_diagnostics import pair_table
from ringpepcert.research.dev_fit import model_inputs
from ringpepcert.research.dev_inputs import ROOT, run_record, verify_file, write_json


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def make_bundle(record, spec, training, created, date):
    members = []
    arm = record["arm"]
    if arm == "B2":
        name = "b2-p3-dev-protenix-v2"
    else:
        name = f"rp-{arm.lower()}-dev-protenix-v2-s{training['seed']}"
        training["selected_penalty"] = record["selected"]
    for m in record["models"]:
        if arm == "B2":
            scorer = dict(kind="feature", feature=record["features"][0])
        else:
            scorer = dict(
                kind="logistic", **{k: m[k] for k in ("coef", "intercept", "mean", "scale", "fill")}
            )
        members.append(dict(scorer=scorer, calibrator=m["calibrator"]))
    training.update(
        arm=arm,
        fit_group_counts=[str(len(m["fit_groups"])) for m in record["models"]],
        calibration_group_counts=[str(len(m["cal_groups"])) for m in record["models"]],
        interpretation="OOF estimates the training procedure. The stored calibrators were refitted on DEV. No TEST scores were available at freeze.",
    )
    return Bundle(
        schema_version="ringpepcert.bundle.v2",
        bundle_id=name,
        bundle_kind="baseline_b2_dev" if arm == "B2" else "provisional_dev",
        engines=[spec["engine"]],
        conditions=[spec["condition"]],
        required_inputs=["poses", "summaries"],
        label_basis="provisional",
        label_basis_detail=dict(
            strict_pdb=18,
            strict_kappa=0.7605,
            provisional_pdb=27,
            provisional_kappa=0.7048,
            provisional_additions="7YB8 7YB9 7YBB 7YBC 8Y9V 9IFM 9JPB 9NCN 9S3E",
            citation_recheck_utc=date,
        ),
        notice="PROVISIONAL. DEV refit frozen before TEST. Label agreement at 4.5 Å was 0.7605 for 18 confirmed entries and 0.7048 for 27 including provisional entries. Applies to observable candidate pairs only.",
        c_star_A=spec["c_star_A"],
        feature_schema=spec["feature_schema"],
        features=record["features"],
        training=training,
        created=created,
        members=members,
        policy={k: spec["policy"][k] for k in ("min_poses_required", "withhold_out_of_range")},
    )


def build(args):
    start = time.perf_counter()
    folder, comparison, requery, out = (
        x.resolve() for x in [args.table, args.comparison, args.requery, args.out]
    )
    df, manifest, table, spec = model_inputs(folder, args.freeze_sha256)
    audit = read(requery / "run.json")
    verify_file(requery / "requery.csv", audit["sha256"])
    if audit["review"] or audit["pairs"] != 176 or audit["entries"] != 86:
        raise ValueError("S-11 review required")
    comp = read(comparison / "run.json")
    if comp["spec"] != spec:
        raise ValueError("DEV comparison specification changed")
    for file, digest in comp["outputs"].items():
        verify_file(comparison / file, digest)
    for file, digest in comp["input_sha256"].items():
        verify_file(ROOT / file, digest)
    points = pd.read_csv(comparison / "per_seed_DEV.csv")
    points = points.loc[points.table == "service"].set_index("seed")
    if points.index.tolist() != spec["seeds"]:
        raise ValueError("Incomplete per-seed results")
    files = [
        folder / "run.json",
        folder / "features_DEV.parquet",
        folder / "labels_DEV.parquet",
        comparison / "run.json",
        requery / "run.json",
    ]
    provenance = run_record(start, files, table, spec)
    training = dict(
        n_groups=df.group_id.nunique(),
        n_rows=len(df),
        dev_cases_in_table=len(df.groupby(["case_pdb", "case_chain"])),
        inputs_sha256=sha256_text(json.dumps(provenance["input_sha256"], sort_keys=True)),
        code_sha256=sha256_text(json.dumps(provenance["source_sha256"], sort_keys=True)),
        freeze_v4=args.freeze_sha256,
    )
    pairs = pair_table(df, spec)
    summaries = []
    out.mkdir(parents=True, exist_ok=False)
    jobs = [(k, None) for k in ("B1", "B3", "B2")] + [
        (k, s) for s in spec["seeds"] for k in ("RING", "GEN")
    ]
    for arm, seed in jobs:
        data = df.loc[df.common] if arm == "B3" else df
        allocation = {r.group_id: r.fold for r in manifest if r.scope == "final" and r.seed == seed}
        pred, _, record = fit_arm(data, data, arm, spec, allocation, final=True)
        record["seed"] = seed
        write_json(out / f"{arm}_{seed}.json", record)
        if arm in ("B1", "B3"):
            continue
        metadata = training.copy()
        if seed is not None:
            metadata["seed"] = seed
        metadata["oof_brier"] = float(points.loc[seed or spec["deploy_seed"], arm])
        candidate = make_bundle(record, spec, metadata, args.created, audit["utc"])
        path = write_bundle(candidate, out)
        loaded, digest = load_bundle(path)
        p, flags = score_pairs(pairs, loaded)
        error = float(np.max(np.abs(p - pred.p.to_numpy())))
        if (
            not np.isfinite(error)
            or error > spec["diagnostics"]["max_absolute_probability_error"]
            or not np.array_equal(flags, pred.out_of_range)
        ):
            raise ValueError(f"Research/product mismatch {path.name} {error}")
        summaries.append(
            dict(
                bundle_id=loaded.bundle_id,
                sha256=digest,
                arm=arm,
                seed=seed,
                max_error=error,
                penalty=record["selected"],
                n=len(df),
                clipped=int(flags.sum()),
            )
        )
        print(loaded.bundle_id, error, flush=True)
    pd.DataFrame(summaries).to_csv(out / "parity_DEV.csv", index=False, mode="x")
    provenance.update(
        outputs={p.name: sha256_file(p) for p in out.iterdir()},
        elapsed_s=time.perf_counter() - start,
        peak_rss=run_record(start, [], table, spec)["peak_rss"],
    )
    write_json(out / "run.json", provenance)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("table", "comparison", "requery", "out"):
        p.add_argument("--" + key, type=Path, required=True)
    p.add_argument("--freeze-sha256", required=True)
    p.add_argument("--created", required=True)
    build(p.parse_args())
