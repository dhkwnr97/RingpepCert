"""Fail closed before any held-out predictions can be opened."""

import getpass
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..io.hashing import sha256_file
from .splits import SplitViolation, case_key


@dataclass(frozen=True)
class Unlock:
    log: Path
    digest: str


def check_manifest(root, path, expected):
    if sha256_file(path) != expected:
        raise ValueError(f"Freeze changed {path}")
    files = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        digest, name = line.split("  ", 1)
        target = (
            root / name.replace("config/", "configs/", 1)
            if name.startswith("config/")
            else root / name
        ).resolve()
        if not target.is_relative_to(root) or target in files or sha256_file(target) != digest:
            raise ValueError(f"Invalid frozen input {name}")
        files[target] = digest
    if not files:
        raise ValueError("Empty manifest")
    return files


def consume(root, bundles, out, inputs, script):
    cfg = root / "configs"
    approval = cfg / "TEST_OPENING.json"
    log = cfg / "TEST_CONSUMED.json"
    if log.exists() or out.exists() or not approval.is_file():
        raise PermissionError("No unused HC-08 authorization")
    data = json.loads(approval.read_text(encoding="utf-8"))
    if data.get("decision") != "HC-08" or not data.get("owner_statement") or not data.get("date"):
        raise PermissionError("Missing owner decision")
    for n in range(1, 6):
        manifest = cfg / f"FREEZE_v{n}.sha256"
        files = check_manifest(root, manifest, data["freeze"][str(n)])
    actual = sorted(p.resolve() for p in bundles.glob("*.bundle.json"))
    if (
        not actual
        or any(p not in files for p in actual)
        or sorted(data["bundle_ids"]) != [p.name.removesuffix(".bundle.json") for p in actual]
    ):
        raise ValueError("Unapproved bundle set")
    if (root / data["amendment"]).resolve() not in files or sha256_file(script) != data[
        "script_sha256"
    ]:
        raise ValueError("Missing amendment or evaluator mismatch")
    for file in ("redo", "requery"):
        path = root / data[file]
        if sha256_file(path) != data[file + "_sha256"]:
            raise ValueError("Missing prerequisite")
        report = json.loads(path.read_text())
        if file == "redo" and report.get("freeze_v5") != data["freeze"]["5"]:
            raise ValueError("Missing S-05")
        if file == "requery" and (report.get("review") != 0 or report.get("pairs") != 176):
            raise ValueError("S-11")
    record = dict(
        utc=datetime.now(UTC).isoformat(),
        user=getpass.getuser(),
        approval=sha256_file(approval),
        evaluator=sha256_file(script),
        inputs=inputs,
        output=str(out),
    )
    with log.open("x", encoding="utf-8") as f:
        json.dump(record, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    out.mkdir(parents=True, exist_ok=False)
    (out / "opening_log.json").write_bytes(log.read_bytes())
    return Unlock(log, sha256_file(log))


def require_test(key, table, unlock):
    row = table.get(case_key(*key))
    if (
        row is None
        or row.split != "TEST"
        or not isinstance(unlock, Unlock)
        or sha256_file(unlock.log) != unlock.digest
    ):
        raise SplitViolation("No active TEST authorization")
    return row
