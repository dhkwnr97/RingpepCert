"""OOF execution and provenance. Reuse a completed task only when all digests match."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from ..io.hashing import sha256_file, sha256_text
from .crossfit import fit_arm
from .dev_features import save_frame
from .dev_inputs import CFG, run_record, verified_inputs, verify_file, write_json
from .folds import read_fold_manifest, validate_fold_manifest
from .splits import read_dev_table


def model_inputs(folder, expected_v4):
    verify_file(CFG / "FREEZE_v4.sha256", expected_v4)
    table, spec, _ = verified_inputs()
    run = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    if run["spec"] != spec or run["input_sha256"]["configs/FREEZE_v4.sha256"] != expected_v4:
        raise ValueError("Training table does not match plan")
    x, y = folder / "features_DEV.parquet", folder / "labels_DEV.parquet"
    verify_file(x, json.loads((folder / "features_run.json").read_text())["sha256"])
    verify_file(y, run["summary"]["labels_sha256"])
    a, b = read_dev_table(x, table), read_dev_table(y, table)
    keys = ["row_id", "case_pdb", "case_chain", "group_id", "c_star_A"]
    if not a[keys].equals(b[keys]) or a.row_id.duplicated().any():
        raise ValueError("Inconsistent keys")
    df = a.merge(b, on=keys, validate="1:1")
    if not df.label.isin([-1, 0, 1]).all() or not df.y.equals(
        df.label.astype(float).mask(df.label == -1)
    ):
        raise ValueError("Invalid label mask")
    df = df.loc[df.y.notna() & df.status.eq("ok")].copy()
    rows = read_fold_manifest(CFG / "fold_manifest.csv")
    outer = validate_fold_manifest(
        rows,
        table,
        seeds=spec["seeds"],
        n_outer=spec["n_outer_folds"],
        n_inner=spec["n_inner_folds"],
    )
    df["fold"] = df.group_id.map(outer)
    common = (df.case_pdb + "_" + df.case_chain) != spec["excluded_gate_case"]
    df["common"] = common & df.b3_prob.notna()
    if not df.loc[common, "b3_prob"].notna().all() or set(df.group_id) != set(outer):
        raise ValueError("Unexpected coverage")
    return df, rows, table, spec


def fit_dev(folder: Path, out: Path, expected_v4: str, workers: int):
    start = time.perf_counter()
    folder = folder.resolve()
    df, manifest, table, spec = model_inputs(folder, expected_v4)
    out.mkdir(exist_ok=True, parents=True)
    if (out / "run.json").exists():
        raise FileExistsError(out / "run.json")
    files = [folder / name for name in ("features_DEV.parquet", "labels_DEV.parquet", "run.json")]
    run = run_record(start, files, table, spec)
    package = {
        k: v
        for k, v in run["source_sha256"].items()
        if k.endswith(("crossfit.py", "logistic.py", "calibration.py", "metrics.py", "dev_fit.py"))
    }
    digest = sha256_text(
        json.dumps([spec, run["input_sha256"], package, run["environment"]], sort_keys=True)
    )

    def task(job):
        f, seed, arm = job
        name = f"{arm}_{seed}_{f}"
        path = out / name
        pred = path / "oof.parquet"
        members = path / "members.parquet"
        log = path / "record.json"
        if log.exists():
            previous = json.loads(log.read_text())
            if previous["digest"] != digest:
                raise ValueError(f"Stale task {name}")
            for file in (pred, members):
                verify_file(file, previous[file.name])
            return name
        subset = df.loc[df.common] if arm == "B3" else df
        train, valid = subset.loc[subset.fold != f], subset.loc[subset.fold == f]
        inner_seed = spec["seeds"][0] if seed is None else seed
        allocation = {
            r.group_id: r.fold
            for r in manifest
            if r.scope == "inner" and r.outer_fold == f and r.seed == inner_seed
        }
        try:
            p, m, record = fit_arm(train, valid, arm, spec, allocation)
        except Exception as exc:
            raise RuntimeError(f"Stopped at {name}: {exc}") from exc
        if len(p) != len(valid) or set(p.row_id) != set(valid.row_id):
            raise ValueError(f"OOF coverage mismatch: {name}")
        m = m.merge(
            p[["row_id", "case_pdb", "case_chain", "group_id"]], on="row_id", validate="m:1"
        )
        for frame in (p, m):
            frame["outer_fold"] = f
            frame["arm"] = arm
            frame["seed"] = seed
            frame["spec_hash"] = digest
        path.mkdir(exist_ok=False)
        save_frame(p, pred)
        save_frame(m, members)
        record.update(outer_fold=f, seed=seed, digest=digest)
        record.update({file.name: sha256_file(file) for file in (pred, members)})
        write_json(log, record)
        return name

    jobs = [
        (f, s, arm)
        for s in [None, *spec["seeds"]]
        for f in range(spec["n_outer_folds"])
        for arm in (["B2", "B1", "B3", "TREE"] if s is None else ["GEN", "RING", "B2_aux"])
    ]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, name in enumerate(_batches(pool, task, jobs, workers), 1):
            if i % 5 == 0:
                print(i, name, round(time.perf_counter() - start, 2), flush=True)
    records = []
    choices = []
    all_members = []
    for s in [None, *spec["seeds"]]:
        predictions = []
        for f, seed, arm in jobs:
            if seed != s:
                continue
            path = out / f"{arm}_{seed}_{f}"
            record = json.loads((path / "record.json").read_text())
            records.append(record)
            predictions.append(read_dev_table(path / "oof.parquet", table))
            member = read_dev_table(path / "members.parquet", table)
            if not set(member.row_id) <= set(df.row_id):
                raise ValueError("Foreign member predictions")
            all_members.append(member)
            for penalty, loss in zip(
                spec["lambda_grid"] if record["losses"] else [], record["losses"], strict=True
            ):
                choices.append(
                    dict(
                        arm=arm,
                        seed=s,
                        outer_fold=f,
                        penalty=penalty,
                        criterion=loss,
                        selected=record["selected"] == penalty,
                    )
                )
        combined = pd.concat(predictions, ignore_index=True)
        if combined.duplicated(["arm", "row_id"]).any() or not np.isfinite(combined.p).all():
            raise ValueError("Invalid predictions")
        target = "deterministic" if s is None else f"seed{s}"
        save_frame(combined, out / f"predictions_DEV_{target}.parquet")
    save_frame(pd.concat(all_members, ignore_index=True), out / "member_predictions_DEV.parquet")
    pd.DataFrame(choices).to_csv(out / "lambda_selection.csv", index=False, mode="x")
    with (out / "members.jsonl").open("x", encoding="utf-8", newline="\n") as fp:
        for record in records:
            fp.write(json.dumps(record, allow_nan=False, sort_keys=True) + "\n")
    run.update(run_record(start, files, table, spec))
    run.update(
        rows=len(df),
        tasks=len(jobs),
        digest=digest,
        outputs={p.name: sha256_file(p) for p in out.iterdir() if p.is_file()},
    )
    write_json(out / "run.json", run)
    print("Done", len(jobs), run["elapsed_s"], run["peak_rss"])


def _batches(pool, task, jobs, workers):
    for i in range(0, len(jobs), workers):
        yield from pool.map(task, jobs[i : i + workers])
