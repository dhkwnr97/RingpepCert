"""Find, read and check model bundles.

A model bundle is one ``<bundle_id>.bundle.json`` file. If the folder also holds a
``SHA256SUMS`` file, that file vouches for the folder: every bundle in it must be listed
there with the SHA-256 of its content. A bundle that is not listed, or whose digest
differs, was added or edited after release and is refused. The presence of the file is
the switch, not what could be parsed from it: an empty or damaged ``SHA256SUMS`` refuses
the folder's bundles instead of silently switching the check off.

``SHA256SUMS`` guards against accidental edits (an editor, a sync tool, a bad unzip). It
is not a security boundary: whoever can write the folder can rewrite the list too, and a
folder without the file is not checked at all. ``bundle_kind`` and ``label_basis`` are
taken from the bundle file as written, so bundles in extra folders
(``RINGPEPCERT_BUNDLE_DIRS``) are trusted as labelled by whoever configured the folder.

A refused file never stops the tool: ``list_bundles`` leaves it out, ``rejected_bundles``
returns it with its error, and ``get_bundle`` raises that error when the file is asked
for by id.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from pydantic import ValidationError

from ..contracts import Bundle, BundleRef, ErrorItem
from ..errors import RingpepCertError
from ..settings import Settings

BUNDLE_SUFFIX = ".bundle.json"
SUMS_NAME = "SHA256SUMS"

# Default choice between compatible bundles of different kinds: the most released first.
KIND_ORDER: tuple[str, ...] = (
    "frozen_release",
    "provisional_dev",
    "baseline_b2_dev",
    "synthetic_fixture",
)

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_MAX_SCHEMA_PROBLEMS = 3  # a broken bundle can fail in dozens of places; the first few are enough


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sums_error(sums: Path, bundle_name: str, problem: str) -> RingpepCertError:
    return RingpepCertError(
        "bundle_invalid",
        f"{SUMS_NAME} in {sums.parent} {problem}, so model bundle {bundle_name} cannot be checked",
        hint=f"Restore {SUMS_NAME} from the release, or write it again as UTF-8 text with one "
        "'<sha256>  <file name>' line per bundle. Delete it only if the folder's bundles "
        "should load unchecked.",
        path=str(sums),
    )


def _registered_digests(folder: Path, bundle_name: str) -> dict[str, str] | None:
    """Digests listed in the folder's ``SHA256SUMS``; ``None`` when there is no such file.

    Line format of ``sha256sum``: 64 hex digits, white space, an optional ``*`` (binary
    mode), the file name. Blank lines and lines starting with ``#`` are skipped. Any other
    line is an error, because a list that cannot be read in full cannot vouch for the
    folder. ``utf-8-sig`` drops a byte order mark (Notepad writes one); without that the
    mark became part of the first digest and the first listed bundle was refused.
    """
    sums = folder / SUMS_NAME
    if not sums.is_file():
        return None
    try:
        text = sums.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise _sums_error(sums, bundle_name, f"cannot be read as UTF-8 text ({exc})") from exc
    out: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split(None, 1)
        if len(parts) != 2 or not _SHA256_RE.match(parts[0]):
            raise _sums_error(
                sums, bundle_name, f"has a line that is not '<sha256>  <file name>' (line {number})"
            )
        name = parts[1].strip().removeprefix("*")
        digest = parts[0].lower()
        if out.setdefault(name, digest) != digest:
            raise _sums_error(sums, bundle_name, f"lists {name} with two different digests")
    return out


def _schema_problem(exc: ValidationError) -> str:
    """The first few schema errors as ``field: what is wrong``, without the input echo."""
    errors = exc.errors()
    shown = [
        f"{'.'.join(str(part) for part in err['loc']) or 'bundle'}: {err['msg']}"
        for err in errors[:_MAX_SCHEMA_PROBLEMS]
    ]
    more = len(errors) - len(shown)
    return "; ".join(shown) + (f" (and {more} more)" if more > 0 else "")


def load_bundle(path: Path) -> tuple[Bundle, str]:
    """Read one bundle file; return the bundle and the SHA-256 of the file content.

    Errors: ``bundle_missing`` when there is no such file; ``bundle_invalid`` for every
    other refusal (unreadable file, ``SHA256SUMS`` check, not JSON, schema, file name).
    """
    try:
        # Normalise line endings before hashing so a Windows checkout with CRLF gives
        # the same digest as the released file.
        data = path.read_bytes().replace(b"\r\n", b"\n")
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise RingpepCertError(
            "bundle_missing",
            f"cannot read model bundle: {exc}",
            hint=f"Check that {path} exists and is readable, or omit bundle_id to use the default.",
            path=str(path),
        ) from exc
    except OSError as exc:
        # The file is there, so "not installed" would be the wrong message.
        raise RingpepCertError(
            "bundle_invalid",
            f"model bundle {path.name} exists but cannot be read: {exc}",
            hint=f"Make {path} a readable file, or remove it from the bundle folder.",
            path=str(path),
        ) from exc
    digest = _sha256_bytes(data)
    registered = _registered_digests(path.parent, path.name)
    expected = None if registered is None else registered.get(path.name)
    if registered is not None and expected is None:
        # A folder that carries SHA256SUMS vouches for its files; one it does not list was added later.
        raise RingpepCertError(
            "bundle_invalid",
            f"model bundle {path.name} is not listed in {SUMS_NAME} of its folder",
            hint=f"Add the bundle's SHA-256 to {SUMS_NAME}, or keep the bundle in a separate folder "
            "(RINGPEPCERT_BUNDLE_DIRS).",
            path=str(path),
        )
    if expected is not None and expected != digest:
        raise RingpepCertError(
            "bundle_invalid",
            f"model bundle {path.name} does not match its registered SHA-256",
            hint="Reinstall the tool or download the bundle again; do not edit bundle files.",
            path=str(path),
        )
    try:
        bundle = Bundle.model_validate(json.loads(data.decode("utf-8")))
    except ValidationError as exc:
        problem = _schema_problem(exc)
    except RecursionError:
        # json raises this (not ValueError) for brackets nested thousands deep.
        problem = "the JSON is nested too deeply"
    except ValueError as exc:  # not UTF-8, not JSON
        problem = str(exc)
    else:
        problem = None
    if problem is not None:
        raise RingpepCertError(
            "bundle_invalid",
            f"model bundle {path.name} is not a valid bundle: {problem}",
            hint="Replace the file with the released bundle; a bundle is not meant to be edited by hand.",
            path=str(path),
        )
    if path.name != bundle.bundle_id + BUNDLE_SUFFIX:
        raise RingpepCertError(
            "bundle_invalid",
            f"file name {path.name} does not match bundle_id {bundle.bundle_id!r}",
            hint=f"Rename the file to {bundle.bundle_id}{BUNDLE_SUFFIX}.",
            path=str(path),
        )
    return bundle, digest


def _scan(
    settings: Settings,
) -> tuple[list[tuple[Bundle, str, Path]], list[tuple[Path, ErrorItem]]]:
    """Load every ``*.bundle.json`` of the configured folders once: ``(accepted, refused)``.

    Each file is isolated: whatever goes wrong while reading one file is recorded for
    that file and the scan goes on, so one bad file cannot hide the other bundles.
    """
    found: list[tuple[Bundle, str, Path]] = []
    rejected: list[tuple[Path, ErrorItem]] = []
    seen_ids: set[str] = set()
    seen_folders: set[Path] = set()
    for folder in settings.bundle_dirs:
        if folder in seen_folders:
            continue
        seen_folders.add(folder)
        try:
            paths = sorted(folder.glob("*" + BUNDLE_SUFFIX)) if folder.is_dir() else []
        except OSError:
            continue  # a folder that cannot be listed holds no usable bundle
        for path in paths:
            try:
                bundle, digest = load_bundle(path)
            except RingpepCertError as exc:
                rejected.append((path, exc.item))
                continue
            except Exception as exc:  # the isolation promise covers failures nobody foresaw
                rejected.append(
                    (
                        path,
                        ErrorItem(
                            code="bundle_invalid",
                            message=f"model bundle {path.name} could not be loaded "
                            f"({type(exc).__name__}: {exc})",
                            hint="Replace the file with the released bundle, or remove it from the "
                            "bundle folder.",
                            path=str(path),
                        ),
                    )
                )
                continue
            if bundle.bundle_id not in seen_ids:
                seen_ids.add(bundle.bundle_id)
                found.append((bundle, digest, path))
    return found, rejected


def list_bundles(settings: Settings) -> list[tuple[Bundle, str, Path]]:
    """All readable bundles in the configured folders, built-in folder first.

    When two folders hold a bundle with the same id, the first folder wins. A refused
    file is left out here so that one bad file cannot stop the tool from starting; it is
    returned by ``rejected_bundles`` and raised by ``get_bundle`` when asked for by id.
    """
    return _scan(settings)[0]


def rejected_bundles(settings: Settings) -> list[tuple[Path, ErrorItem]]:
    """Every ``*.bundle.json`` file that was refused, with the error that refused it.

    Folder order as in ``list_bundles``, files by name within a folder. The caller shows
    these to the user: a bundle that silently disappears reads as "this engine is not
    covered", which is the wrong diagnosis for a damaged or hand-edited file.
    """
    return _scan(settings)[1]


def compatibility(
    bundle: Bundle,
    *,
    engine: str,
    condition: str,
    has_summaries: bool,
    has_closures: bool,
    has_full_data: bool,
) -> str | None:
    """Return ``None`` if the bundle covers this case, else one sentence saying why not."""
    if engine not in bundle.engines:
        return f"bundle covers engine(s) {', '.join(bundle.engines)}; this case is {engine}"
    if "*" not in bundle.conditions and condition not in bundle.conditions:
        return (
            f"bundle covers condition(s) {', '.join(bundle.conditions)}; this case is {condition}"
        )
    available = {
        "poses": True,
        "summaries": has_summaries,
        "closures": has_closures,
        "full_data_sample_0": has_full_data,
    }
    lacking = [name for name in bundle.required_inputs if not available[name]]
    if lacking:
        return f"bundle needs input(s) the case does not provide: {', '.join(lacking)}"
    return None


def bundle_refs(
    settings: Settings,
    *,
    engine: str,
    condition: str,
    has_summaries: bool,
    has_closures: bool,
    has_full_data: bool,
) -> list[BundleRef]:
    refs = []
    for bundle, _digest, _path in list_bundles(settings):
        why = compatibility(
            bundle,
            engine=engine,
            condition=condition,
            has_summaries=has_summaries,
            has_closures=has_closures,
            has_full_data=has_full_data,
        )
        refs.append(
            BundleRef(
                bundle_id=bundle.bundle_id,
                bundle_kind=bundle.bundle_kind,
                label_basis=bundle.label_basis,
                engines=bundle.engines,
                compatible=why is None,
                why_not=why,
                notice=bundle.notice,
            )
        )
    return refs


def choose_bundle(bundle_id: str | None, refs: list[BundleRef]) -> str | None:
    """Pick the bundle to use.

    With an explicit id: that bundle if it is installed and compatible; ``bundle_missing``
    or ``incompatible_bundle`` otherwise. (A file that was refused is not in ``refs``;
    ``get_bundle`` tells a refused file from an absent one.)

    Without an id, among the compatible bundles:

    1. the most released kind wins, in ``KIND_ORDER``
       (frozen_release > provisional_dev > baseline_b2_dev > synthetic_fixture);
    2. within that kind, the smallest ``bundle_id`` in plain string order.

    Rule 2 only makes the choice independent of the order in which bundles were found. It
    is not "the newest": ids are compared as text, so ``rpc-v10`` comes before ``rpc-v2``
    and ``rpc-v1`` before both. The caller therefore has to say when rule 2 decided:
    ``same_kind_alternatives`` returns the bundles that were passed over, and the user can
    select one of them with ``bundle_id``.

    ``None`` means no bundle is compatible, and the caller runs evidence-only.
    """
    if bundle_id is not None:
        match = next((r for r in refs if r.bundle_id == bundle_id), None)
        if match is None:
            installed = ", ".join(r.bundle_id for r in refs) or "none"
            raise RingpepCertError(
                "bundle_missing",
                f"model bundle {bundle_id!r} is not installed",
                hint=f"Installed bundles: {installed}. Omit bundle_id to use the default.",
            )
        if not match.compatible:
            raise RingpepCertError(
                "incompatible_bundle",
                f"model bundle {bundle_id!r} cannot score this case: {match.why_not}",
                hint="Omit bundle_id to let the tool choose, or use a bundle built for this engine.",
            )
        return bundle_id
    compatible = sorted(
        (r for r in refs if r.compatible),
        key=lambda r: (KIND_ORDER.index(r.bundle_kind), r.bundle_id),
    )
    return compatible[0].bundle_id if compatible else None


def same_kind_alternatives(refs: list[BundleRef], chosen_id: str | None) -> list[str]:
    """Ids of the other compatible bundles that have the chosen bundle's kind, sorted.

    Non-empty exactly when ``choose_bundle(None, refs)`` had to fall back on the id order
    (rule 2 of its docstring), or when the caller picked one of several such bundles by
    id. Empty when ``chosen_id`` is ``None`` or is not in ``refs``. Bundles of another
    kind and incompatible bundles are never returned: the kind order already explains the
    first, and the second cannot be selected.
    """
    chosen = next((r for r in refs if r.bundle_id == chosen_id), None)
    if chosen is None:
        return []
    return sorted(
        r.bundle_id
        for r in refs
        if r.compatible and r.bundle_kind == chosen.bundle_kind and r.bundle_id != chosen.bundle_id
    )


def get_bundle(settings: Settings, bundle_id: str) -> tuple[Bundle, str]:
    """The installed bundle with this id and its SHA-256.

    If no accepted bundle has the id but a file ``<bundle_id>.bundle.json`` was refused,
    the error of that refusal is raised (``bundle_invalid`` with its own hint), so the
    user learns that the file is damaged instead of "not installed". ``bundle_missing``
    is raised only when no such file exists in any bundle folder.
    """
    found, rejected = _scan(settings)
    for bundle, digest, _path in found:
        if bundle.bundle_id == bundle_id:
            return bundle, digest
    for path, item in rejected:
        if path.name == bundle_id + BUNDLE_SUFFIX:
            raise RingpepCertError(item.code, item.message, hint=item.hint, path=item.path)
    installed = ", ".join(bundle.bundle_id for bundle, _digest, _path in found) or "none"
    refused = ""
    if rejected:
        names = ", ".join(path.name for path, _item in rejected)
        refused = f" Bundle file(s) that were refused: {names}."
    raise RingpepCertError(
        "bundle_missing",
        f"model bundle {bundle_id!r} is not installed",
        hint=f"Installed bundles: {installed}. Omit bundle_id to use the default bundle, or pass "
        f"one of the ids validate_case lists.{refused}",
    )
