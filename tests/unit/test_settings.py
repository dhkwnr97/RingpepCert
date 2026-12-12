"""settings.py: allowed folders, state folder, bundle folders, language, output folder.

Every call passes its own ``env`` mapping and state folder, so the results do not depend
on the variables of the shell that runs the tests or on the real home folder.
"""

from __future__ import annotations

import ctypes
import os
import sys
import uuid
from pathlib import Path

import pytest

from ringpepcert import settings as settings_module
from ringpepcert.io.paths import resolve_allowed, translate_path_text
from ringpepcert.names import (
    ENV_ALLOWED_DIRS,
    ENV_BUNDLE_DIRS,
    ENV_LANG,
    ENV_OUTPUT_DIR,
    ENV_STATE_DIR,
)
from ringpepcert.settings import (
    Settings,
    _shell_known_folders,
    _split_dirs,
    builtin_bundle_dir,
    default_allowed_roots,
    default_state_dir,
    load_settings,
    no_allowed_folder_notice,
)

PLACEHOLDER = "${user_config.allowed_directories}"


def _load(tmp_path: Path, *, restrict_paths: bool = False, **kwargs: object) -> Settings:
    kwargs.setdefault("env", {})
    kwargs.setdefault("state_dir", str(tmp_path / "state"))
    return load_settings(restrict_paths=restrict_paths, **kwargs)  # type: ignore[arg-type]


def _fake_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    home = tmp_path / "home café"
    for name in ("Downloads", "Desktop"):  # no Documents folder
        (home / name).mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    # On Windows the shell would add the real Desktop of whoever runs the tests.
    monkeypatch.setattr(settings_module, "_shell_known_folders", lambda: [])
    return home


def test_unrestricted_settings_have_no_allowed_roots(tmp_path: Path) -> None:
    settings = _load(
        tmp_path, allow_dirs=[str(tmp_path)], env={ENV_ALLOWED_DIRS: str(tmp_path / "x")}
    )
    assert settings.allowed_roots is None  # the CLI is not restricted, whatever is listed
    assert settings.state_dir == tmp_path / "state"
    assert settings.lang == "en"
    assert settings.output_root is None


def test_allow_dirs_and_environment_are_merged(tmp_path: Path) -> None:
    a, b, c = tmp_path / "a", tmp_path / "b café", tmp_path / "c"
    env = {ENV_ALLOWED_DIRS: os.pathsep.join([str(b), f'"{c}"', str(a)])}
    settings = _load(tmp_path, restrict_paths=True, allow_dirs=[str(a)], env=env)
    # Arguments first, then the environment; duplicates once; quotes around an entry dropped.
    assert settings.allowed_roots == (a.resolve(), b.resolve(), c.resolve())

    only_env = _load(tmp_path, restrict_paths=True, env={ENV_ALLOWED_DIRS: str(b)})
    assert only_env.allowed_roots == (b.resolve(),)
    only_args = _load(tmp_path, restrict_paths=True, allow_dirs=[str(c), str(a)])
    assert only_args.allowed_roots == (c.resolve(), a.resolve())


def test_placeholder_token_and_blanks_are_ignored(tmp_path: Path) -> None:
    a = tmp_path / "a"
    env = {ENV_ALLOWED_DIRS: os.pathsep.join(["", "  ", PLACEHOLDER, str(a), ""])}
    settings = _load(
        tmp_path,
        restrict_paths=True,
        allow_dirs=["", "   ", PLACEHOLDER, f" {PLACEHOLDER}"],
        env=env,
    )
    assert settings.allowed_roots == (a.resolve(),)


def test_nothing_usable_falls_back_to_the_default_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = _fake_home(monkeypatch, tmp_path)
    expected = ((home / "Downloads").resolve(), (home / "Desktop").resolve())
    assert default_allowed_roots() == expected

    # A host that did not expand its placeholder must not end up with an allow-list that
    # holds a folder literally named "${...}", and not with an empty one either.
    settings = _load(
        tmp_path, restrict_paths=True, allow_dirs=[PLACEHOLDER, ""], env={ENV_ALLOWED_DIRS: " "}
    )
    assert settings.allowed_roots == expected
    assert _load(tmp_path, restrict_paths=True).allowed_roots == expected


def test_language_falls_back_to_english(tmp_path: Path) -> None:
    assert _load(tmp_path).lang == "en"
    assert _load(tmp_path, lang="en").lang == "en"
    assert _load(tmp_path, lang="EN").lang == "en"
    assert _load(tmp_path, lang="fr").lang == "en"
    assert _load(tmp_path, lang="${user_config.language}").lang == "en"
    assert _load(tmp_path, env={ENV_LANG: "en"}).lang == "en"
    assert _load(tmp_path, env={ENV_LANG: "xx"}).lang == "en"
    assert _load(tmp_path, lang="en", env={ENV_LANG: "en"}).lang == "en"  # the argument wins


def test_output_dir_argument_and_environment(tmp_path: Path) -> None:
    by_arg, by_env = tmp_path / "out arg", tmp_path / "out_env"
    assert _load(tmp_path).output_root is None
    assert _load(tmp_path, output_dir=str(by_arg)).output_root == by_arg.resolve()
    assert _load(tmp_path, env={ENV_OUTPUT_DIR: str(by_env)}).output_root == by_env.resolve()
    both = _load(tmp_path, output_dir=str(by_arg), env={ENV_OUTPUT_DIR: str(by_env)})
    assert both.output_root == by_arg.resolve()
    assert _load(tmp_path, env={ENV_OUTPUT_DIR: "${user_config.output_dir}"}).output_root is None
    assert _load(tmp_path, env={ENV_OUTPUT_DIR: ""}).output_root is None


def test_env_mapping_replaces_the_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The development wrapper exports RINGPEPCERT_OUTPUT_DIR; with env={} it must not leak in.
    monkeypatch.setenv(ENV_OUTPUT_DIR, str(tmp_path / "ambient out"))
    monkeypatch.setenv(ENV_LANG, "en")
    monkeypatch.setenv(ENV_ALLOWED_DIRS, str(tmp_path / "ambient allowed"))
    isolated = _load(tmp_path, restrict_paths=True, allow_dirs=[str(tmp_path)])
    assert isolated.output_root is None
    assert isolated.lang == "en"
    assert isolated.allowed_roots == (tmp_path.resolve(),)

    ambient = load_settings(restrict_paths=True, state_dir=str(tmp_path / "state"))
    assert ambient.output_root == (tmp_path / "ambient out").resolve()
    assert ambient.lang == "en"
    assert ambient.allowed_roots == ((tmp_path / "ambient allowed").resolve(),)


def test_state_dir_argument_environment_and_default(tmp_path: Path) -> None:
    by_arg, by_env, base = tmp_path / "arg", tmp_path / "env", tmp_path / "base"
    env = {ENV_STATE_DIR: str(by_env), "LOCALAPPDATA": str(base), "XDG_STATE_HOME": str(base)}
    assert load_settings(restrict_paths=False, state_dir=str(by_arg), env=env).state_dir == by_arg
    assert load_settings(restrict_paths=False, env=env).state_dir == by_env

    del env[ENV_STATE_DIR]
    expected = base / ("RingpepCert" if sys.platform == "win32" else "ringpepcert")
    assert default_state_dir(env) == expected
    assert load_settings(restrict_paths=False, env=env).state_dir == expected


def test_bundle_dirs_start_with_the_packaged_folder(tmp_path: Path) -> None:
    extra_arg, extra_env = tmp_path / "bundles arg", tmp_path / "bundles_env"
    settings = _load(tmp_path, bundle_dirs=[str(extra_arg)], env={ENV_BUNDLE_DIRS: str(extra_env)})
    assert settings.bundle_dirs == (builtin_bundle_dir(), extra_arg, extra_env)
    assert builtin_bundle_dir().parts[-3:] == ("ringpepcert", "data", "bundles")
    assert _load(tmp_path).bundle_dirs == (builtin_bundle_dir(),)


# --------------------------------------------------------------------------- default folders

FOLDERID_DOWNLOADS = "374DE290-123F-4565-9164-39C4925E467B"
FOLDERID_DOCUMENTS = "FDD39AD0-238F-46AF-ADB4-6C85480369C7"
FOLDERID_DESKTOP = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"
_E_FILE_NOT_FOUND = -2147024894  # HRESULT 0x80070002, what the real call answers for a bad id


class _FakeShell:
    """Stands in for ``ctypes.WinDLL``: shell32 and ole32 with the two functions that are used.

    ``answers`` maps a folder id to the text the shell returns, to ``None`` (the call
    fails with an HRESULT) or to an exception (the call itself raises). The fake keeps
    what it was asked and what was handed to ``CoTaskMemFree``.
    """

    def __init__(self, answers: dict[str, object]) -> None:
        self.answers = answers
        self.asked: list[tuple[str, int, object]] = []
        self.freed: list[int | None] = []
        self.buffers: list[ctypes.Array] = []  # keeps the returned strings alive

        def get_path(guid_ref: object, flags: int, token: object, out_ref: object) -> int:
            guid = str(uuid.UUID(bytes_le=bytes(guid_ref._obj))).upper()  # type: ignore[attr-defined]
            self.asked.append((guid, flags, token))
            answer = self.answers.get(guid)
            if isinstance(answer, Exception):
                raise answer
            if answer is None:
                return _E_FILE_NOT_FOUND
            buffer = ctypes.create_unicode_buffer(str(answer))
            self.buffers.append(buffer)
            out_ref._obj.value = ctypes.addressof(buffer)  # type: ignore[attr-defined]
            return 0

        def free(pointer: ctypes.c_void_p) -> None:
            self.freed.append(pointer.value)

        self.SHGetKnownFolderPath = get_path
        self.CoTaskMemFree = free

    def __call__(self, name: str) -> _FakeShell:  # ctypes.WinDLL("shell32") / ("ole32")
        assert name in ("shell32", "ole32")
        return self

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(ctypes, "WinDLL", self, raising=False)
        monkeypatch.setattr(sys, "platform", "win32")


def test_regression_default_roots_include_shell_known_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A OneDrive-backed profile: Desktop and Documents are not under the home folder.

    The home folder holds Downloads only. The shell reports Downloads (the same folder
    again), the moved Documents and Desktop, and nothing else. Expected by hand: the
    home guess gives Downloads; the shell adds Documents and Desktop; Downloads is
    listed once; a reported folder that does not exist is left out.
    """
    home = tmp_path / "home"
    downloads = home / "Downloads"
    documents = home / "OneDrive" / "Documents"
    desktop = home / "OneDrive" / "café desktop"  # localised name, with a space
    for folder in (downloads, documents, desktop):
        folder.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    reported = [downloads, documents, desktop, home / "OneDrive" / "gone"]
    monkeypatch.setattr(settings_module, "_shell_known_folders", lambda: reported)

    expected = (downloads.resolve(), documents.resolve(), desktop.resolve())
    assert default_allowed_roots() == expected
    settings = _load(tmp_path, restrict_paths=True, allow_dirs=[PLACEHOLDER])
    assert settings.allowed_roots == expected
    # The case folder on the moved Desktop is readable without any setting.
    case = desktop / "demo case"
    case.mkdir()
    assert resolve_allowed(str(case), settings) == case.resolve()


def test_shell_known_folders_windows_branch_with_a_fake_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The Windows branch, run on any platform against a fake ``ctypes.WinDLL``.

    Checked: each of the three folder ids is passed as its 16 GUID bytes in little-endian
    field order with flags 0 and no token; the returned wide string becomes a ``Path``;
    the pointer is released for every call, also when the call failed or raised; one
    folder that fails does not hide the other two.
    """
    downloads, desktop = tmp_path / "Downloads", tmp_path / "OneDrive" / "café desktop"
    shell = _FakeShell(
        {
            FOLDERID_DOWNLOADS: downloads,
            FOLDERID_DOCUMENTS: OSError("the shell is not available for this folder"),
            FOLDERID_DESKTOP: desktop,
        }
    )
    shell.install(monkeypatch)

    assert _shell_known_folders() == [downloads, desktop]
    assert shell.asked == [
        (FOLDERID_DOWNLOADS, 0, None),
        (FOLDERID_DOCUMENTS, 0, None),
        (FOLDERID_DESKTOP, 0, None),
    ]
    assert shell.freed == [
        ctypes.addressof(shell.buffers[0]),
        None,  # the call that raised: nothing was returned, the release still happens
        ctypes.addressof(shell.buffers[1]),
    ]

    # Every call answers with a failure code: no folder, three releases, no exception.
    failing = _FakeShell({})
    failing.install(monkeypatch)
    assert _shell_known_folders() == []
    assert failing.freed == [None, None, None]


def test_shell_known_folders_never_raise_and_are_inert_off_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if sys.platform != "win32":
        assert _shell_known_folders() == []  # not Windows: the shell is not asked at all
    else:
        real = _shell_known_folders()  # the real call on this PC
        assert len(real) <= 3 and all(isinstance(p, Path) and p.is_absolute() for p in real)

    def no_shell(name: str) -> object:
        raise OSError(f"{name} cannot be loaded")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "WinDLL", no_shell, raising=False)
    assert _shell_known_folders() == []
    # Windows claimed, but ctypes has no WinDLL at all (what Linux looks like).
    monkeypatch.delattr(ctypes, "WinDLL")
    assert _shell_known_folders() == []


def test_no_default_folder_gives_empty_roots_and_a_start_up_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A home without Downloads, Documents and Desktop (a Linux server account)."""
    home = tmp_path / "bare home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(settings_module, "_shell_known_folders", lambda: [])
    assert default_allowed_roots() == ()

    nothing = _load(tmp_path, restrict_paths=True)
    assert nothing.allowed_roots == ()  # restricted to nothing, not "unrestricted"
    notice = no_allowed_folder_notice(nothing)
    assert notice is not None
    assert "No folder is allowed" in notice
    assert ENV_ALLOWED_DIRS in notice and '"Allowed folders"' in notice

    # No notice when a folder is allowed, and none for the unrestricted CLI.
    assert (
        no_allowed_folder_notice(_load(tmp_path, restrict_paths=True, allow_dirs=[str(home)]))
        is None
    )
    assert no_allowed_folder_notice(_load(tmp_path)) is None

    # A home folder that cannot be determined must not stop the server either.
    def no_home(cls: type[Path]) -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", classmethod(no_home))
    assert default_allowed_roots() == ()


# --------------------------------------------------------------------------- other platform's spelling


def test_split_dirs_keeps_a_windows_drive_together_where_the_separator_is_a_colon() -> None:
    r"""``C:\data`` in a ``:``-separated list is one entry, not ``C`` and ``\data``.

    By hand, for ``C:\data\a:/home/u/b:D:/x y:"E:\q":rel:c`` split at ``:``:
    ``C`` + ``\data\a`` -> one entry; ``/home/u/b`` follows a long entry -> its own entry;
    ``D`` + ``/x y`` -> one entry; ``"E`` and ``\q"`` lose their quotes and join; ``rel``
    is longer than one letter -> its own entry; the last ``c`` has nothing after it.
    """
    text = 'C:\\data\\a:/home/u/b:D:/x y:"E:\\q":rel:c'
    assert _split_dirs(text, pathsep=":") == [
        "C:\\data\\a",
        "/home/u/b",
        "D:/x y",
        "E:\\q",
        "rel",
        "c",
    ]
    assert _split_dirs("/a:/b", pathsep=":") == ["/a", "/b"]  # plain POSIX list: unchanged
    # Where the separator is ";" (Windows) nothing is joined.
    assert _split_dirs("C:\\data;D;\\x; ;/mnt/c/y", pathsep=";") == [
        "C:\\data",
        "D",
        "\\x",
        "/mnt/c/y",
    ]
    assert _split_dirs(None) == [] and _split_dirs("") == []


def test_regression_allowed_dirs_accept_the_other_platform_spelling(tmp_path: Path) -> None:
    """A folder configured in the spelling of the other side of WSL is the same folder.

    Before the fix the entry was resolved as typed: under Linux ``C:\\data\\cases`` became
    a relative name below the working directory, and the user's ``C:\\data\\cases\\run1``
    (read as ``/mnt/c/data/cases/run1``) was refused. The expected root is computed with
    ``translate_path_text``, so the test means the same on both platforms.
    """
    windows = os.name == "nt"
    configured = "/mnt/c/data/cases" if windows else "C:\\data\\cases"
    same_side = "C:\\data\\cases" if windows else "/mnt/c/data/cases"
    expected = Path(same_side).resolve()
    assert Path(translate_path_text(configured, windows=windows)).resolve() == expected

    by_argument = _load(tmp_path, restrict_paths=True, allow_dirs=[configured])
    assert by_argument.allowed_roots == (expected,)
    other = tmp_path / "other"
    env = {ENV_ALLOWED_DIRS: os.pathsep.join([configured, str(other)])}
    by_environment = _load(tmp_path, restrict_paths=True, env=env)
    assert by_environment.allowed_roots == (expected, other.resolve())

    # Both spellings of a folder below it are accepted (it does not have to exist here).
    for settings in (by_argument, by_environment):
        for spelling in ("C:\\data\\cases\\run1", "/mnt/c/data/cases/run1"):
            resolved = resolve_allowed(spelling, settings, must_exist=False)
            assert resolved == expected / "run1"

    # The output folder setting goes through the same translation.
    assert _load(tmp_path, output_dir=configured).output_root == expected
