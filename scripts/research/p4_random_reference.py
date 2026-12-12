"""Post-evaluation case-randomized reference. Only read a completed evaluation export."""

import argparse
import json
from pathlib import Path

import pandas as pd

from ringpepcert.io.hashing import sha256_file
from ringpepcert.research.crossfit import fit_arm
from ringpepcert.research.dev_fit import model_inputs
from ringpepcert.research.dev_inputs import ROOT, verify_file, write_json
from ringpepcert.research.folds import inner_folds
from ringpepcert.research.metrics import hierarchical_brier


def run(folder):
    record = json.loads((folder / "run.json").read_text())
    primary = folder / "metrics_TEST_sourcepaper_seeds20261205-20261214.json"
    for p in (primary, folder / "pairs_TEST.parquet", folder / "opening_log.json"):
        verify_file(p, record["outputs"][p.name])
    if record["approval"]["decision"] != "HC-08" or "superiority" not in json.loads(
        primary.read_text()
    ):
        raise ValueError("A completed evaluation is required")
    out = folder / "random_reference"
    out.mkdir(exist_ok=False)
    dev, _, table, spec = model_inputs(
        ROOT / "results/20261212_p3_dev_table", record["approval"]["freeze"]["4"]
    )
    test = pd.read_parquet(folder / "pairs_TEST.parquet")
    test = test.loc[test.y.notna() & test.status.eq("ok")]
    for key, part in test.groupby(["case_pdb", "case_chain"]):
        if table[key].split != "TEST" or not part.group_id.eq(table[key].group_id).all():
            raise ValueError("Invalid evaluation export")
    seed = spec["deploy_seed"]
    columns = [
        "case_pdb",
        "case_chain",
        "group_id",
        "row_id",
        "y",
        *spec["arms"]["RING"]["features"],
    ]
    df = pd.concat([dev[columns], test[columns]], ignore_index=True)
    df["original_group"] = df.group_id
    df["group_id"] = df.case_pdb + "_" + df.case_chain
    assignment = inner_folds([r.pdb + "_" + r.chain for r in table.values()], seed)
    if len(assignment) != 285 or df.row_id.duplicated().any():
        raise ValueError("Invalid case universe")
    df["fold"] = df.group_id.map(assignment)
    pd.DataFrame(sorted(assignment.items()), columns=["case", "fold"]).to_csv(
        out / "manifest.csv", index=False
    )
    results = []
    reports = []
    for fold in range(5):
        train = df.loc[df.fold != fold]
        valid = df.loc[df.fold == fold]
        inner = inner_folds(train.group_id.unique(), seed)
        report = valid[
            ["row_id", "group_id", "case_pdb", "case_chain", "original_group", "fold", "y"]
        ].copy()
        for arm in ("B2", "GEN", "RING"):
            pred, _, fit = fit_arm(train, valid, arm, spec, inner)
            report[arm] = pred.p.to_numpy()
            results.append(dict(fold=fold, arm=arm, selected=fit["selected"], inner=inner))
        reports.append(report)
        print(fold, flush=True)
    frame = pd.concat(reports)
    frame.to_parquet(out / "oof.parquet", index=False)
    scores = {
        col: {
            arm: hierarchical_brier(frame, p_col=arm, group_col=col)
            for arm in ("B2", "GEN", "RING")
        }
        for col in ("group_id", "original_group")
    }
    write_json(
        out / "reference.json",
        dict(
            seed=seed,
            description="Case-level randomization. The fit weights cases equally. Report both case and original-group averages. No independent validation claim.",
            scores=scores,
            folds=results,
            primary=sha256_file(primary),
            manifest=sha256_file(out / "manifest.csv"),
            oof=sha256_file(out / "oof.parquet"),
            code=sha256_file(Path(__file__)),
        ),
    )
    print(scores)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    run(parser.parse_args().folder.resolve())
