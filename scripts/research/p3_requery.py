"""Recheck only public citation identifiers for unresolved publication pairs."""

import argparse
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import pandas as pd

from ringpepcert.io.hashing import sha256_file
from ringpepcert.research.dev_inputs import ROOT, verify_file, write_json

API = "https://data.rcsb.org/rest/v1/core/entry/"


def identifiers(entry, pdb):
    if entry.get("rcsb_id") != pdb:
        raise ValueError(f"Mismatched entry {pdb}")
    c = entry.get("rcsb_primary_citation") or next(
        (x for x in entry.get("citation", []) if x.get("id") == "primary"), {}
    )
    doi = str(c.get("pdbx_database_id_DOI", "")).lower().strip()
    pmid = str(c.get("pdbx_database_id_PubMed", "")).strip()
    return (doi if doi.startswith("10.") else "", pmid if pmid.isdigit() else "")


def tier(a, b):
    matches = [(x == y, k) for x, y, k in zip(a, b, ["doi", "pmid"], strict=True) if x and y]
    if len({m for m, k in matches}) > 1:
        return "unresolved", "conflict"
    if not matches:
        return "unresolved", "no_pair"
    equal, k = matches[0]
    return ("same_publication" if equal else "distinct_publication"), k


def query(pdb, out):
    if not re.fullmatch("[A-Z0-9]{4}", pdb):
        raise ValueError("Malformed public identifier")
    raw = out / f"{pdb}.json"
    log = out / f"{pdb}.meta.json"
    if log.exists():
        saved = json.loads(log.read_text())
        verify_file(raw, saved["sha256"])
        return identifiers(json.loads(raw.read_bytes()), pdb)
    for i in range(4):
        try:
            with urlopen(
                Request(API + pdb, headers={"User-Agent": "RingpepCert citation audit"}), timeout=25
            ) as r:
                body = r.read()
                server_date = r.headers.get("Date")
            ids = identifiers(json.loads(body), pdb)
        except (URLError, TimeoutError, json.JSONDecodeError):
            if i == 3:
                raise
            time.sleep(2**i)
        else:
            with raw.open("xb") as f:
                f.write(body)
            write_json(
                log,
                dict(
                    url=API + pdb,
                    utc=datetime.now(UTC).isoformat(),
                    server_date=server_date,
                    sha256=sha256_file(raw),
                ),
            )
            time.sleep(0.25)
            return ids


def main(out):
    baseline = ROOT / "results/20261206_gates/g5_publication_audit_v2.csv"
    verify_file(baseline, "975928d0505ef7c96db10f24070520a536d734cf878f549a1d6a6f295ee81021")
    audit = pd.read_csv(baseline, dtype=str, keep_default_na=False)
    unresolved = audit.loc[audit.a2_tier == "unresolved"].copy()
    entries = sorted(set(unresolved.eval_pdb) | set(unresolved.repeat_pdb))
    out.mkdir(exist_ok=True, parents=True)
    if (out / "run.json").exists():
        raise FileExistsError(out)
    by_pdb = {}
    for i, pdb in enumerate(entries, 1):
        by_pdb[pdb] = query(pdb, out)
        if i % 10 == 0:
            print(i, len(entries), flush=True)
    records = []
    for row in unresolved.itertuples():
        a, b = by_pdb[row.eval_pdb], by_pdb[row.repeat_pdb]
        status, evidence = tier(a, b)
        records.append(
            dict(
                eval_pdb=row.eval_pdb,
                repeat_pdb=row.repeat_pdb,
                eval_doi=a[0],
                eval_pmid=a[1],
                repeat_doi=b[0],
                repeat_pmid=b[1],
                tier=status,
                evidence=evidence,
            )
        )
    df = pd.DataFrame(records)
    result = out / "requery.csv"
    df.to_csv(result, index=False, mode="x")
    changes = df.loc[(df.tier != "unresolved") | (df.evidence == "conflict")]
    summary = dict(
        utc=datetime.now(UTC).isoformat(),
        entries=len(entries),
        pairs=len(df),
        old=sha256_file(baseline),
        code=sha256_file(Path(__file__)),
        sha256=sha256_file(result),
        review=len(changes),
        identifiers={p: sha256_file(out / f"{p}.meta.json") for p in entries},
    )
    write_json(out / "run.json", summary)
    print(len(df), len(changes), changes.to_string(index=False)[:1500])
    if len(changes):
        raise RuntimeError("Review updated citation matches before freezing")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args().out)
