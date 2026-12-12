"""Paired inference for fixed OOF predictions, with group-level seed averaging."""

from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from ..io.hashing import sha256_file
from .calibration import oof_isotonic
from .dev_fit import model_inputs
from .dev_inputs import ROOT, run_record, verify_file, write_json
from .metrics import group_means, hierarchical_weights, hierarchy, reliability_table
from .splits import read_dev_table

CONTRASTS = (
    ("B2", "RING"),
    ("GEN", "RING"),
    ("B2", "GEN"),
    ("B2", "B2_aux"),
    ("B1", "B2"),
    ("B2", "TREE"),
)
RANDOM = ("RING", "GEN", "B2_aux")


def per_group_losses(df, p_col):
    p = df[p_col].to_numpy()
    if not np.isfinite(p).all() or not df[p_col].between(0, 1).all():
        raise ValueError("Invalid probability")
    return group_means((p - df.y.to_numpy()) ** 2, hierarchy(df))


def paired_seeds_bootstrap(a, b, n_boot, seed):
    """Arrays are seed by group. The group order and seed order must match."""
    a, b = map(lambda v: np.asarray(v, dtype=float), (a, b))
    if (
        a.shape != b.shape
        or a.ndim != 2
        or not a.shape[0]
        or a.shape[1] < 2
        or not np.isfinite(a).all()
        or not np.isfinite(b).all()
        or n_boot < 1
    ):
        raise ValueError("Expected paired, complete seed-by-group losses")
    delta = (a - b).mean(axis=0)
    g = len(delta)
    samples = np.random.default_rng(seed).integers(0, g, size=(n_boot, g))
    lo, hi = np.quantile(delta[samples].mean(axis=1), [0.025, 0.975])
    return dict(
        point=float(delta.mean()),
        ci95=[float(lo), float(hi)],
        half_width=float((hi - lo) / 2),
        n_groups=g,
        per_group_sd=float(delta.std(ddof=1)),
        n_boot=n_boot,
        bootstrap_seed=seed,
    )


def seed_averaged_paired_bootstrap(a, b, n_boot, seed):
    if np.ndim(a) != 1 or np.ndim(b) != 2 or np.shape(a)[0] != np.shape(b)[1]:
        raise ValueError("Group count mismatch")
    return paired_seeds_bootstrap(np.broadcast_to(a, np.shape(b)), b, n_boot, seed)


def coverage_table(audit, df, scores):
    """Per-case coverage before any intersection. Include empty cases."""
    if audit.case.duplicated().any() or not set(df.case) <= set(audit.case):
        raise ValueError("Inconsistent case audit")
    coverage = audit.set_index("case").copy()
    for name, mask in {
        "service": np.ones(len(df), bool),
        "common_evaluable": df.common,
        **{arm: np.isfinite(values).all(axis=0) for arm, values in scores.items()},
    }.items():
        coverage[name] = df.loc[mask].groupby("case").size().reindex(coverage.index, fill_value=0)
    if not (coverage.service == coverage.determinate).all():
        raise ValueError("Service mask differs from case audit")
    return coverage.reset_index()


def per_group_calibration(df, p):
    h = hierarchy(df)
    a, b = group_means(p, h), group_means(df.y.to_numpy(), h)
    return pd.DataFrame(dict(group_id=h.group_labels, mean_p=a, mean_y=b, gap=a - b))


def user_metrics(df, p, coverage, diagnostics):
    w = hierarchical_weights(df)
    y = df.y.to_numpy()
    f = df.assign(p=p).sort_values(["case", "p", "row_id"], ascending=[True, False, True])
    top = (
        f.groupby("case").head(diagnostics["precision_at"]).groupby("case").y.agg(["size", "mean"])
    )
    by_case = coverage[["case", "group_id", "truth", "recall"]].set_index("case").join(top)
    found = f.loc[f.p >= diagnostics["recall_threshold"]].groupby("case").y.sum()
    by_case["recovered"] = found.reindex(by_case.index, fill_value=0) / by_case.truth.replace(
        0, np.nan
    )
    grouped = by_case.groupby("group_id")[["mean", "recovered", "recall"]].mean().mean()
    curve = []
    for t in diagnostics["coverage_thresholds"]:
        mask = p >= t
        curve.append(
            dict(
                t=t,
                n=int(mask.sum()),
                fraction=float(mask.mean()),
                mass=float(w[mask].sum()),
                precision=float(np.average(y[mask], weights=w[mask])) if mask.any() else None,
            )
        )
    return dict(
        unit="pair",
        auprc_method="weighted average precision",
        prevalence=float(np.average(y, weights=w)),
        auprc=float(average_precision_score(y, p, sample_weight=w)) if y.sum() else None,
        precision_at_5=float(grouped["mean"]),
        recall_at_05=float(grouped.recovered) if np.isfinite(grouped.recovered) else None,
        ceiling=float(grouped.recall) if np.isfinite(grouped.recall) else None,
        precision_coverage=curve,
    ), by_case.reset_index().rename(columns={"mean": "precision_at_5", "size": "returned"})


def load_oof(df, folder, table, run, spec):
    scores = {k: [] for k in spec["arms"]}
    for s in [None, *spec["seeds"]]:
        suffix = "deterministic" if s is None else f"seed{s}"
        frame = read_dev_table(folder / f"predictions_DEV_{suffix}.parquet", table)
        expected = set(RANDOM) if s else set(scores) - set(RANDOM)
        if (
            set(frame.arm) != expected
            or not frame.spec_hash.eq(run["digest"]).all()
            or not (frame.seed.eq(s) if s else frame.seed.isna()).all()
        ):
            raise ValueError("Missing arm or invalid task identity")
        for arm, x in frame.groupby("arm"):
            ref = df.loc[df.common] if arm == "B3" else df
            if x.row_id.duplicated().any() or set(x.row_id) != set(ref.row_id):
                raise ValueError("OOF coverage error")
            x = x.set_index("row_id").reindex(ref.row_id)
            if (
                not x.p.between(0, 1).all()
                or not np.array_equal(x.outer_fold, ref.fold)
                or any(
                    not np.array_equal(x[key], ref[key])
                    for key in ["case_pdb", "case_chain", "group_id"]
                )
            ):
                raise ValueError("OOF key or value error")
            scores[arm].append(x.p.reindex(df.row_id).to_numpy())
    return {arm: np.stack(a) for arm, a in scores.items()}


def summarize(df, scores, spec, name):
    h = hierarchy(df)
    y = df.y.to_numpy()
    losses = {k: np.stack([group_means((p - y) ** 2, h) for p in ps]) for k, ps in scores.items()}
    if not all(np.isfinite(a).all() for a in losses.values()):
        raise ValueError("Non-finite matched score")
    groups = pd.DataFrame({k: a.mean(axis=0) for k, a in losses.items()}).assign(
        group_id=h.group_labels, table=name
    )
    per_seed = pd.DataFrame(
        {k: np.broadcast_to(a.mean(axis=1), (len(spec["seeds"]),)) for k, a in losses.items()}
    )
    per_seed = per_seed.assign(seed=spec["seeds"], table=name)
    results = {}
    for left, right in CONTRASTS:
        if left not in losses or right not in losses:
            continue
        a, b = losses[left], losses[right]
        args = (spec["n_boot"], spec["bootstrap_seed"])
        key = f"{left}-{right}"
        per_seed[key] = per_seed[left] - per_seed[right]
        stats = (
            seed_averaged_paired_bootstrap(a[0], b, *args)
            if len(a) == 1
            else paired_seeds_bootstrap(a, b, *args)
        )
        results[key] = dict(
            **stats,
            n_cases=h.n_cases,
            n_rows=len(df),
            table=name,
            seeds=spec["seeds"] if len(b) > 1 else [],
        )
    return (
        dict(contrasts=results, brier={k: float(a.mean()) for k, a in losses.items()}),
        per_seed,
        groups,
    )


def compare(folder, predictions, out, expected_v4):
    start = time.perf_counter()
    folder, predictions = folder.resolve(), predictions.resolve()
    df, _, table, spec = model_inputs(folder, expected_v4)
    df = df.reset_index(drop=True)
    df["case"] = df.case_pdb + "_" + df.case_chain
    run = json.loads((predictions / "run.json").read_text())
    if run["spec"] != spec or run["rows"] != len(df):
        raise ValueError("Mismatched fit")
    for name, digest in run["input_sha256"].items():
        verify_file(ROOT / name, digest)
    for name, digest in run["outputs"].items():
        verify_file(predictions / name, digest)
    scores = load_oof(df, predictions, table, run, spec)
    audit = pd.read_csv(folder / "case_audit_DEV.csv", dtype={"case": str, "group_id": str})
    coverage = coverage_table(audit, df, scores)
    out.mkdir(parents=True, exist_ok=False)

    def save(data, name):
        data.to_csv(out / f"{name}_DEV.csv", index=False, mode="x")

    save(coverage, "coverage")
    fold_map = {g: int(f) for g, f in zip(df.group_id, df.fold, strict=True)}
    plain = oof_isotonic(
        df.k_label_frac, df.y, df.group_id, fold_of_group=fold_map, seed=spec["bootstrap_seed"]
    )
    scores["B2_unweighted"] = plain.p[None, :]
    results = {}
    all_seeds = []
    all_groups = []
    for name, mask in [
        ("service", np.ones(len(df), bool)),
        ("common", df.common.to_numpy()),
        ("without_component_changes", ~df.receptor_component_mismatch.to_numpy()),
    ]:
        selected = {k: a[:, mask] for k, a in scores.items() if k != "B3" or name == "common"}
        result, seeds, groups = summarize(df.loc[mask], selected, spec, name)
        results[name] = result
        all_seeds.append(seeds)
        all_groups.append(groups)
    main = results["service"]
    delta = main["contrasts"]["B2-RING"]
    triggers = spec["stop_triggers"]
    if (
        main["brier"]["RING"] < triggers["dev_brier_lt"]
        or delta["point"] > triggers["dev_delta_gt"]
    ):
        write_json(out / "stop.json", main)
        raise RuntimeError("D-38 review required")
    write_json(out / "comparison_DEV.json", results)
    per_seed = pd.concat(all_seeds)
    save(per_seed, "per_seed")
    save(pd.concat(all_groups), "per_group")
    removed = "|".join(spec["arms"]["RING"]["features"][len(spec["arms"]["GEN"]["features"]) :])
    summary = pd.DataFrame(
        [
            dict(
                table=k,
                seed="mean",
                **{"GEN-RING": v["contrasts"]["GEN-RING"]["point"]},
                low=v["contrasts"]["GEN-RING"]["ci95"][0],
                high=v["contrasts"]["GEN-RING"]["ci95"][1],
            )
            for k, v in results.items()
        ]
    )
    save(
        pd.concat([per_seed[["table", "seed", "GEN-RING"]], summary]).assign(removed=removed),
        "ablation",
    )
    save(
        pd.DataFrame(
            [
                dict(contrast="registered B1-B2 half width", half_width=0.0046),
                *[dict(contrast=k, **main["contrasts"][k]) for k in ("B1-B2", "B2-RING")],
            ]
        ),
        "g4_proxy",
    )
    bygroup = []
    reliability = []
    mw = []
    w = hierarchical_weights(df)
    diagnostics = spec["diagnostics"]
    metrics = {}
    cases = []
    for k in ["B2", "GEN", "RING"]:
        for i, p in enumerate(scores[k]):
            seed = spec["seeds"][i] if k != "B2" else 0
            bygroup.append(per_group_calibration(df, p).assign(arm=k, seed=seed))
            reliability.append(
                reliability_table(p, df.y, bins=diagnostics["bins"], sample_weight=w).assign(
                    arm=k, seed=seed
                )
            )
            values, case = user_metrics(df, p, coverage, diagnostics)
            metrics[f"{k}_{seed}"] = values
            cases.append(case.assign(arm=k, seed=seed))
    for i, seed in enumerate(spec["seeds"]):
        frames = []
        for f in range(spec["n_outer_folds"]):
            path = predictions / f"RING_{seed}_{f}"
            record = json.loads((path / "record.json").read_text())
            verify_file(path / "members.parquet", record["members.parquet"])
            frames.append(read_dev_table(path / "members.parquet", table))
        members = (
            pd.concat(frames)
            .pivot(index="row_id", columns="member", values="p_member")
            .loc[df.row_id]
            .to_numpy()
        )
        if members.shape != (len(df), spec["n_inner_folds"]) or not np.allclose(
            members.mean(axis=1), scores["RING"][i], atol=1e-12, rtol=0
        ):
            raise ValueError("Member mean mismatch")
        loss = w @ ((members - df.y.to_numpy()[:, None]) ** 2)
        mw.extend(
            dict(
                seed=seed,
                member=j,
                brier=float(a),
                mean_probability_brier=float(w @ ((scores["RING"][i] - df.y.to_numpy()) ** 2)),
            )
            for j, a in enumerate(loss)
        )
    save(pd.DataFrame(mw), "member_loss")
    save(pd.concat(reliability), "reliability")
    save(pd.concat(bygroup).sort_values("gap", key=abs, ascending=False), "calibration_by_group")
    save(pd.concat(cases), "user_by_case")
    write_json(out / "user_metrics_DEV.json", metrics)
    lines = [
        "# PROVISIONAL · DEV OOF",
        "",
        "Coverage is reported before matching in coverage_DEV.csv.",
        "DEV estimates describe the direction and uncertainty of the contrast. Group resampling uses fixed predictions and excludes refitting variability.",
        "",
        "| Table | Contrast | Groups | Cases | Pairs | Delta | 95% CI |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, result in results.items():
        for key, v in result["contrasts"].items():
            lo, hi = v["ci95"]
            lines.append(
                f"| {name} | {key} | {v['n_groups']} | {v['n_cases']} | {v['n_rows']} | {v['point']:.7f} | [{lo:.7f}, {hi:.7f}] |"
            )
    lines.extend(
        [
            "",
            "The component sensitivity uses the same predictions with affected pairs removed.",
            "Service Brier scores are listed below. The unweighted sensitivity changes B2 calibration only.",
            "",
            *[f"- {k} {v:.7f}" for k, v in main["brier"].items()],
            "",
            f"RING OOF for seed {spec['deploy_seed']} is {all_seeds[0].RING.iloc[0]:.7f}. This excludes the final refit.",
            "The registered G4 half width on gate rows was 0.0046. No TEST power calculation is implied.",
            "See user_metrics_DEV.json for pair-level weighted average precision, prevalence, recall, precision and coverage.",
            "Seed 0 identifies a deterministic comparator. Undefined denominators are missing.",
        ]
    )
    (out / "report_DEV.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    summary = run_record(
        start,
        [folder / "case_audit_DEV.csv", folder / "run.json", predictions / "run.json"],
        table,
        spec,
    )
    summary["outputs"] = {x.name: sha256_file(x) for x in out.iterdir()}
    write_json(out / "run.json", summary)
    print(main, summary["elapsed_s"], summary["peak_rss"])
