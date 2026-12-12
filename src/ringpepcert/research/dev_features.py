"""Extract prediction-only DEV features through the same code used for local inference."""

from __future__ import annotations

import json
import time
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd

from ..contracts import CaseManifest, Roles
from ..geometry import build_mapped_case, featurize
from ..geometry.features import NEAR_CLOSURE_MAX_STEPS
from ..io.case import chain_table, input_notes, load_case
from ..io.hashing import sha256_file, sha256_text
from ..io.roles import check_roles, closures_from_links
from ..names import C_STAR_A, CANDIDATE_RADIUS_A, FEATURE_COLUMNS, SCHEMA_PAIRS
from .dev_inputs import (
    PRETZEL,
    dev_declarations,
    run_record,
    verified_inputs,
    verify_file,
    write_json,
)
from .reference import pose_files, split_list
from .splits import case_id, dev_cases, read_dev_table, require_dev


def save_frame(frame, path):
    if path.exists():
        raise FileExistsError(path)
    tmp = path.with_suffix(f".{uuid4().hex}.part")
    frame.to_parquet(tmp, engine="pyarrow", index=False)
    tmp.rename(path)


def extract_case(key, table, declared, spec, cache: Path, code_hash: str):
    row = require_dev(key, table)
    case = case_id(key)
    poses, summaries, _ = pose_files(PRETZEL, key, table)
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
    directory = cache / spec["engine"] / case / digest / SCHEMA_PAIRS
    path = directory / "features.parquet"
    meta = directory / "meta.json"
    identity = dict(
        case=case, hashes=hashes, code_hash=code_hash, roles=roles.model_dump(mode="json")
    )
    if meta.exists():
        record = json.loads(meta.read_text(encoding="utf-8"))
        if record["identity"] != identity:
            raise ValueError(f"{case}: stale cache metadata")
        verify_file(path, record["sha256"])
        frame = read_dev_table(path, table)
        if not (
            frame.case_pdb.eq(row.pdb)
            & frame.case_chain.eq(row.chain)
            & frame.input_hash.eq(digest)
        ).all():
            raise ValueError("Foreign case in feature cache")
        return frame, record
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
    if frame.row_id.duplicated().any() or np.isinf(frame[list(FEATURE_COLUMNS)].to_numpy()).any():
        raise ValueError(f"{case}: duplicate pair or infinite feature")
    directory.mkdir(parents=True, exist_ok=True)
    save_frame(frame, path)
    record = dict(
        identity=identity,
        sha256=sha256_file(path),
        notes=input_notes(loaded),
        n_chains=len(roles.peptide_chains),
        closures=[c.kind for c in roles.closures],
    )
    write_json(meta, record)
    return frame, record


def extract_dev(out):
    start = time.perf_counter()
    table, spec, _ = verified_inputs()
    if (
        spec["feature_schema"] != SCHEMA_PAIRS
        or spec["near_closure_max_steps"] != NEAR_CLOSURE_MAX_STEPS
        or not set(spec["arms"]["RING"]["features"]) <= set(FEATURE_COLUMNS)
    ):
        raise ValueError("Feature contract drift")
    declarations = dev_declarations(table)
    run = run_record(start, [], table, spec)
    source = {
        k: v
        for k, v in run["source_sha256"].items()
        if "/research/" not in k or k.endswith(("dev_features.py", "reference.py", "dev_inputs.py"))
    }
    code_hash = sha256_text(json.dumps(source, sort_keys=True))
    out.mkdir(exist_ok=True, parents=True)
    if (out / "features_DEV.parquet").exists():
        raise FileExistsError("Use a new output directory")
    frames = []
    audits = []
    for i, key in enumerate(dev_cases(table), 1):
        t = time.perf_counter()
        frame, record = extract_case(key, table, declarations[key], spec, out / "cache", code_hash)
        frames.append(frame)
        audits.append(
            dict(
                case=case_id(key),
                rows=len(frame),
                n_chains=record["n_chains"],
                unmapped=int(frame.status.ne("ok").sum()),
                seconds=time.perf_counter() - t,
                cache_digest=record["sha256"],
                n_closures=len(record["closures"]),
                warnings=json.dumps(record["notes"]),
                missing_ring=int(frame.ring_feature_missing.eq(1).sum()),
                **{f"missing_{c}": int(frame[c].isna().sum()) for c in FEATURE_COLUMNS},
            )
        )
        if i == 5:
            first = run_record(start, [], table, spec)
            run["first_five"] = {
                "cases": audits.copy(),
                "elapsed_s": first["elapsed_s"],
                "peak_rss": first["peak_rss"],
            }
        if i in (1, 5) or i % 10 == 0:
            print(i, case_id(key), round(time.perf_counter() - start, 2), flush=True)
    df = pd.concat(frames, ignore_index=True)
    if df.row_id.duplicated().any() or df.loc[df.status == "ok", "rank1_distance_A"].isna().any():
        raise ValueError("Duplicate key or missing rank1")
    path = out / "features_DEV.parquet"
    save_frame(df, path)
    pd.testing.assert_frame_equal(df, read_dev_table(path, table))
    pd.DataFrame(audits).to_csv(
        out / "missingness_DEV.csv", index=False, mode="x", lineterminator="\n"
    )
    run.update(run_record(start, [], table, spec))
    run.update(
        rows=len(df),
        multichain=sum(r["n_chains"] > 1 for r in audits),
        missing_ring=int(df.ring_feature_missing.eq(1).sum()),
        unmapped=int(df.status.ne("ok").sum()),
        missing_rates={c: float(df[c].isna().mean()) for c in FEATURE_COLUMNS},
        sha256=sha256_file(path),
    )
    write_json(out / "features_run.json", run)
    print(
        {
            k: run[k]
            for k in ("rows", "multichain", "missing_ring", "unmapped", "elapsed_s", "peak_rss")
        }
    )
