"""Where the tool may read, where it keeps state, where it finds model bundles.

The MCP server restricts input paths to an allow-list because an LLM passes it paths
taken from chat text. The CLI is run by the user in their own shell and is not restricted.
Nothing here depends on MCP Roots (deprecated in the 2026-07-28 spec).

Allow-list of the server, in this order: the folders given as arguments and in
``RINGPEPCERT_ALLOWED_DIRS`` (either spelling of a Windows drive path, ``C:/x`` or
``/mnt/c/x``); if none of them is usable, those of the user's Downloads, Documents and
Desktop folders that exist (on Windows the shell is asked where they are). That default
can be empty; ``no_allowed_folder_notice`` gives the sentence to log in that case.
Nothing in this module raises for a bad or missing folder: a server that does not start
cannot tell the user which setting is wrong.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from .names import (
    ENV_ALLOWED_DIRS,
    ENV_BUNDLE_DIRS,
    ENV_LANG,
    ENV_OUTPUT_DIR,
    ENV_STATE_DIR,
    PACKAGE_NAME,
    TOOL_NAME,
)

SUPPORTED_LANGS = ("ko", "en")
DEFAULT_LANG = "ko"


@dataclass(frozen=True)
class Settings:
    allowed_roots: tuple[Path, ...] | None  # None = no restriction (CLI default)
    state_dir: Path
    bundle_dirs: tuple[Path, ...]  # built-in folder first
    lang: str
    output_root: Path | None = None  # None = write next to the input (<input>/ringpepcert_out)


def default_state_dir(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if sys.platform == "win32":
        base = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / TOOL_NAME
    base = env.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / PACKAGE_NAME


_DEFAULT_FOLDER_NAMES = ("Downloads", "Documents", "Desktop")
# KNOWNFOLDERID of the same three folders, in the same order (Windows SDK, knownfolders.h).
_KNOWN_FOLDER_IDS = (
    "374DE290-123F-4565-9164-39C4925E467B",  # FOLDERID_Downloads
    "FDD39AD0-238F-46AF-ADB4-6C85480369C7",  # FOLDERID_Documents
    "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",  # FOLDERID_Desktop
)


def _shell_known_folders() -> list[Path]:
    """Where the Windows shell keeps Downloads, Documents and Desktop. Never raises.

    The guess ``<home>/Desktop`` is wrong on many Windows profiles: OneDrive folder backup
    moves Desktop and Documents below ``<home>/OneDrive``, and a known folder can be
    redirected to any drive. The shell is the one place that knows, so it is asked with
    ``SHGetKnownFolderPath`` (shell32) through ``ctypes``. The string it returns is
    released with ``CoTaskMemFree`` (ole32) whether or not the call succeeded, as the
    contract of that function requires.

    Returns ``[]`` on every other platform and on any failure (no shell in a service
    account, a stripped Windows image, ``ctypes`` not available): the caller then keeps
    the home-based guess, and a server that cannot ask the shell still starts.
    """
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        import uuid

        get_path = ctypes.WinDLL("shell32").SHGetKnownFolderPath
        get_path.argtypes = [
            ctypes.c_void_p,  # REFKNOWNFOLDERID: pointer to the 16-byte GUID
            ctypes.c_uint32,  # DWORD dwFlags
            ctypes.c_void_p,  # HANDLE hToken; NULL = the current user
            ctypes.POINTER(ctypes.c_void_p),  # PWSTR *ppszPath
        ]
        get_path.restype = ctypes.c_long  # HRESULT; 0 is S_OK
        free = ctypes.WinDLL("ole32").CoTaskMemFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = None
    except Exception:
        return []

    found: list[Path] = []
    for text in _KNOWN_FOLDER_IDS:
        try:
            guid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)
            raw = ctypes.c_void_p()
            try:
                if get_path(ctypes.byref(guid), 0, None, ctypes.byref(raw)) == 0 and raw.value:
                    found.append(Path(ctypes.wstring_at(raw.value)))
            finally:
                free(raw)
        except Exception:  # one folder that cannot be asked for must not hide the others
            continue
    return found


def default_allowed_roots() -> tuple[Path, ...]:
    """Downloads, Documents and Desktop of the user: the ones that exist. Never raises.

    Candidates are ``<home>/<name>`` and, on Windows, the folders the shell reports (see
    ``_shell_known_folders``). Both are kept, because either can be the folder the user
    means; a folder named twice is listed once. The result can be empty (a Linux home
    without these folders): then no path is accepted until a folder is configured, and
    ``no_allowed_folder_notice`` gives the text that says so.
    """
    try:
        home: Path | None = Path.home()
    except (RuntimeError, OSError):  # the home folder cannot be determined
        home = None
    candidates = [home / name for name in _DEFAULT_FOLDER_NAMES] if home is not None else []
    candidates.extend(_shell_known_folders())
    found: list[Path] = []
    for folder in candidates:
        try:
            if folder.is_dir():
                found.append(folder.resolve())
        except (OSError, RuntimeError, ValueError):
            continue
    return tuple(dict.fromkeys(found))


def builtin_bundle_dir() -> Path:
    return Path(str(resources.files(PACKAGE_NAME) / "data" / "bundles"))


def _split_dirs(text: str | None, *, pathsep: str | None = None) -> list[str]:
    """Entries of a folder list from an environment variable, split at ``os.pathsep``.

    Where the separator is ``:`` (Linux, WSL) a Windows spelling such as ``C:/data`` or
    ``C:\\data`` would be cut at its drive colon. So a part that is a single letter is
    joined again with the part after it when that part starts with a slash or a backslash.
    The price: a relative one-letter folder followed by an absolute one (``a:/x``) is read
    as a drive path; a relative entry has no meaning in these lists anyway.
    ``pathsep`` is an argument so that both platforms can be tested on one machine.
    """
    if not text:
        return []
    separator = os.pathsep if pathsep is None else pathsep
    parts = [p.strip().strip('"') for p in text.split(separator)]
    if separator == ":":
        joined: list[str] = []
        for part in parts:
            previous = joined[-1] if joined else ""
            if len(previous) == 1 and previous.isalpha() and part[:1] in ("\\", "/"):
                joined[-1] = f"{previous}:{part}"
            else:
                joined.append(part)
        parts = joined
    return [part for part in parts if part]


def _usable(entry: str) -> bool:
    """False for blanks and for placeholders a host left unexpanded, e.g. ``${user_config.allowed_directories}``."""
    text = entry.strip()
    return bool(text) and not text.startswith("${")


def _resolved(entry: str) -> Path | None:
    """Absolute form of a configured folder, or ``None`` when the text cannot be resolved.

    The entry gets the same Windows <-> WSL spelling translation as a path typed by the
    user (``io.paths.translate_path_text``). Without it a server started under WSL with
    ``C:/data`` configured would allow a folder literally named ``C:`` below its working
    directory and refuse the user's ``C:/data/case``, which is read as ``/mnt/c/data/case``.
    """
    # Imported here and not at the top: io.paths imports this module for ``Settings``.
    from .io.paths import translate_path_text

    try:
        text = translate_path_text(entry.strip(), windows=os.name == "nt")
        return Path(os.path.expanduser(text)).resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def how_to_allow_a_folder() -> str:
    """The clause that names the setting; shared by every message about allowed folders."""
    return (
        f"add the folder to the environment variable {ENV_ALLOWED_DIRS} (in the Claude Desktop "
        'extension: the "Allowed folders" setting) and restart the server'
    )


def no_allowed_folder_notice(settings: Settings) -> str | None:
    """Text for the start-up log when paths are restricted and no folder is allowed, else ``None``.

    That state arises when no folder was configured (or no configured entry could be
    used) and none of Downloads, Documents and Desktop exists for the user. Every path is
    then refused, so the server says it once when it starts instead of leaving the user to
    find out from the first refusal.
    """
    if settings.allowed_roots is None or settings.allowed_roots:
        return None
    return (
        "No folder is allowed: no usable folder was configured and none of the Downloads, "
        "Documents and Desktop folders exists for this user, so every path will be refused. "
        f"To allow a folder, {how_to_allow_a_folder()}."
    )


def load_settings(
    *,
    restrict_paths: bool,
    allow_dirs: Sequence[str] = (),
    state_dir: str | None = None,
    bundle_dirs: Sequence[str] = (),
    lang: str | None = None,
    output_dir: str | None = None,
    env: Mapping[str, str] | None = None,
) -> Settings:
    env = os.environ if env is None else env

    roots: tuple[Path, ...] | None
    if restrict_paths:
        listed = [*allow_dirs, *_split_dirs(env.get(ENV_ALLOWED_DIRS))]
        # Unresolvable entries are kept out rather than failing start-up: a server that
        # cannot start cannot tell the user which setting is wrong.
        resolved = [p for p in (_resolved(d) for d in listed if _usable(d)) if p is not None]
        roots = tuple(dict.fromkeys(resolved)) or default_allowed_roots()
    else:
        roots = None

    # An unexpanded host placeholder must not become a folder literally named "${...}".
    given_state = next((t for t in (state_dir, env.get(ENV_STATE_DIR)) if t and _usable(t)), None)
    state = Path(os.path.expanduser(given_state or str(default_state_dir(env))))
    listed_bundles = (*bundle_dirs, *_split_dirs(env.get(ENV_BUNDLE_DIRS)))
    extra = [Path(os.path.expanduser(d)) for d in listed_bundles if _usable(d)]
    out = output_dir or env.get(ENV_OUTPUT_DIR)
    chosen_lang = (lang or env.get(ENV_LANG) or DEFAULT_LANG).lower()
    if chosen_lang not in SUPPORTED_LANGS:
        chosen_lang = DEFAULT_LANG
    return Settings(
        allowed_roots=roots,
        state_dir=state,
        bundle_dirs=(builtin_bundle_dir(), *extra),
        lang=chosen_lang,
        output_root=_resolved(out) if out and _usable(out) else None,
    )
