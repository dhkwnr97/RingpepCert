"""User path handling: text normalisation and the allow-list."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ringpepcert.errors import RingpepCertError
from ringpepcert.io import paths as paths_module
from ringpepcert.io.paths import (
    _respelled_inside,
    is_inside,
    normalize_user_path,
    resolve_allowed,
    translate_path_text,
)
from ringpepcert.settings import Settings, load_settings, no_allowed_folder_notice


def _restricted(tmp_path: Path, *roots: Path) -> Settings:
    return load_settings(
        restrict_paths=True,
        allow_dirs=[str(root) for root in roots],
        state_dir=str(tmp_path / "state"),
        env={},
    )


def _code(excinfo: pytest.ExceptionInfo[RingpepCertError]) -> str:
    return excinfo.value.item.code


def test_translate_windows_spelling_to_wsl() -> None:
    assert translate_path_text("C:\\Users\\me\\My Data", windows=False) == "/mnt/c/Users/me/My Data"
    assert translate_path_text("D:/runs/case 1/", windows=False) == "/mnt/d/runs/case 1"
    assert translate_path_text("C:", windows=False) == "/mnt/c"
    # Not a drive path: left alone, including a relative path with backslashes.
    assert translate_path_text("/home/u/data", windows=False) == "/home/u/data"
    assert translate_path_text("sub\\folder", windows=False) == "sub\\folder"


def test_translate_wsl_spelling_to_windows() -> None:
    assert translate_path_text("/mnt/c/Users/me/My Data", windows=True) == "C:\\Users\\me\\My Data"
    assert translate_path_text("/mnt/f", windows=True) == "F:\\"
    # Forward slashes with a drive are already valid on Windows; other roots are not rewritten.
    assert translate_path_text("C:/Users/me", windows=True) == "C:/Users/me"
    assert translate_path_text("/mnt/data/x", windows=True) == "/mnt/data/x"


def test_normalize_strips_quotes_and_expands_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert normalize_user_path('  "~/data set"  ') == tmp_path / "data set"
    assert normalize_user_path("'relative dir'") == Path("relative dir")
    # Only one matching pair of quotes is removed.
    assert normalize_user_path('"it\'s"') == Path("it's")
    expected = Path("C:/x y") if os.name == "nt" else Path("/mnt/c/x y")
    assert normalize_user_path('"C:\\x y"') == expected
    with pytest.raises(RingpepCertError) as excinfo:
        normalize_user_path('  ""  ')
    assert _code(excinfo) == "path_not_found"


def test_resolve_allowed_inside_outside_and_dotdot_escape(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    inside = allowed / "case"
    outside = tmp_path / "other"
    lookalike = tmp_path / "allowed2"  # shares the text prefix of the allowed folder
    for folder in (inside, outside, lookalike):
        folder.mkdir(parents=True)
    settings = _restricted(tmp_path, allowed)

    assert resolve_allowed(str(inside), settings) == inside.resolve()
    assert resolve_allowed(str(allowed), settings) == allowed.resolve()

    for bad in (outside, allowed / ".." / "other", lookalike, inside / ".." / ".." / "other"):
        with pytest.raises(RingpepCertError) as excinfo:
            resolve_allowed(str(bad), settings)
        assert _code(excinfo) == "path_not_allowed"
        hint = excinfo.value.item.hint or ""
        assert str(allowed.resolve()) in hint
        assert "RINGPEPCERT_ALLOWED_DIRS" in hint
        assert "Allowed folders" in hint

    # Outside wins over missing: the answer must not reveal whether an outside path exists.
    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed(str(outside / "no_such_file"), settings)
    assert _code(excinfo) == "path_not_allowed"

    missing = inside / "no_such_folder"
    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed(str(missing), settings)
    assert _code(excinfo) == "path_not_found"
    assert resolve_allowed(str(missing), settings, must_exist=False) == missing.resolve()


def test_resolve_allowed_without_restriction(tmp_path: Path) -> None:
    settings = load_settings(restrict_paths=False, state_dir=str(tmp_path / "state"), env={})
    assert settings.allowed_roots is None
    assert resolve_allowed(str(tmp_path), settings) == tmp_path.resolve()


def test_resolve_allowed_korean_and_space_in_folder_name(tmp_path: Path) -> None:
    allowed = tmp_path / "café analysis A"
    target = allowed / "café files 1"
    target.mkdir(parents=True)
    settings = _restricted(tmp_path, allowed)
    assert resolve_allowed(f'  "{target}"  ', settings) == target.resolve()
    assert is_inside(target.resolve(), allowed.resolve())
    assert not is_inside(allowed.resolve(), target.resolve())


def test_regression_symlink_escape(tmp_path: Path) -> None:
    """A link inside an allowed folder that points outside must not open the outside folder."""
    allowed = tmp_path / "allowed"
    outside = tmp_path / "secret"
    allowed.mkdir()
    outside.mkdir()
    link = allowed / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not available on this file system")
    settings = _restricted(tmp_path, allowed)
    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed(str(link), settings)
    assert _code(excinfo) == "path_not_allowed"


def test_regression_relative_path_is_refused_when_paths_are_restricted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With an allow-list the answer must not depend on the server's working directory.

    The working directory is put inside the allowed folder, the one situation in which
    the old code accepted a relative path. It is refused all the same, with a message
    about the path not being absolute and not about allowed folders. Without an
    allow-list (the CLI in the user's shell) the same text is resolved against the
    working directory.
    """
    allowed = tmp_path / "allowed"
    (allowed / "case 1").mkdir(parents=True)
    monkeypatch.chdir(allowed)
    restricted = _restricted(tmp_path, allowed)

    relative = ["case 1", "./case 1", "sub/../case 1", "file:///x/case", "%USERPROFILE%/Downloads"]
    if os.name == "nt":
        # Drive-relative and root-relative spellings are not absolute on Windows either.
        relative += [f"{allowed.drive}case 1", "\\Users\\x"]
    for text in relative:
        with pytest.raises(RingpepCertError) as excinfo:
            resolve_allowed(text, restricted)
        assert _code(excinfo) == "path_not_found", text
        item = excinfo.value.item
        assert "is not an absolute path" in item.message
        assert "full path" in (item.hint or "")
        assert str(tmp_path) not in item.message  # the working directory is not mixed in
    # The absolute spelling of the same folder is accepted.
    assert resolve_allowed(str(allowed / "case 1"), restricted) == (allowed / "case 1").resolve()

    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed("out", restricted, must_exist=False, purpose="output")
    assert _code(excinfo) == "path_not_found"
    assert "output_dir" in (excinfo.value.item.hint or "")

    unrestricted = load_settings(restrict_paths=False, state_dir=str(tmp_path / "state"), env={})
    assert resolve_allowed("case 1", unrestricted) == (allowed / "case 1").resolve()


def test_regression_no_allowed_folder_gives_an_explicit_hint(tmp_path: Path) -> None:
    """Restricted to nothing: the hint cannot say "move the input into one of them"."""
    nothing = Settings(allowed_roots=(), state_dir=tmp_path / "state", bundle_dirs=(), lang="en")
    assert no_allowed_folder_notice(nothing) is not None
    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed(str(tmp_path), nothing)
    assert _code(excinfo) == "path_not_allowed"
    hint = excinfo.value.item.hint or ""
    assert "No folder is allowed" in hint
    assert "RINGPEPCERT_ALLOWED_DIRS" in hint and '"Allowed folders"' in hint
    assert "one of them" not in hint and "(none)" not in hint

    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed(str(tmp_path / "out"), nothing, must_exist=False, purpose="output")
    hint = excinfo.value.item.hint or ""
    assert "No folder is allowed" in hint and "RINGPEPCERT_ALLOWED_DIRS" in hint
    assert "output_dir" in hint and "one of them" not in hint


def test_regression_output_purpose_words_the_refusal_for_an_output_folder(tmp_path: Path) -> None:
    allowed, outside = tmp_path / "allowed", tmp_path / "elsewhere" / "out"
    allowed.mkdir()
    settings = _restricted(tmp_path, allowed)
    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed(str(outside), settings, must_exist=False, purpose="output")
    assert _code(excinfo) == "path_not_allowed"
    item = excinfo.value.item
    assert "may write to" in item.message and "may read" not in item.message
    hint = item.hint or ""
    assert "output folder" in hint and "omit output_dir" in hint
    assert str(allowed.resolve()) in hint
    assert "Move the input" not in hint
    # The rule itself is the same for both purposes.
    inside = allowed / "new out"
    assert resolve_allowed(str(inside), settings, must_exist=False, purpose="output") == (
        inside.resolve()
    )
    with pytest.raises(RingpepCertError) as excinfo:
        resolve_allowed(str(outside), settings, must_exist=False)  # default purpose: input
    assert "may read" in excinfo.value.item.message
    assert "Move the input" in (excinfo.value.item.hint or "")


def test_respelled_inside_needs_the_same_text_up_to_case_and_the_same_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rule of ``_respelled_inside`` on a simulated file system that ignores case.

    ``_folder_identity`` is replaced by "the case-folded text of the path", which is what
    (device, inode) amounts to on such a file system. Expected by hand, root = <t>/Data:

    * <t>/data/Case 1   -> <t>/Data/Case 1  (ancestor <t>/data: same text up to case, same id)
    * <t>/DATA          -> <t>/Data         (the root itself in another case)
    * <t>/datax/Case 1  -> None             (ancestor <t>/datax differs as text)
    * <t>               -> None             (shorter than the root)
    * no usable inode (identity None on both sides) -> None, never "same folder"
    * identities differ (a file system that keeps case apart) -> None
    """
    root = tmp_path / "Data"
    monkeypatch.setattr(paths_module, "_folder_identity", lambda p: (0, hash(str(p).casefold())))
    assert _respelled_inside(tmp_path / "data" / "Case 1", root) == root / "Case 1"
    assert _respelled_inside(tmp_path / "DATA", root) == root
    assert _respelled_inside(tmp_path / "datax" / "Case 1", root) is None
    assert _respelled_inside(tmp_path, root) is None

    monkeypatch.setattr(paths_module, "_folder_identity", lambda p: None)
    assert _respelled_inside(tmp_path / "data" / "Case 1", root) is None
    monkeypatch.setattr(paths_module, "_folder_identity", lambda p: (0, hash(str(p))))
    assert _respelled_inside(tmp_path / "data" / "Case 1", root) is None


def test_regression_resolve_allowed_same_folder_in_another_letter_case(tmp_path: Path) -> None:
    """An allowed folder typed in another letter case, on the real file system.

    Where the file system ignores case (a Windows drive, also when mounted in WSL; the
    default macOS volume) both spellings are one folder and the path is accepted. Where
    it keeps case apart, the other spelling is another folder or no folder, and it is
    refused. A sibling folder is refused in every case.
    """
    allowed = tmp_path / "Allowed Data"
    (allowed / "case").mkdir(parents=True)
    sibling = tmp_path / "Allowed Data 2"
    sibling.mkdir()
    settings = _restricted(tmp_path, allowed)
    other_case = tmp_path / "aLLOWED dATA"
    ignores_case = other_case.exists()

    for bad in (sibling, tmp_path / "aLLOWED dATA 2", tmp_path):
        with pytest.raises(RingpepCertError) as excinfo:
            resolve_allowed(str(bad), settings, must_exist=False)
        assert _code(excinfo) == "path_not_allowed", bad

    if ignores_case:
        for text in (other_case / "case", other_case / "CASE", other_case / "new out"):
            resolved = resolve_allowed(str(text), settings, must_exist=False)
            assert is_inside(resolved, allowed.resolve()), text
        assert resolve_allowed(str(other_case / "case"), settings).is_dir()
    else:
        with pytest.raises(RingpepCertError) as excinfo:  # no such folder: nothing to match
            resolve_allowed(str(other_case / "case"), settings, must_exist=False)
        assert _code(excinfo) == "path_not_allowed"
        (other_case / "case").mkdir(parents=True)  # a second, different folder
        with pytest.raises(RingpepCertError) as excinfo:
            resolve_allowed(str(other_case / "case"), settings)
        assert _code(excinfo) == "path_not_allowed"


@pytest.mark.skipif(os.name == "nt", reason="on Windows normcase already ignores the letter case")
def test_resolve_allowed_returns_the_spelling_of_the_allowed_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a mount that ignores case the result is lexically inside the allowed folder."""
    tmp_path = tmp_path.resolve()  # the fake below compares path texts
    allowed = tmp_path / "Data"
    (allowed / "case").mkdir(parents=True)
    settings = _restricted(tmp_path, allowed)
    real_identity = paths_module._folder_identity
    # Simulate the mount: any spelling of the allowed folder is that folder.
    monkeypatch.setattr(
        paths_module,
        "_folder_identity",
        lambda p: real_identity(allowed) if str(p).casefold() == str(allowed).casefold() else None,
    )
    typed = tmp_path / "DATA" / "case"
    assert resolve_allowed(str(typed), settings) == allowed.resolve() / "case"
