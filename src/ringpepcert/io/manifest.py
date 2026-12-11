"""Read ``case.json`` and the roles it declares.

A manifest names its files relative to its own folder. ``resolve_reference`` is the one
place that turns such a reference into a path; ``case.py`` uses it too, so a manifest
built in memory by discovery and a manifest restored from a stored record are checked
by the same rule.
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath, PureWindowsPath

from pydantic import ValidationError

from ..contracts import CaseManifest, Roles
from ..errors import RingpepCertError
from .paths import is_inside

# A case.json or roles.json is a few kB. The cap stops a mistaken path (for example a
# Protenix full_data file, up to 186 MB) from being parsed as a manifest.
_MAX_JSON_BYTES = 5 * 1024 * 1024
_REFERENCE_HINT = (
    "Use file paths relative to the folder of case.json and keep the files inside that folder."
)


def _invalid(message: str, *, hint: str, path: Path | None = None) -> RingpepCertError:
    return RingpepCertError(
        "manifest_invalid", message, hint=hint, path=str(path) if path is not None else None
    )


def normalize_reference(ref: str, *, field: str) -> PurePosixPath:
    """Lexical check of one relative file reference; returns it in normalised posix form.

    Rules (the same on every platform, so a manifest means the same thing everywhere):
    backslashes are separators; an absolute path, a drive letter, a leading ``~`` or an
    empty reference is rejected; ``.`` is dropped; ``..`` removes the component before
    it and is rejected when there is none (the reference would leave the base folder).
    The normalised form is also the key under which the file's hash is recorded.
    """
    if not isinstance(ref, str) or not ref.strip() or "\x00" in ref:
        raise _invalid(f"{field}: empty file reference", hint=_REFERENCE_HINT)
    unified = ref.replace("\\", "/")
    if unified.startswith("/") or unified.startswith("~") or PureWindowsPath(ref).drive:
        raise _invalid(
            f"{field}: {ref!r} is an absolute path; only relative paths are accepted",
            hint=_REFERENCE_HINT,
        )
    parts: list[str] = []
    for part in unified.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                raise _invalid(
                    f"{field}: {ref!r} points outside the folder of the manifest",
                    hint=_REFERENCE_HINT,
                )
            parts.pop()
            continue
        parts.append(part)
    if not parts:
        raise _invalid(f"{field}: {ref!r} does not name a file", hint=_REFERENCE_HINT)
    return PurePosixPath(*parts)


def resolve_reference(base_dir: Path, ref: str, *, field: str) -> Path:
    """Path of a manifest reference, guaranteed to stay inside ``base_dir``.

    After the lexical check the path is resolved once more against the file system, so
    a symbolic link inside the case folder that points elsewhere is rejected as well.
    The file does not have to exist. The returned path is ``base_dir`` joined with the
    normalised reference (not the resolved form), so messages show the folder the user gave.
    """
    relative = normalize_reference(ref, field=field)
    candidate = Path(base_dir).joinpath(*relative.parts)
    try:
        real = candidate.resolve(strict=False)
        base_real = Path(base_dir).resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise _invalid(
            f"{field}: {ref!r} cannot be resolved ({exc})", hint=_REFERENCE_HINT, path=candidate
        ) from exc
    if not is_inside(real, base_real):
        raise _invalid(
            f"{field}: {ref!r} resolves outside the folder of the manifest (symbolic link?)",
            hint="Copy the file into the case folder instead of linking to it.",
            path=candidate,
        )
    return candidate


def _read_json(path: Path, *, what: str) -> object:
    """Parse a small JSON file (UTF-8, BOM tolerated). ``what`` names the file in messages."""
    try:
        if path.stat().st_size > _MAX_JSON_BYTES:
            raise _invalid(
                f"{path.name} is too large to be a {what}",
                hint="Point to the folder that holds the five pose files, or to its case.json.",
                path=path,
            )
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError as exc:
        raise RingpepCertError(
            "path_not_found",
            f"the {what} {path} does not exist",
            hint="Check the spelling of the file name, or restore the file.",
            path=str(path),
        ) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise _invalid(
            f"cannot read the {what} {path.name}: {exc}",
            hint="Save the file as UTF-8 text and make sure it is readable.",
            path=path,
        ) from exc
    try:
        return json.loads(text)
    except (ValueError, RecursionError) as exc:
        where = (
            f" (line {exc.lineno}, column {exc.colno})"
            if isinstance(exc, json.JSONDecodeError)
            else ""
        )
        detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
        raise _invalid(
            f"{path.name} is not valid JSON{where}: {detail}",
            hint=f"Fix the JSON syntax of the {what} at the reported position.",
            path=path,
        ) from exc


def summarize_validation_error(exc: ValidationError, *, limit: int = 3) -> str:
    """The first ``limit`` pydantic errors as ``field: message``, joined by ``; ``."""
    errors = exc.errors()
    lines = []
    for err in errors[:limit]:
        loc = ".".join(str(part) for part in err.get("loc", ())) or "(whole file)"
        lines.append(f"{loc}: {err.get('msg', 'invalid')}")
    if len(errors) > limit:
        lines.append(f"(+{len(errors) - limit} more)")
    return "; ".join(lines)


def load_manifest(path: Path) -> tuple[CaseManifest, Path]:
    """Read and validate a ``case.json``. Returns the manifest and its base folder.

    JSON syntax errors, schema errors and file references that are absolute or leave the
    base folder all raise ``manifest_invalid``. Whether the referenced files exist is
    checked later by ``load_case``.
    """
    path = Path(path)
    payload = _read_json(path, what="case manifest")
    if not isinstance(payload, dict):
        raise _invalid(
            f"{path.name} must hold one JSON object",
            hint='Write the manifest as {"schema_version": "ringpepcert.case.v1", "case_id": ..., '
            '"engine": ..., "poses": [five mmCIF paths]}.',
            path=path,
        )
    try:
        manifest = CaseManifest.model_validate(payload)
    except ValidationError as exc:
        raise _invalid(
            f"{path.name}: {summarize_validation_error(exc)}",
            hint="Fix the listed field(s) of case.json; case_id, engine and poses are required.",
            path=path,
        ) from exc

    base_dir = path.parent
    for i, ref in enumerate(manifest.poses):
        resolve_reference(base_dir, ref, field=f"poses[{i}]")
    for i, ref in enumerate(manifest.summaries or []):
        resolve_reference(base_dir, ref, field=f"summaries[{i}]")
    if manifest.full_data_sample_0 is not None:
        resolve_reference(base_dir, manifest.full_data_sample_0, field="full_data_sample_0")
    if manifest.config is not None:
        resolve_reference(base_dir, manifest.config, field="config")
    if isinstance(manifest.roles, str):
        resolve_reference(base_dir, manifest.roles, field="roles")
    return manifest, base_dir


def load_roles(manifest: CaseManifest, base_dir: Path) -> Roles | None:
    """Roles declared by the manifest: inline, from a roles JSON file, or ``None``.

    A roles file that cannot be read or parsed is ``manifest_invalid`` (``path_not_found``
    when it is missing); one that parses but breaks the roles schema is ``roles_invalid``,
    because the user can then answer by passing the chain ids directly.
    """
    declared = manifest.roles
    if declared is None:
        return None
    if isinstance(declared, Roles):
        return declared
    path = resolve_reference(base_dir, declared, field="roles")
    payload = _read_json(path, what="roles file")
    try:
        return Roles.model_validate(payload)
    except ValidationError as exc:
        raise RingpepCertError(
            "roles_invalid",
            f"{path.name}: {summarize_validation_error(exc)}",
            hint="Fix the roles file, or pass peptide_chains and receptor_chains directly.",
            path=str(path),
        ) from exc
