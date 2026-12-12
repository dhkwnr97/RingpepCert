"""Attach A2 labels only after verifying the approved plan and the DEV regression."""

from __future__ import annotations

import json
import time
from collections import Counter

import numpy as np
import pandas as pd

from ..io.hashing import sha256_file, sha256_text
from ..names import C_STAR_A
from ..types import ResidueKey
from .dev_audit import ARCHIVE, BUILDS, ENTRIES, dev_builds, mapped_reference
from .dev_features import save_frame
from .dev_inputs import (
    CCD,
    CFG,
    dev_declarations,
    run_record,
    verified_inputs,
    verify_file,
    write_json,
)
from .labels import LABEL_PROTOCOL, heavy, load_ccd
from .reference import split_list
from .splits import case_id, dev_cases, read_dev_table, require_dev


def positions(items, pose, allowed, *, receptor=False):
    index = {}
    for i, (res, chain, ordinal) in enumerate(items):
        if chain not in allowed:
            continue
        model = pose[chain][ordinal]
        if model.name != res.name and not receptor:
            raise ValueError(f"Component mismatch {chain} {ordinal}: {model.name} vs {res.name}")
        ident = ResidueKey(chain, model.seqid.num, model.seqid.icode.strip(), model.name).id
        if ident in index:
            raise ValueError(f"Duplicate residue {ident}")
        index[ident] = i
    return index


def _addr(items, idx):
    if idx is None:
        return None, None
    res = items[idx][0]
    return res.subchain, res.label_seq


def _missing_expected(items, ccd):
    return np.array(
        [
            not set(ccd.get(res.name, [])).issubset({a.name for a in heavy(res)})
            for res, _, _ in items
        ]
    )


def label_case(key, table, declared, build, ccd, frame, archive, report):
    row = require_dev(key, table)
    case = case_id(key)
    pep, rec, truth, poses, codes, files, summaries, _ = mapped_reference(
        key, table, declared, build, ccd
    )
    hashes = {p.name: sha256_file(p) for p in [*files, *summaries]}
    if not frame.input_hash.eq(sha256_text(json.dumps(hashes, sort_keys=True))).all():
        raise ValueError(f"{case}: predictions changed since extraction")
    if any(report["sha256"][k] != v for k, v in hashes.items()):
        raise ValueError(f"{case}: predictions changed since regression")
    ref_hash = report["sha256"][f"{row.pdb}.cif.gz"]
    verify_file(ENTRIES / f"{row.pdb}.cif.gz", ref_hash)
    pmap = positions(pep, poses[0], split_list(declared.model_peptide_chains))
    rmap = positions(rec, poses[0], split_list(declared.model_receptor_chains), receptor=True)
    # Preserve the frozen receptor correspondence. Name disagreement is audit-only.
    changed = {j for j, (res, c, i) in enumerate(rec) if poses[0][c][i].name != res.name}
    positives = int((truth[list(pmap.values())] == 1).sum())
    missing_p, missing_r = _missing_expected(pep, ccd), _missing_expected(rec, ccd)
    gate = {
        (int(r.peptide_residue_id), int(r.receptor_residue_id)): r for r in archive.itertuples()
    }
    included = set(pmap.values())
    labels = []
    matched = set()
    for r in frame.itertuples():
        a, b = pmap.get(r.peptide_residue_id), rmap.get(r.receptor_residue_id)
        pasym, pseq = _addr(pep, a)
        rasym, rseq = _addr(rec, b)
        y = -1 if a is None or b is None else int(truth[a, b])
        if a is None:
            reason = "peptide_unobserved"
        elif b is None:
            reason = "receptor_unobserved"
        elif y < 0:
            reason = "undetermined"
        else:
            reason = "determinate"
        previous = gate.get((a, b))
        if (previous is not None) != (y >= 0) or (
            previous is not None
            and (previous.y != y or previous.k_label != r.k_label or (a, b) in matched)
        ):
            raise ValueError(f"{r.row_id}: inconsistent label, support count, or duplicate match")
        if previous is not None:
            matched.add((a, b))
        labels.append(
            dict(
                row_id=r.row_id,
                case_pdb=row.pdb,
                case_chain=row.chain,
                group_id=row.group_id,
                label=y,
                y=y if y >= 0 else np.nan,
                reason=reason,
                ref_pep_asym=pasym,
                ref_pep_seq=pseq,
                ref_rec_asym=rasym,
                ref_rec_seq=rseq,
                label_protocol=LABEL_PROTOCOL,
                reference_sha256=ref_hash,
                c_star_A=C_STAR_A,
                b1_score=previous.b1_score if previous else np.nan,
                receptor_component_mismatch=b in changed,
                ref_rec_component=rec[b][0].name if b is not None else None,
                b3_prob=previous.b3_prob if previous else np.nan,
                negative_missing_expected_atom=bool(y == 0 and (missing_p[a] or missing_r[b])),
            )
        )
    if any(a in included for a, b in gate.keys() - matched):
        raise ValueError(f"{case}: unmatched non-ligand gate row")
    counts = Counter(x["reason"] for x in labels)
    hits = sum(x["label"] == 1 for x in labels)
    summary = dict(
        case=case,
        group_id=row.group_id,
        candidates=len(labels),
        empty=not labels,
        positive=hits,
        truth=positives,
        recall=hits / positives if positives else None,
        unmapped=int(frame.status.ne("ok").sum()),
        mapping_codes=json.dumps(codes, sort_keys=True),
        determinate=counts["determinate"],
        undetermined=counts["undetermined"],
        receptor_unobserved=counts["receptor_unobserved"],
        peptide_unobserved=counts["peptide_unobserved"],
        gate_only_attached=len(gate) - len(matched),
        common=len(matched),
        tool_only=len(labels) - len(matched),
    )
    return labels, summary


def _confirm_frame(frame, path, table):
    # A run interrupted before run.json may resume only if existing frames match.
    if not path.exists():
        save_frame(frame, path)
    pd.testing.assert_frame_equal(frame, read_dev_table(path, table), check_exact=True)


def _confirm_csv(frame, path):
    expected = frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
    if path.exists():
        if path.read_bytes() != expected:
            raise ValueError(f"Prior output differs: {path}")
    else:
        with path.open("xb") as fh:
            fh.write(expected)


def join_dev(folder, expected_v4):
    folder = folder.resolve()
    if (folder / "run.json").exists():
        raise FileExistsError("Completed DEV run")
    start = time.perf_counter()
    verify_file(CFG / "FREEZE_v4.sha256", expected_v4)
    table, spec, targets = verified_inputs()
    audit_path = folder / "gate_audit" / "run.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if (
        audit["passed"] is not True
        or audit["spec"] != spec
        or audit["input_sha256"]["configs/FREEZE_v4.sha256"] != expected_v4
    ):
        raise ValueError("Missing matching successful DEV regression")
    features_path = folder / "features_DEV.parquet"
    meta = json.loads((folder / "features_run.json").read_text(encoding="utf-8"))
    if meta["spec"] != spec or meta["input_sha256"]["configs/FREEZE_v4.sha256"] != expected_v4:
        raise ValueError("Feature extraction differs from approved plan")
    verify_file(features_path, meta["sha256"])
    features = read_dev_table(features_path, table)
    path = ARCHIVE.parent / "pairs_DEV.csv"
    pairs = read_dev_table(path, table)
    cases = dev_cases(table)
    declarations, builds = dev_declarations(table), dev_builds(table)
    ccd = load_ccd(CCD, spec["ccd_sha256"])
    labels = []
    audits = []
    for n, key in enumerate(cases, 1):
        report = json.loads(
            (folder / "gate_audit" / f"{case_id(key)}.json").read_text(encoding="utf-8")
        )
        sub = features.loc[(features.case_pdb == key[0]) & (features.case_chain == key[1])]
        saved = pairs.loc[(pairs.case_pdb == key[0]) & (pairs.case_chain == key[1])]
        rows, record = label_case(
            key, table, declarations[key], builds[key], ccd, sub, saved, report
        )
        labels.extend(rows)
        audits.append(record)
        if n % 20 == 0:
            print(n, case_id(key), round(time.perf_counter() - start, 2), flush=True)
    df = pd.DataFrame(labels)
    stats = pd.DataFrame(audits)
    if not df.row_id.equals(features.row_id) or df.row_id.duplicated().any():
        raise ValueError("Inconsistent or repeated row IDs")
    if int(stats.common.sum() + stats.gate_only_attached.sum()) != targets["dev"]["rows"]:
        raise ValueError("Unexplained gate attrition")
    result = folder / "labels_DEV.parquet"
    _confirm_frame(df, result, table)
    mapping = df[
        [
            "row_id",
            "case_pdb",
            "case_chain",
            "group_id",
            "reason",
            "receptor_component_mismatch",
            "ref_rec_component",
            "negative_missing_expected_atom",
        ]
    ].copy()
    mapping["status"] = features.status
    mapping["reason_codes"] = features.reason_codes
    _confirm_frame(mapping, folder / "mapping_audit_DEV.parquet", table)
    _confirm_csv(stats, folder / "case_audit_DEV.csv")
    _confirm_csv(
        stats[
            [
                "case",
                "gate_only_attached",
                "common",
                "tool_only",
                "undetermined",
                "receptor_unobserved",
                "peptide_unobserved",
            ]
        ],
        folder / "gate_vs_tool_DEV.csv",
    )
    _confirm_csv(
        mapping.groupby(["status", "reason", "reason_codes"]).size().reset_index(name="count"),
        folder / "attrition_DEV.csv",
    )
    summary = dict(
        tool=len(df),
        common=int(stats.common.sum()),
        attached=int(stats.gate_only_attached.sum()),
        positive=int(stats.positive.sum()),
        median_recall=float(stats.recall.median()),
        zero_recall=int((stats.recall == 0).sum()),
        mismatched_candidates=int(df.receptor_component_mismatch.sum()),
        mismatched_evaluable=int((df.receptor_component_mismatch & df.y.notna()).sum()),
        missing_expected_negative=int(df.negative_missing_expected_atom.sum()),
        reasons=df.reason.value_counts().to_dict(),
        labels_sha256=sha256_file(result),
    )
    write_json(
        folder / "run.json",
        {
            **run_record(start, [path, CCD, BUILDS, features_path, audit_path], table, spec),
            "summary": summary,
        },
    )
    print(summary)
