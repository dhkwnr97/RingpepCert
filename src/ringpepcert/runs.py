"""On-disk state that links tool calls: case handles, the run index and idempotency keys.

The MCP server is stateless between requests (2026-07-28 spec): any process instance
must be able to answer any request, and a restarted server must return the same report
for the same ``run_id``. So nothing here lives in process memory.

Layout under ``state_dir``::

    cases/<case_handle>.json       validation record (manifest, roles, file hashes)
    runs/<run_id>.json             pointer to the run folder
    requests/<request_key>.json    (case_handle, bundle_id, request_id) -> run_id
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import RingpepCertError

_HANDLE_RE = re.compile(r"^case_[0-9a-f]{16}$")
_RUN_RE = re.compile(r"^run_[0-9]{8}_[0-9]{6}_[0-9a-f]{6}$")

# What reading a stored JSON file can raise when the file is damaged: I/O errors, text that
# is not UTF-8 or not JSON (both ValueError), and brackets nested too deeply for the parser.
_UNREADABLE = (OSError, ValueError, RecursionError)


def write_json_atomic(path: Path, payload: Any) -> None:
    """Write JSON through a temporary file in the same folder, then ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            # allow_nan=False: a bare NaN token is not JSON; a non-finite value here is a bug to surface.
            json.dump(payload, fh, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def canonical_digest(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def new_run_id(now: datetime) -> str:
    return f"run_{now:%Y%m%d_%H%M%S}_{secrets.token_hex(3)}"


class StateStore:
    def __init__(self, state_dir: Path):
        self.root = Path(state_dir)

    # ------------------------------------------------------------------ cases

    def save_case(self, record: dict[str, Any]) -> str:
        """Store a validation record and return its handle.

        The handle is a digest of the record, so the same inputs (same files, same
        hashes, same roles) always give the same handle and changed inputs give a new one.
        """
        handle = "case_" + canonical_digest(record)[:16]
        try:
            write_json_atomic(self.root / "cases" / f"{handle}.json", record)
        except OSError as exc:
            raise RingpepCertError(
                "output_not_writable",
                f"cannot write the state folder: {exc}",
                hint=f"Make {self.root} writable or set RINGPEPCERT_STATE_DIR to a writable folder.",
                path=str(self.root),
            ) from exc
        return handle

    def load_case(self, case_handle: str) -> dict[str, Any]:
        """Return the validation record stored for ``case_handle``.

        The handle is the digest of the record (see ``save_case``), so the record is
        checked against it: a file that cannot be read, is not a JSON object, or was
        changed after it was written no longer is the record this handle stands for, and
        is answered as ``unknown_handle``. Calling ``validate_case`` again writes it anew.
        """
        path = self.root / "cases" / f"{case_handle}.json"
        if not _HANDLE_RE.match(case_handle or "") or not path.is_file():
            raise RingpepCertError(
                "unknown_handle",
                f"no validated case is stored for handle {case_handle!r}",
                hint="Call validate_case on the input folder first and pass the case_handle it returns.",
            )
        try:
            record = read_json(path)
        except _UNREADABLE as exc:
            record, problem = None, f"cannot be read ({type(exc).__name__})"
        else:
            problem = "does not match the handle"
        if not isinstance(record, dict) or "case_" + canonical_digest(record)[:16] != case_handle:
            raise RingpepCertError(
                "unknown_handle",
                f"the stored record of handle {case_handle!r} {problem}",
                hint="Call validate_case on the input folder again and pass the case_handle it returns.",
                path=str(path),
            )
        return record

    # ------------------------------------------------------------------ runs

    @staticmethod
    def _request_key(case_handle: str, bundle_id: str | None, request_id: str | None) -> str:
        return canonical_digest({"case": case_handle, "bundle": bundle_id, "request": request_id})[
            :32
        ]

    def find_run(
        self, case_handle: str, bundle_id: str | None, request_id: str | None
    ) -> str | None:
        """Return the run registered for this exact request, if its folder still holds a result."""
        path = (
            self.root / "requests" / f"{self._request_key(case_handle, bundle_id, request_id)}.json"
        )
        if not path.is_file():
            return None
        try:
            run_id = read_json(path)["run_id"]
            run_dir = self.run_dir(run_id)
        except (RingpepCertError, KeyError, TypeError, *_UNREADABLE):
            # A damaged request or run record means "nothing to reuse": the caller computes
            # a new run, and register_run then writes both records again.
            return None
        return run_id if (run_dir / "result.json").is_file() else None

    def register_run(
        self,
        run_id: str,
        run_dir: Path,
        case_handle: str,
        bundle_id: str | None,
        request_id: str | None,
    ) -> None:
        write_json_atomic(
            self.root / "runs" / f"{run_id}.json",
            {
                "run_id": run_id,
                "run_dir": str(run_dir),
                "case_handle": case_handle,
                "bundle_id": bundle_id,
            },
        )
        write_json_atomic(
            self.root
            / "requests"
            / f"{self._request_key(case_handle, bundle_id, request_id)}.json",
            {"run_id": run_id},
        )

    def run_dir(self, run_id: str) -> Path:
        """Folder of a recorded run; ``unknown_run`` when it is not recorded, the record is
        damaged, or the folder is gone. Whether the folder holds a readable result is the
        caller's check (``find_run`` only looks for the file)."""
        path = self.root / "runs" / f"{run_id}.json"
        if not _RUN_RE.match(run_id or "") or not path.is_file():
            raise RingpepCertError(
                "unknown_run",
                f"no run is recorded with id {run_id!r}",
                hint="Use the run_id returned by analyze_case.",
            )
        try:
            stated = read_json(path)["run_dir"]
            if not isinstance(stated, str) or not stated.strip():
                # Path("") is the current folder, which exists: an empty entry would be
                # answered with whatever folder the server happens to run in.
                raise TypeError("run_dir is not a folder path")
            run_dir = Path(stated)
        except (KeyError, TypeError, *_UNREADABLE) as exc:
            # Not JSON, not an object, or no usable "run_dir": the record cannot say where
            # the run is, which for the caller is the same as an unknown run. Without this
            # the KeyError reached the MCP SDK and the user saw a tool error with no text.
            raise RingpepCertError(
                "unknown_run",
                f"the record of run {run_id!r} cannot be read ({type(exc).__name__})",
                # No new request_id is needed: find_run does not reuse a run whose record
                # is damaged, so the next analyze_case computes and records a new run.
                hint="Run analyze_case on the case again and use the run_id it returns; "
                "the damaged record is not reused.",
                path=str(path),
            ) from exc
        if not run_dir.is_dir():
            raise RingpepCertError(
                "unknown_run",
                f"the folder of run {run_id} no longer exists",
                hint="Run analyze_case again; the previous output folder was moved or deleted.",
                path=str(run_dir),
            )
        return run_dir
