"""Turn a path typed by a user (or passed on by an LLM) into a checked ``Path``.

Two steps, kept apart on purpose:

* ``normalize_user_path`` is text handling only (quotes, ``~``, Windows <-> WSL spelling).
* ``resolve_allowed`` resolves the result and enforces the allow-list of the settings.

With an allow-list (the MCP server) a path must be absolute: a relative path would be
joined to the working directory of the server process, which the user neither sees nor
chooses. Without one (the CLI in the user's own shell) a relative path is resolved
against the working directory as any command-line tool does.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from ..errors import RingpepCertError
from ..settings import Settings, how_to_allow_a_folder

_DRIVE_RE = re.compile(r"^([A-Za-z]):(?:[\\/]+(.*))?$", re.DOTALL)  # C:\x\y, C:/x/y, C:
_MNT_RE = re.compile(r"^/mnt/([A-Za-z])(?:/+(.*))?$", re.DOTALL)  # /mnt/c/x/y, /mnt/c
_QUOTES = ('"', "'")


def strip_user_text(text: str) -> str:
    """Remove surrounding whitespace and one pair of matching quotes."""
    stripped = text.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in _QUOTES:
        stripped = stripped[1:-1].strip()
    return stripped


def translate_path_text(text: str, *, windows: bool) -> str:
    """Rewrite a path spelled for the other platform; any other text is returned unchanged.

    ``windows=False`` (Linux, WSL): ``C:\\x\\y`` and ``C:/x/y`` become ``/mnt/c/x/y``.
    ``windows=True``: ``/mnt/c/x/y`` becomes ``C:\\x\\y``.
    The platform is an argument so that both directions can be tested on one machine.
    """
    if windows:
        match = _MNT_RE.match(text)
        if match is None:
            return text
        rest = (match.group(2) or "").replace("/", "\\")
        return f"{match.group(1).upper()}:\\{rest}"
    match = _DRIVE_RE.match(text)
    if match is None:
        return text
    rest = (match.group(2) or "").replace("\\", "/")
    return f"/mnt/{match.group(1).lower()}/{rest}".rstrip("/")


def normalize_user_path(text: str) -> Path:
    """Path from user text: strip whitespace and quotes, expand ``~``, fix the platform spelling.

    Forward slashes are accepted on Windows (``pathlib`` treats them as separators).
    The result is not resolved and not checked; see ``resolve_allowed``.
    """
    cleaned = strip_user_text(text or "")
    if not cleaned or "\x00" in cleaned:
        raise RingpepCertError(
            "path_not_found",
            "no usable path was given",
            hint="Give the absolute path of the folder that holds the five pose files.",
        )
    cleaned = translate_path_text(cleaned, windows=os.name == "nt")
    return Path(os.path.expanduser(cleaned))


def is_inside(path: Path, root: Path) -> bool:
    """True when ``path`` is ``root`` or lies below it.

    Both arguments must already be resolved. The comparison is by path component after
    ``os.path.normcase``, so ``C:\\Data`` and ``c:\\data`` are the same folder on Windows
    and ``/a/bc`` is not inside ``/a/b``.
    """
    return Path(os.path.normcase(str(path))).is_relative_to(Path(os.path.normcase(str(root))))


def _resolved_roots(roots: Iterable[Path]) -> list[Path]:
    out: list[Path] = []
    for root in roots:
        try:
            out.append(Path(root).resolve(strict=False))
        except (OSError, RuntimeError, ValueError):
            continue
    return out


def _folder_identity(path: Path) -> tuple[int, int] | None:
    """``(device, inode)`` of an existing file-system object, or ``None``.

    ``None`` also for inode 0: some file systems report 0 for everything, and two
    different folders must never compare as the same one.
    """
    try:
        stat = os.stat(path)
    except (OSError, ValueError):
        return None
    return (stat.st_dev, stat.st_ino) if stat.st_ino else None


def _respelled_inside(path: Path, root: Path) -> Path | None:
    """``path`` rewritten below ``root`` when it lies in ``root`` under another letter case.

    Needed where ``os.path.normcase`` changes nothing but the file system ignores letter
    case: a Windows drive mounted in WSL (``/mnt/c``) and the default macOS volume. There
    ``/mnt/c/users/me/data`` and ``/mnt/c/Users/me/Data`` are one folder, ``Path.resolve``
    keeps whichever spelling was typed, and the lexical test of ``is_inside`` fails.

    Rule: let ``ancestor`` be the leading components of ``path``, as many as ``root`` has.
    The answer is yes only when ``ancestor`` and ``root`` are equal after case folding
    and are the same directory on disk (same device and inode).

    Why this cannot let a path out of the allowed folder: ``path`` is already resolved, so
    it holds no link and no ``..``, and its remaining components are looked up starting
    in ``ancestor``. If ``ancestor`` is the very directory ``root`` names, the same lookup
    from ``root`` reaches the same object, so the object lies inside ``root``. On a file
    system that distinguishes case, a second folder that differs only in case has its own
    inode and is refused; a spelling that does not exist has no inode and is refused.

    The path is returned in the spelling of ``root``, so that whatever ``resolve_allowed``
    returns is lexically inside an allowed folder as well.
    """
    depth = len(root.parts)
    if len(path.parts) < depth:
        return None
    ancestor = Path(*path.parts[:depth])
    if str(ancestor).casefold() != str(root).casefold():
        return None
    identity = _folder_identity(root)
    if identity is None or identity != _folder_identity(ancestor):
        return None
    return root.joinpath(*path.parts[depth:])


Purpose = Literal["input", "output"]


def _not_absolute(path: Path, purpose: Purpose) -> RingpepCertError:
    if purpose == "output":
        hint = (
            "Give output_dir as a full path (drive and all folders) inside the allowed folders, "
            "or omit output_dir."
        )
    else:
        hint = (
            "Ask the user for the full path of the folder (drive and all folders), for example "
            "C:\\Users\\<name>\\Downloads\\<folder>. A relative path cannot be used here: this "
            "server does not run in the user's folder."
        )
    return RingpepCertError(
        "path_not_found", f"{str(path)!r} is not an absolute path", hint=hint, path=str(path)
    )


def _not_allowed(resolved: Path, roots: list[Path], purpose: Purpose) -> RingpepCertError:
    """The refusal for a path outside the allowed folders, worded for what the path was for.

    With no allowed folder at all the hint must not say "move it into one of them": there
    is none. It says that no folder is allowed and names the setting that adds one.
    """
    listing = "; ".join(str(root) for root in roots)
    if purpose == "output":
        message = f"{resolved} is outside the folders this server may write to"
        if roots:
            hint = (
                f"Choose an output folder inside the allowed folders ({listing}) or omit "
                "output_dir."
            )
        else:
            hint = (
                "No folder is allowed on this server, so no output folder can be chosen. "
                f"Omit output_dir, or {how_to_allow_a_folder()}."
            )
    else:
        message = f"{resolved} is outside the folders this server may read"
        if roots:
            hint = (
                f"Allowed folders: {listing}. Move the input into one of them, or "
                f"{how_to_allow_a_folder()}."
            )
        else:
            hint = (
                "No folder is allowed on this server: no usable folder was configured and none "
                "of the Downloads, Documents and Desktop folders exists for this user. To allow "
                f"the folder of the input, {how_to_allow_a_folder()}."
            )
    return RingpepCertError("path_not_allowed", message, hint=hint, path=str(resolved))


def resolve_allowed(
    text: str, settings: Settings, *, must_exist: bool = True, purpose: Purpose = "input"
) -> Path:
    """Normalise, resolve and check a user path against ``settings.allowed_roots``.

    Order of checks:

    1. with an allow-list, the path must be absolute (``path_not_found`` otherwise). A
       relative path would be joined to the working directory of the server process, so
       the answer would depend on where the host happened to start the server, and the
       refusal would name a folder the user never typed;
    2. the path is resolved (symbolic links and ``..`` are followed);
    3. it is tested against the allowed folders (``path_not_allowed``). Resolving before
       this test is what stops ``allowed/../secret`` and a link inside an allowed folder
       that points outside;
    4. existence is tested last, so that the answer for a path outside the allowed
       folders does not depend on whether it exists.

    ``purpose`` only chooses the wording of a refusal: ``"input"`` for something to read,
    ``"output"`` for the ``output_dir`` of a run. The rule is the same for both.

    With an allow-list the returned path is lexically inside one of the allowed folders.
    Without one (``allowed_roots is None``) steps 1 and 3 are skipped.
    """
    path = normalize_user_path(text)
    restricted = settings.allowed_roots is not None
    if restricted and not path.is_absolute():
        raise _not_absolute(path, purpose)
    try:
        resolved = path.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise RingpepCertError(
            "path_not_found",
            f"the path cannot be resolved: {path} ({exc})",
            hint="Check the spelling and give an absolute path.",
            path=str(path),
        ) from exc

    if settings.allowed_roots is not None:
        roots = _resolved_roots(settings.allowed_roots)
        if not any(is_inside(resolved, root) for root in roots):
            respelled = None
            if os.name != "nt":  # on Windows normcase has already ignored the letter case
                candidates = (_respelled_inside(resolved, root) for root in roots)
                respelled = next((found for found in candidates if found is not None), None)
            if respelled is None:
                raise _not_allowed(resolved, roots, purpose)
            resolved = respelled

    if must_exist and not resolved.exists():
        raise RingpepCertError(
            "path_not_found",
            f"{resolved} does not exist",
            hint="Check the spelling and give an absolute path.",
            path=str(resolved),
        )
    return resolved
