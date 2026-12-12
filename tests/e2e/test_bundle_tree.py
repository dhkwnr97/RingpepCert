"""The archives that ``scripts/build_dist.py`` produces: layout rules and a real start.

The build runs in-process into a temporary folder. One test unzips the ``.mcpb`` file and
the example archive, starts ``python server.py`` from the unzipped tree as a subprocess
(other working directory, no ``PYTHONPATH``) and talks to it with the MCP stdio client, so
it shows that the copied package, its data files and the three-line ``server.py`` work
together outside the repository layout, and that the shipped example gives the result the
install guide promises. It does not show that a host (Claude Desktop) can install the
archive; that needs a real device.

``test_uv_run_starts_the_locked_server`` starts the tree the way a host does, with
``uv run``. It installs packages, so it runs only when ``RINGPEPCERT_TEST_UV_RUN=1`` is set
(CI sets it; uv and the network, or a filled uv cache, are needed).
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytestmark = pytest.mark.e2e

TOOLS = ["validate_case", "analyze_case", "get_report"]
BOM = b"\xef\xbb\xbf"
REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_PATH = "skills/ringpepcert-contact-report/SKILL.md"
ARCHIVES = ("*-uv.mcpb", "*-claude-plugin.zip", "*-codex.zip", "*-example-cyc8_demo.zip")
# Where the server tree sits in each archive that has one.
SERVER_TREES = {"*-uv.mcpb": "", "*-claude-plugin.zip": "server/", "*-codex.zip": "server/"}
EXAMPLE_FILES = [
    "case.json",
    *[f"pose_{k}.cif" for k in range(5)],
    *[f"summary_{k}.json" for k in range(5)],
]


@pytest.fixture(scope="module")
def build_dist() -> ModuleType:
    """``scripts/build_dist.py`` loaded as a module (``scripts`` is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "build_dist", REPO_ROOT / "scripts" / "build_dist.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_dist"] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def dist(build_dist: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The four default archives (extension, plugin, Codex, example) and their staging folders."""
    out = tmp_path_factory.mktemp("dist")
    assert build_dist.main(["--out", str(out)]) == 0
    return out


def _one(folder: Path, pattern: str) -> Path:
    found = sorted(folder.glob(pattern))
    assert len(found) == 1, f"{pattern}: {found}"
    return found[0]


def _root_project() -> dict[str, Any]:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def _read(archive: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(archive) as bundle:
        return {name: bundle.read(name) for name in bundle.namelist()}


def _skill_description(skill: bytes) -> str:
    lines = skill.decode("utf-8").split("\n")
    front = lines[1 : lines.index("---", 1)]
    (description,) = [line for line in front if line.startswith("description: ")]
    return description.removeprefix("description: ")


# --------------------------------------------------------------------------- layout


def test_uv_mcpb_layout(dist: Path) -> None:
    project = _root_project()
    archive = _one(dist, "*-uv.mcpb")
    assert archive.name == f"{project['name']}-{project['version']}-uv.mcpb"
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
        data = {name: bundle.read(name) for name in names}

    assert names == sorted(names)
    top = {name.split("/")[0] for name in names}
    assert top == {
        "manifest.json",
        "LICENSE",
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "server.py",
        "ringpepcert",
    }
    assert not any(name.startswith("ringpepcert/research/") for name in names)
    assert not any(
        "__pycache__" in name or name.endswith((".pyc", ".log", ".map")) for name in names
    )
    assert "ringpepcert/mcp_server.py" in names
    # Data files that the server needs at run time travel with the package.
    assert "ringpepcert/report/templates/report.html.j2" in names
    assert any(re.fullmatch(r"ringpepcert/data/bundles/.+\.bundle\.json", name) for name in names)

    for name, content in data.items():
        if name.endswith((".json", ".md", ".toml", ".py", ".lock")) or name in {
            ".python-version",
            "LICENSE",
        }:
            assert not content.startswith(BOM), name
            assert b"\r" not in content, name
            content.decode("utf-8")

    manifest = json.loads(data["manifest.json"])
    assert manifest["manifest_version"] == "0.4"
    assert manifest["server"]["type"] == "uv"
    assert manifest["server"]["entry_point"] == "server.py"
    assert manifest["server"]["mcp_config"] == {
        "command": "uv",
        "args": [
            "run",
            "--directory",
            "${__dirname}",
            "server.py",
            "${user_config.allowed_directories}",
        ],
    }
    assert [tool["name"] for tool in manifest["tools"]] == TOOLS
    allowed = manifest["user_config"]["allowed_directories"]
    assert (allowed["type"], allowed["multiple"], allowed["required"]) == ("directory", True, False)
    assert "default" not in allowed
    # The install dialog must not promise more than the server does: only the folders that
    # exist are allowed by default, and a run folder can end up in the home folder.
    assert "that exist" in allowed["description"]
    assert "cannot be written" in allowed["description"]
    assert manifest["compatibility"]["platforms"] == ["win32", "darwin", "linux"]
    assert manifest["compatibility"]["runtimes"] == {"python": ">=3.12"}
    assert manifest["license"] == project["license"] == "MIT"

    deploy = tomllib.loads(data["pyproject.toml"].decode("utf-8"))
    assert set(deploy) == {"project"}  # no build-system, dependency-groups or tool tables
    assert set(deploy["project"]) == {"name", "version", "requires-python", "dependencies"}
    for key in ("name", "version", "requires-python", "dependencies"):
        assert deploy["project"][key] == project[key], key

    assert data[".python-version"] == b"3.13\n"
    server_lines = data["server.py"].decode("utf-8").splitlines()
    assert len(server_lines) == 3
    assert "import ringpepcert.mcp_server" in server_lines
    assert "ringpepcert.mcp_server.main(sys.argv[1:])" in server_lines[2]


def test_claude_plugin_layout(dist: Path) -> None:
    with zipfile.ZipFile(_one(dist, "*-claude-plugin.zip")) as bundle:
        names = bundle.namelist()
        plugin = json.loads(bundle.read(".claude-plugin/plugin.json"))
        servers = json.loads(bundle.read(".mcp.json"))
        skill = bundle.read(SKILL_PATH)

    top = {name.split("/")[0] for name in names}
    # No bin/: Claude does not install a plugin that has one.
    assert top == {".claude-plugin", ".mcp.json", "skills", "server", "README.md", "LICENSE"}
    assert "server/server.py" in names and "server/ringpepcert/mcp_server.py" in names
    assert "server/manifest.json" not in names
    assert not any(name.startswith("server/ringpepcert/research/") for name in names)

    assert set(plugin) == {
        "name",
        "displayName",
        "version",
        "description",
        "author",
        "license",
        "homepage",
        "repository",
    }
    assert (plugin["name"], plugin["displayName"]) == ("ringpepcert", "RingpepCert")
    assert servers == {
        "mcpServers": {
            "ringpepcert": {
                "command": "uv",
                "args": ["run", "--directory", "${CLAUDE_PLUGIN_ROOT}/server", "server.py"],
            }
        }
    }

    assert not skill.startswith(BOM)
    text = skill.decode("utf-8")
    lines = text.split("\n")
    assert lines[0] == "---"
    front = lines[1 : lines.index("---", 1)]
    keys = [line.split(":")[0] for line in front if line and not line.startswith(" ")]
    assert keys == ["name", "description", "license", "compatibility", "metadata"]
    assert "license: MIT" in front
    description = next(line for line in front if line.startswith("description:"))
    for phrase in ("cyclic peptide", "RingpepCert", "contact report"):
        assert phrase in description
    assert re.search(r"\$\d", text) is None
    assert all(tool in text for tool in TOOLS)


def test_codex_layout(dist: Path) -> None:
    data = _read(_one(dist, "*-codex.zip"))
    top = {name.split("/")[0] for name in data}
    assert top == {"README.md", "LICENSE", "codex-config.toml", "skills", "server"}
    assert "server/server.py" in data and "server/ringpepcert/mcp_server.py" in data
    assert not any(name.startswith("server/ringpepcert/research/") for name in data)
    # One skill source: the Codex archive carries the same file as the plugin.
    assert data[SKILL_PATH] == _read(_one(dist, "*-claude-plugin.zip"))[SKILL_PATH]
    readme = data["README.md"].decode("utf-8")
    assert "{{" not in readme
    # The step the user follows names the quoting rule, not only the template comments.
    assert "single quotes" in readme
    assert "uv run --directory" in readme  # the pre-download step


# --------------------------------------------------------------------------- licence


def _binary_build(build_dist: ModuleType, tmp_path: Path) -> Path:
    """The self-contained extension built around a stand-in executable; its output folder."""
    frozen = tmp_path / "frozen"
    frozen.mkdir()
    (frozen / "ringpepcert-mcp.exe").write_bytes(b"stand-in")
    out = tmp_path / "out"
    assert (
        build_dist.main(["--out", str(out), "--only", "binary-mcpb", "--binary-dir", str(frozen)])
        == 0
    )
    return out


def test_every_server_archive_holds_the_root_license(
    build_dist: ModuleType, dist: Path, tmp_path: Path
) -> None:
    """The root LICENSE, byte for byte, at the top of each archive that holds the server."""
    licence = (REPO_ROOT / "LICENSE").read_bytes()
    assert licence.startswith(b"MIT License\n\nCopyright (c) 2026 Gerard HAN\n")
    for pattern in SERVER_TREES:
        assert _read(_one(dist, pattern))["LICENSE"] == licence, pattern
    binary = _read(_one(_binary_build(build_dist, tmp_path), "*-binary-win32.mcpb"))
    assert binary["LICENSE"] == licence
    # The example archive holds the synthetic input and its README only.
    assert not any("LICENSE" in name for name in _read(_one(dist, "*-example-cyc8_demo.zip")))


def test_manifests_and_plugin_name_the_license_and_the_repository(
    build_dist: ModuleType, dist: Path, tmp_path: Path
) -> None:
    """Licence, author and repository in the extension manifests, plugin.json, the skill
    and CITATION.cff agree with pyproject.toml; the licence is written there by the build."""
    project = _root_project()
    assert (project["license"], project["license-files"]) == ("MIT", ["LICENSE"])
    author = project["authors"][0]["name"]
    assert author == "Gerard HAN"
    repository, issues = project["urls"]["Repository"], project["urls"]["Issues"]
    assert repository == "https://github.com/dhkwnr97/RingpepCert"
    assert issues == repository + "/issues"

    uv_manifest = json.loads(_read(_one(dist, "*-uv.mcpb"))["manifest.json"])
    binary = _read(_one(_binary_build(build_dist, tmp_path), "*-binary-win32.mcpb"))
    for manifest in (uv_manifest, json.loads(binary["manifest.json"])):
        assert manifest["license"] == project["license"]
        assert manifest["author"] == {"name": author}
        assert manifest["repository"] == {"type": "git", "url": repository}
        assert (manifest["homepage"], manifest["support"]) == (repository, issues)
        keys = list(manifest)
        assert keys[keys.index("author") + 1] == "license"

    plugin_archive = _read(_one(dist, "*-claude-plugin.zip"))
    plugin = json.loads(plugin_archive[".claude-plugin/plugin.json"])
    assert plugin["license"] == project["license"]
    assert plugin["author"] == {"name": author}
    assert plugin["homepage"] == plugin["repository"] == repository
    front = plugin_archive[SKILL_PATH].decode("utf-8").split("\n---\n", 1)[0]
    assert f"\nlicense: {project['license']}\n" in front

    # One source for the licence value: the templates do not carry it.
    for template in (
        "mcpb-uv/manifest.template.json",
        "mcpb-binary/manifest.template.json",
        "claude-plugin/plugin.template.json",
    ):
        text = (REPO_ROOT / "packaging" / template).read_text(encoding="utf-8")
        assert "license" not in json.loads(text), template

    citation = (REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8").split("\n")
    for line in (
        "cff-version: 1.2.0",
        "title: RingpepCert",
        f"license: {project['license']}",
        f'repository-code: "{repository}"',
        "  - given-names: Gerard",
        "    family-names: HAN",
    ):
        assert line in citation, line
    # A release version is cited as it is. Between releases the main branch carries a
    # PEP 440 development version (0.2.0.dev0), which is not a citable version: the citation
    # then names the last release, which must be an earlier release version.
    (cited,) = [line.removeprefix("version: ") for line in citation if line.startswith("version: ")]
    version = project["version"]
    if ".dev" in version:
        release = version.split(".dev")[0]
        assert re.fullmatch(r"\d+\.\d+\.\d+", cited), cited
        assert tuple(map(int, cited.split("."))) < tuple(map(int, release.split("."))), cited
    else:
        assert cited == version


def test_with_license_takes_the_value_from_pyproject(
    build_dist: ModuleType, tmp_path: Path
) -> None:
    project = build_dist.read_project()
    template = {"name": "x", "author": {"name": "a"}, "server": {}}
    filled = build_dist.with_license(template, project, Path("t.json"))
    assert list(filled) == ["name", "author", "license", "server"]
    assert filled["license"] == "MIT"
    assert build_dist.with_license({"name": "x"}, project, Path("t.json")) == {
        "name": "x",
        "license": "MIT",
    }
    with pytest.raises(build_dist.BuildError, match="sets 'license'"):
        build_dist.with_license({**template, "license": "MIT"}, project, Path("t.json"))
    # The skill names the licence of pyproject.toml; another value stops the build.
    other = dataclasses.replace(project, license="Apache-2.0")
    with pytest.raises(build_dist.BuildError, match="license: Apache-2.0"):
        build_dist.stage_skill(tmp_path / "skills", other)


@pytest.mark.regression
def test_regression_build_stops_without_a_license(
    build_dist: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No archive without a licence in pyproject.toml and the LICENSE file beside it."""
    root = tmp_path / "root"
    for relative in ("pyproject.toml", ".python-version", "LICENSE", "src/ringpepcert/__init__.py"):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / relative, root / relative)
    shutil.copytree(
        REPO_ROOT / "src" / "ringpepcert" / "data" / "bundles",
        root / "src" / "ringpepcert" / "data" / "bundles",
    )
    original = build_dist.read_project
    assert original(root).license == "MIT"  # the copy holds everything read_project reads
    monkeypatch.setattr(build_dist, "read_project", lambda: original(root))
    out = tmp_path / "out"

    (root / "LICENSE").unlink()
    assert build_dist.main(["--out", str(out)]) == 2
    assert "LICENSE is missing" in capsys.readouterr().err
    assert not out.exists()

    shutil.copyfile(REPO_ROOT / "LICENSE", root / "LICENSE")
    pyproject = root / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    assert text.count('license = "MIT"\n') == 1
    for replacement in ("", 'license = { text = "MIT" }\n'):  # absent; the pre-PEP 639 table
        pyproject.write_text(
            text.replace('license = "MIT"\n', replacement), encoding="utf-8", newline="\n"
        )
        assert build_dist.main(["--out", str(out)]) == 2
        assert "has no licence" in capsys.readouterr().err
        assert not out.exists()


# --------------------------------------------------------------------------- determinism


def _build_inputs_digest() -> str:
    """SHA-256 over every file the build reads, so a test can tell whether they changed."""
    digest = hashlib.sha256()
    folders = [
        REPO_ROOT / "src" / "ringpepcert",
        REPO_ROOT / "packaging",
        REPO_ROOT / "examples" / "synthetic" / "cyc8_demo",
    ]
    files = [
        REPO_ROOT / "pyproject.toml",
        REPO_ROOT / ".python-version",
        REPO_ROOT / "uv.lock",
        REPO_ROOT / "LICENSE",
    ]
    for folder in folders:
        files += [p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    for path in sorted(files):
        digest.update(path.relative_to(REPO_ROOT).as_posix().encode("utf-8") + b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


@pytest.mark.regression
def test_regression_archive_bytes_do_not_depend_on_build_time(
    build_dist: ModuleType, tmp_path: Path
) -> None:
    """Trap: zip entries carry file times, so two builds of the same sources would differ.

    Two builds are made one after the other, the second at least two seconds (one step of
    the zip time format) after the first. If a source file changed in between (somebody is
    editing the tree while the tests run), the comparison says nothing and is repeated.
    """
    for attempt in range(3):
        first, second = tmp_path / f"a{attempt}", tmp_path / f"b{attempt}"
        before = _build_inputs_digest()
        assert build_dist.main(["--out", str(first)]) == 0
        time.sleep(2.1)
        assert build_dist.main(["--out", str(second)]) == 0
        if _build_inputs_digest() != before:
            continue
        for pattern in ARCHIVES:
            one = hashlib.sha256(_one(first, pattern).read_bytes()).hexdigest()
            two = hashlib.sha256(_one(second, pattern).read_bytes()).hexdigest()
            assert one == two, pattern
        return
    pytest.skip("the source files changed during each of three attempts; nothing to compare")


def test_entry_timestamp_range_and_dependence_on_content(build_dist: ModuleType) -> None:
    """The stored time is a function of name and bytes, inside the range a zip entry holds.

    Largest value, by hand: 1980-01-01 plus 40 * 365 = 14600 days is 2019-12-22 (the years
    1980..2019 hold the ten leap days 1980, 84, 88, 92, 96, 2000, 04, 08, 12, 16, so
    2020-01-01 is day 14610, and ten days earlier is 2019-12-22); the last two-second step
    before it is 2019-12-21 23:59:58.
    """
    assert build_dist.ZIP_TIME_STEPS == 630_720_000
    last = build_dist.ZIP_EPOCH + timedelta(seconds=2 * (build_dist.ZIP_TIME_STEPS - 1))
    assert last == datetime(2019, 12, 21, 23, 59, 58)

    stamp = build_dist.entry_timestamp
    samples = [("a.py", b"x = 1\n"), ("a.py", b"x = 2\n"), ("b.py", b"x = 1\n"), ("a.py", b"")]
    stamps = [stamp(name, data) for name, data in samples]
    for (name, data), value in zip(samples, stamps, strict=True):
        assert value == stamp(name, data)  # no clock, no state
        assert (1980, 1, 1, 0, 0, 0) <= value <= (2019, 12, 21, 23, 59, 58)
        assert value[5] % 2 == 0  # the format keeps seconds in steps of two
        datetime(*value)  # a real calendar date
    # Same size, other bytes: another time. Same bytes, other name: another time.
    assert len(set(stamps)) == len(stamps)


def _tiny_tree(folder: Path, version: str) -> Path:
    """A stand-in for the server tree: a script that imports a package lying next to it."""
    (folder / "pkg").mkdir(parents=True)
    (folder / "server.py").write_text(
        "import pkg\nprint(pkg.__version__)\n", encoding="utf-8", newline="\n"
    )
    (folder / "pkg" / "__init__.py").write_text(
        f'from . import same\n\n__version__ = "{version}"\n', encoding="utf-8", newline="\n"
    )
    (folder / "pkg" / "same.py").write_text("VALUE = 4.5\n", encoding="utf-8", newline="\n")
    return folder


@pytest.mark.regression
def test_regression_same_size_edit_changes_entry_timestamp(
    build_dist: ModuleType, tmp_path: Path
) -> None:
    """A file whose bytes change gets another stored time, also when its size stays the same.

    Old behaviour: every entry carried 1980-01-01 00:00:00, so the stored time of the edited
    file was equal in both archives.
    """
    old = tmp_path / "old.zip"
    new = tmp_path / "new.zip"
    build_dist.write_zip(_tiny_tree(tmp_path / "old", "0.1.0.dev0"), old)
    build_dist.write_zip(_tiny_tree(tmp_path / "new", "0.1.0.dev1"), new)

    with zipfile.ZipFile(old) as a, zipfile.ZipFile(new) as b:
        times_old = {info.filename: info.date_time for info in a.infolist()}
        times_new = {info.filename: info.date_time for info in b.infolist()}
        sizes_old = {info.filename: info.file_size for info in a.infolist()}
        sizes_new = {info.filename: info.file_size for info in b.infolist()}
    assert sizes_old == sizes_new  # the edit keeps every size: the case Python cannot see
    changed = {name for name in times_old if times_old[name] != times_new[name]}
    assert changed == {"pkg/__init__.py"}


def _extract_like_unzip(archive: Path, dest: Path) -> None:
    """Extract and give each file the time stored in the archive.

    ``unzip``, PowerShell ``Expand-Archive`` and Explorer do that; ``ZipFile.extractall``
    alone stamps the time of extraction and would hide the defect.
    """
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            target = Path(bundle.extract(info, dest))
            stamp = time.mktime((*info.date_time, 0, 0, -1))
            os.utime(target, (stamp, stamp))


def _run_server_py(tree: Path) -> str:
    """Output of ``python server.py`` in ``tree`` with byte-code caching left on."""
    blocked = {"PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX", "PYTHONPATH", "PYTHONSAFEPATH"}
    env = {k: v for k, v in os.environ.items() if k not in blocked}
    done = subprocess.run(
        [sys.executable, str(tree / "server.py")],
        cwd=tree,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@pytest.mark.regression
def test_regression_update_in_place_runs_new_code(
    build_dist: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new version unzipped over the old folder must run the new code.

    Python reuses ``__pycache__/x.pyc`` when the modification time and the size of ``x.py``
    equal the numbers stored in the ``.pyc``. The update here changes one character of
    ``pkg/__init__.py`` (``dev0`` to ``dev1``), so the size is equal, and only the
    modification time can tell the interpreter that the file is new.

    The first half repeats the old behaviour (one fixed time for every entry) and shows the
    defect in this interpreter: the new text is on disk and the old value is printed. The
    second half uses the times the build writes now and expects the new value, while the
    untouched module keeps its cache file.
    """
    old_tree = _tiny_tree(tmp_path / "src_old", "0.1.0.dev0")
    new_tree = _tiny_tree(tmp_path / "src_new", "0.1.0.dev1")

    def install_then_update(folder: Path) -> tuple[str, str, bool]:
        build_dist.write_zip(old_tree, tmp_path / "old.zip")
        build_dist.write_zip(new_tree, tmp_path / "new.zip")
        _extract_like_unzip(tmp_path / "old.zip", folder)
        first = _run_server_py(folder)
        caches = sorted((folder / "pkg" / "__pycache__").glob("*.pyc"))
        assert len(caches) == 2, caches  # without cache files the test would show nothing
        (untouched,) = [p for p in caches if p.name.startswith("same.")]
        cache_written = untouched.stat().st_mtime_ns
        _extract_like_unzip(tmp_path / "new.zip", folder)
        assert '"0.1.0.dev1"' in (folder / "pkg" / "__init__.py").read_text(encoding="utf-8")
        second = _run_server_py(folder)
        return first, second, untouched.stat().st_mtime_ns == cache_written

    with monkeypatch.context() as patch:
        patch.setattr(build_dist, "entry_timestamp", lambda name, data: (1980, 1, 1, 0, 0, 0))
        assert install_then_update(tmp_path / "fixed_time")[:2] == ("0.1.0.dev0", "0.1.0.dev0")

    first, second, unchanged_cache_kept = install_then_update(tmp_path / "content_time")
    assert (first, second) == ("0.1.0.dev0", "0.1.0.dev1")
    assert unchanged_cache_kept  # an unchanged file is not compiled again


@pytest.mark.regression
def test_regression_bom_is_rejected(build_dist: ModuleType, tmp_path: Path) -> None:
    """Trap: a file saved by Windows PowerShell starts with EF BB BF and hosts do not load it."""
    bad = tmp_path / "plugin.json"
    bad.write_bytes(BOM + b'{"name": "x"}\n')
    with pytest.raises(build_dist.BuildError, match="byte-order mark"):
        build_dist.check_text_files(tmp_path)
    bad.write_bytes(b'{"name": "x"}\n')
    build_dist.check_text_files(tmp_path)


# --------------------------------------------------------------------------- versions


@pytest.mark.parametrize(
    ("pep440", "semver"),
    [
        ("0.1.0.dev0", "0.1.0-0.dev.0"),
        ("0.1.0", "0.1.0"),
        ("1.2rc1", "1.2.0-rc.1"),
        ("2.0.0a10", "2.0.0-a.10"),
        ("1.0.dev007", "1.0.0-0.dev.7"),  # semver allows no leading zero in a number
    ],
)
def test_semver_from_pep440(build_dist: ModuleType, pep440: str, semver: str) -> None:
    assert build_dist.semver_from_pep440(pep440) == semver


# The regular expression published at semver.org for a valid semantic version.
_SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)


def _semver_precedence(version: str) -> tuple[Any, ...]:
    """Sort key that follows semver 2.0.0, section 11.

    Major, minor and patch compare as numbers. A version with a pre-release part is lower
    than the same version without one. Pre-release identifiers compare left to right: two
    numbers as numbers, two texts in ASCII order, a number below a text; if all shared
    identifiers are equal, the shorter list is lower (tuple comparison does exactly that).
    """
    match = _SEMVER.match(version)
    assert match is not None, version
    core = (int(match[1]), int(match[2]), int(match[3]))
    if match[4] is None:
        return (core, 1, ())
    identifiers = tuple(
        (0, int(part), "") if part.isdigit() else (1, 0, part) for part in match[4].split(".")
    )
    return (core, 0, identifiers)


@pytest.mark.regression
def test_semver_images_keep_pep440_order(build_dist: ModuleType) -> None:
    """The images sort as PEP 440 sorts the originals; dev builds used to sort above a and b.

    The list below is in ascending PEP 440 order: for one release, dev < a < b < rc < the
    release itself, then the dev build of the next release; ``a10`` is above ``a2`` because
    the number is compared as a number. (Checked against ``packaging.version`` here, which
    implements PEP 440.) Old behaviour: ``0.1.0.dev0`` became ``0.1.0-dev.0``, and by the
    ASCII rule ``a < b < dev < rc`` that image sorted above ``0.1.0-a.1`` and ``0.1.0-b.1``.
    """
    from packaging.version import Version

    ascending = [
        "0.1.0.dev0",
        "0.1.0.dev1",
        "0.1.0.dev10",
        "0.1.0a1",
        "0.1.0a2",
        "0.1.0a10",
        "0.1.0b1",
        "0.1.0rc1",
        "0.1.0",
        "0.1.1.dev0",
        "0.1.1",
    ]
    assert sorted(ascending, key=Version) == ascending
    images = [build_dist.semver_from_pep440(version) for version in ascending]
    assert len(set(images)) == len(images)
    assert sorted(images, key=_semver_precedence) == images
    # The comparator itself, on the old image: it does put "dev" above "a" and "b".
    assert _semver_precedence("0.1.0-dev.0") > _semver_precedence("0.1.0-b.1")


@pytest.mark.parametrize(
    "pep440", ["1.0.post1", "1.0a1.dev2", "1!1.0", "1.0+local", "1.0.0.0", "v1.0"]
)
def test_semver_from_pep440_refuses_forms_without_an_ordered_image(
    build_dist: ModuleType, pep440: str
) -> None:
    with pytest.raises(build_dist.BuildError):
        build_dist.semver_from_pep440(pep440)


def test_python_pin_allowed(build_dist: ModuleType) -> None:
    assert build_dist.python_pin_allowed("3.13", ">=3.12,<3.15") is True
    assert build_dist.python_pin_allowed("3.12", ">=3.12,<3.15") is True  # lower bound is inclusive
    assert (
        build_dist.python_pin_allowed("3.15", ">=3.12,<3.15") is False
    )  # upper bound is exclusive
    with pytest.raises(build_dist.BuildError):
        build_dist.python_pin_allowed("3.13", "~=3.12")


# --------------------------------------------------------------------------- lock


def _lock_versions(text: str) -> dict[str, set[str]]:
    versions: dict[str, set[str]] = {}
    for package in tomllib.loads(text)["package"]:
        versions.setdefault(package["name"], set()).add(package["version"])
    return versions


def test_server_tree_ships_a_lock_that_matches_pyproject(dist: Path) -> None:
    """Every server tree carries ``uv.lock``; it belongs to the shipped ``pyproject.toml``
    and names only package versions that the development lock (the tested set) holds."""
    committed = (REPO_ROOT / "packaging" / "server-uv.lock").read_bytes()
    project = _root_project()
    for pattern, prefix in SERVER_TREES.items():
        data = _read(_one(dist, pattern))
        assert data[prefix + "uv.lock"] == committed, pattern
        deploy = tomllib.loads(data[prefix + "pyproject.toml"].decode("utf-8"))["project"]
        assert deploy["dependencies"] == project["dependencies"], pattern
        assert not any(name.startswith(prefix + ".venv") for name in data), pattern

    lock = tomllib.loads(committed.decode("utf-8"))
    (own,) = [p for p in lock["package"] if p["name"] == project["name"]]
    assert own["source"] == {"virtual": "."}  # a project without a build system
    assert own["version"] == project["version"]
    assert lock["requires-python"].replace(" ", "") == project["requires-python"]
    locked = {item["name"] + item.get("specifier", "") for item in own["metadata"]["requires-dist"]}
    assert locked == {dep.replace(" ", "") for dep in project["dependencies"]}

    # What a user installs is what the tests ran with: no package version outside uv.lock.
    shipped = _lock_versions(committed.decode("utf-8"))
    tested = _lock_versions((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    del shipped[project["name"]]
    assert {n: v for n, v in shipped.items() if not v <= tested.get(n, set())} == {}
    direct = {re.match(r"[A-Za-z0-9_.-]+", dep)[0] for dep in project["dependencies"]}
    assert direct <= set(shipped)
    assert not {"scikit-learn", "scipy", "pandas", "pyarrow", "pytest", "ruff"} & set(shipped)


@pytest.mark.regression
@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        # {version} is the project version: the committed lock states it.
        ('version = "{version}"\nsource = { virtual = "." }', None, "locks version"),
        (
            '{ name = "numpy", specifier = ">=2.0" }',
            '{ name = "numpy", specifier = ">=1.26" }',
            "requirements differ",
        ),
        ('{ name = "typer", specifier = ">=0.20" },\n', "", "requirements differ"),
        ('requires-python = ">=3.12, <3.15"', 'requires-python = ">=3.12"', "requires-python"),
        ('source = { virtual = "." }', 'source = { editable = "." }', "virtual project"),
    ],
)
def test_regression_stale_lock_is_refused(
    build_dist: ModuleType, old: str, new: str | None, problem: str
) -> None:
    """A lock that states another version, requirement or Python range than the project.

    uv resolves anew on the user's computer in each of these cases (seen with
    ``uv lock --check``), which is what shipping the lock is meant to prevent. Old
    behaviour: the build refused any ``uv.lock`` and shipped none.
    """
    project = build_dist.read_project()
    text = (REPO_ROOT / "packaging" / "server-uv.lock").read_text(encoding="utf-8")
    build_dist.check_server_lock(text, project)  # the committed lock is current

    if new is None:  # the project moved on to the next version, the lock did not
        old = old.replace("{version}", project.version)
        assert text.count(old) == 1, old
        project = dataclasses.replace(project, version="0.1.1")
        stale = text
    else:
        assert text.count(old) == 1, old
        stale = text.replace(old, new)
    with pytest.raises(build_dist.BuildError, match=problem) as caught:
        build_dist.check_server_lock(stale, project)
    assert "is stale" in str(caught.value) and "--update-lock" in str(caught.value)


@pytest.mark.regression
def test_regression_lock_outside_the_tested_set_is_refused(build_dist: ModuleType) -> None:
    """A package version that the development lock does not hold was never run by the tests."""
    project = build_dist.read_project()
    text = (REPO_ROOT / "packaging" / "server-uv.lock").read_text(encoding="utf-8")
    tested = (REPO_ROOT / "uv.lock").read_text(encoding="utf-8")
    build_dist.check_lock_is_tested_set(text, tested, project)

    lock = tomllib.loads(text)
    (numpy,) = [p for p in lock["package"] if p["name"] == "numpy"]
    needle = f'name = "numpy"\nversion = "{numpy["version"]}"'
    assert text.count(needle) == 1
    newer = text.replace(needle, 'name = "numpy"\nversion = "99.0.0"')
    with pytest.raises(build_dist.BuildError, match=r"numpy 99\.0\.0"):
        build_dist.check_lock_is_tested_set(newer, tested, project)


@pytest.mark.regression
def test_regression_build_stops_on_a_stale_lock(
    build_dist: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    text = (REPO_ROOT / "packaging" / "server-uv.lock").read_text(encoding="utf-8")
    stale = tmp_path / "server-uv.lock"
    stale.write_text(
        text.replace('specifier = ">=3.1.6"', 'specifier = ">=3.0"'), encoding="utf-8", newline="\n"
    )
    assert stale.read_text(encoding="utf-8") != text
    monkeypatch.setattr(build_dist, "SERVER_LOCK", stale)
    out = tmp_path / "out"
    assert build_dist.main(["--out", str(out), "--only", "uv-mcpb"]) == 2
    assert "is stale" in capsys.readouterr().err
    assert list(out.glob("*.mcpb")) == []

    monkeypatch.setattr(build_dist, "SERVER_LOCK", tmp_path / "absent.lock")
    assert build_dist.main(["--out", str(out), "--only", "uv-mcpb"]) == 2
    assert "is missing" in capsys.readouterr().err


def test_requirement_key_refuses_what_it_cannot_compare(build_dist: ModuleType) -> None:
    key = build_dist.requirement_key
    assert key("gemmi>=0.7.4,<0.8") == ("gemmi", "<0.8,>=0.7.4")
    assert key("Typing_Extensions >= 4.0 , < 5") == ("typing-extensions", "<5,>=4.0")
    assert key("numpy") == ("numpy", "")
    for unsupported in (
        "mcp[cli]>=2.3",
        "pywin32>=310; sys_platform == 'win32'",
        "x @ https://e/x.whl",
    ):
        with pytest.raises(build_dist.BuildError):
            key(unsupported)


# --------------------------------------------------------------------------- example archive


def test_example_archive_layout(dist: Path, example_dir: Path) -> None:
    """The fourth release file: the synthetic example, byte for byte, under one top folder."""
    project = _root_project()
    archive = _one(dist, "*-example-cyc8_demo.zip")
    assert archive.name == f"{project['name']}-{project['version']}-example-cyc8_demo.zip"
    data = _read(archive)
    assert sorted(data) == sorted(f"cyc8_demo/{name}" for name in [*EXAMPLE_FILES, "README.md"])
    for name in EXAMPLE_FILES:
        assert data[f"cyc8_demo/{name}"] == (example_dir / name).read_bytes(), name
    assert json.loads(data["cyc8_demo/case.json"])["engine"] == "synthetic-fixture"

    readme = data["cyc8_demo/README.md"].decode("utf-8")
    assert "{{" not in readme and project["version"] in readme
    assert "synthetic" in readme and "synthetic_fixture" in readme


@pytest.mark.regression
def test_regression_example_archive_takes_only_the_synthetic_fixture(
    build_dist: ModuleType, tmp_path: Path, example_dir: Path
) -> None:
    """A run folder left in the example is not shipped; another engine's input is refused."""
    root = tmp_path / "root"
    source = Path(shutil.copytree(example_dir, root / "examples" / "synthetic" / "cyc8_demo"))
    (source / "ringpepcert_out" / "run_1").mkdir(parents=True)
    (source / "ringpepcert_out" / "run_1" / "report.html").write_text("x", encoding="utf-8")
    project = build_dist.read_project()

    build_dist.stage_example(tmp_path / "stage", project, root)
    staged = sorted(p.name for p in (tmp_path / "stage" / "cyc8_demo").iterdir())
    assert staged == sorted([*EXAMPLE_FILES, "README.md"])

    case = json.loads((source / "case.json").read_text(encoding="utf-8"))
    case["engine"] = "protenix-v2"
    (source / "case.json").write_text(json.dumps(case), encoding="utf-8", newline="\n")
    with pytest.raises(build_dist.BuildError, match="only the synthetic example"):
        build_dist.stage_example(tmp_path / "stage2", project, root)


# --------------------------------------------------------------------------- Codex config


@pytest.mark.regression
@pytest.mark.parametrize(
    "path",
    [
        r"C:\Users\me\ringpepcert-codex",  # \U: an error for the whole file in double quotes
        r"D:\tools\new\ringpepcert",  # \t and \n: silently another path in double quotes
        "C:/Users/me/ringpepcert-codex",
        "/home/me/ringpepcert codex",
    ],
)
def test_codex_config_accepts_a_windows_path(dist: Path, path: str) -> None:
    """The user pastes the unzip folder over the placeholder; the block must stay valid TOML.

    Old behaviour: the placeholder stood in a double-quoted string, where ``C:\\Users`` is
    an invalid escape, so the first path made the whole Codex configuration unreadable.
    """
    config = _read(_one(dist, "*-codex.zip"))["codex-config.toml"].decode("utf-8")
    assert config.count("REPLACE_WITH_ABSOLUTE_PATH/server") == 1
    # A second server table in the same file must survive too.
    document = '[mcp_servers.other]\ncommand = "x"\n\n' + config.replace(
        "REPLACE_WITH_ABSOLUTE_PATH", path
    )
    servers = tomllib.loads(document)["mcp_servers"]
    assert servers["other"] == {"command": "x"}
    assert servers["ringpepcert"]["command"] == "uv"
    assert servers["ringpepcert"]["args"] == ["run", "--directory", path + "/server", "server.py"]
    assert servers["ringpepcert"]["startup_timeout_sec"] == 120

    # The commented allowed-folders example, once uncommented, takes the same paths.
    uncommented = config.replace("# [mcp_servers.ringpepcert.env]", "[mcp_servers.ringpepcert.env]")
    uncommented = uncommented.replace("# RINGPEPCERT_ALLOWED_DIRS", "RINGPEPCERT_ALLOWED_DIRS")
    filled = uncommented.replace("REPLACE_WITH_ABSOLUTE_PATH", path)
    filled = filled.replace("REPLACE_WITH_FOLDER", path)
    env = tomllib.loads(filled)["mcp_servers"]["ringpepcert"]["env"]
    assert env == {"RINGPEPCERT_ALLOWED_DIRS": path}


@pytest.mark.regression
def test_regression_codex_template_with_double_quotes_stops_the_build(
    build_dist: ModuleType,
) -> None:
    template = (REPO_ROOT / "packaging" / "codex" / "config.template.toml").read_text(
        encoding="utf-8"
    )
    build_dist.check_codex_placeholder(template, "ringpepcert")
    old_form = template.replace(
        "'REPLACE_WITH_ABSOLUTE_PATH/server'", '"REPLACE_WITH_ABSOLUTE_PATH/server"'
    )
    assert old_form != template
    with pytest.raises(build_dist.BuildError, match="literal string"):
        build_dist.check_codex_placeholder(old_form, "ringpepcert")


# --------------------------------------------------------------------------- descriptions


def test_descriptions_state_what_the_built_in_bundles_give(
    build_dist: ModuleType, dist: Path, tmp_path: Path
) -> None:
    """The texts read before the first run say what the built-in bundles can give:
    extension manifests, plugin, skill and the three README files.

    The built-in bundles are the synthetic example and the DEV-calibrated B2 baseline, so
    the sentence is the B2 one: probabilities for real predictions only for Protenix-v2
    with the experimental receptor structure as template, calibrated on DEV only, not
    evaluated on TEST, provisional labels. Old behaviour (0.1.0): the synthetic-only sentence.
    """
    kinds = build_dist.builtin_bundle_kinds("ringpepcert")
    assert set(kinds.values()) == {
        "synthetic_fixture",
        "baseline_b2_dev",
        "provisional_dev",
    }  # this test's state
    assert build_dist.read_project().bundle_kinds == {
        "synthetic_fixture",
        "baseline_b2_dev",
        "provisional_dev",
    }
    sentence, note = build_dist.bundle_state_texts(kinds.values())
    assert sentence == build_dist.RING_SENTENCE and note == build_dist.RING_NOTE
    for phrase in ("Protenix-v2", "template", "DEV", "not evaluated on TEST", "provisional"):
        assert phrase in sentence, phrase
    assert "no probabilities" in sentence  # what every other real prediction gets
    for phrase in ("Protenix-v2", "DEV", "TEST", "provisional", "synthetic example"):
        assert phrase in note, phrase

    extension = _read(_one(dist, "*-uv.mcpb"))
    plugin = _read(_one(dist, "*-claude-plugin.zip"))
    codex = _read(_one(dist, "*-codex.zip"))
    example = _read(_one(dist, "*-example-cyc8_demo.zip"))
    assert json.loads(extension["manifest.json"])["description"].endswith(sentence)
    assert json.loads(plugin[".claude-plugin/plugin.json"])["description"].endswith(sentence)
    for skill in (plugin[SKILL_PATH], codex[SKILL_PATH]):
        description = _skill_description(skill)
        assert description.endswith(sentence)
        assert len(description) <= 1024  # the limit of the Agent Skills format
        assert ": " not in description and " #" not in description  # stays plain YAML text
        assert build_dist.SYNTHETIC_ONLY_SENTENCE not in description
    for readme in (plugin["README.md"], codex["README.md"], example["cyc8_demo/README.md"]):
        text = readme.decode("utf-8")
        assert note in text and build_dist.SYNTHETIC_ONLY_NOTE not in text
        assert "{{" not in text

    # The self-contained build has its own manifest template; a stand-in for the
    # executable is enough to stage it.
    binary = tmp_path / "frozen"
    binary.mkdir()
    (binary / "ringpepcert-mcp.exe").write_bytes(b"stand-in")
    out = tmp_path / "out"
    assert (
        build_dist.main(["--out", str(out), "--only", "binary-mcpb", "--binary-dir", str(binary)])
        == 0
    )
    manifest = json.loads((out / "staging" / "binary-mcpb" / "manifest.json").read_text("utf-8"))
    assert manifest["description"].endswith(sentence)
    assert "that exist" in manifest["user_config"]["allowed_directories"]["description"]


def test_bundle_state_sentence_follows_the_bundle_kinds(
    build_dist: ModuleType, tmp_path: Path
) -> None:
    """The sentence is tied to the set of built-in bundle kinds, not written into the templates.

    Synthetic examples only: the synthetic-only sentence and note. Synthetic plus B2: the B2
    sentence and note. Any other set (here a frozen_release bundle) has no sentence yet, so
    the build stops before it stages anything, instead of shipping an old description.
    """
    bundles = tmp_path / "src" / "ringpepcert" / "data" / "bundles"
    bundles.mkdir(parents=True)
    (bundles / "a.bundle.json").write_bytes(b'{"bundle_kind": "synthetic_fixture"}\n')
    assert build_dist.builtin_bundle_kinds("ringpepcert", tmp_path) == {
        "a.bundle.json": "synthetic_fixture"
    }
    (bundles / "b.bundle.json").write_bytes(b'{"bundle_kind": "frozen_release"}\n')
    kinds = build_dist.builtin_bundle_kinds("ringpepcert", tmp_path)
    assert kinds == {"a.bundle.json": "synthetic_fixture", "b.bundle.json": "frozen_release"}
    with pytest.raises(build_dist.BuildError, match="no description sentence"):
        build_dist.bundle_state_texts(kinds.values())

    project = build_dist.read_project()
    template = "a\n\n{{BUNDLE_NOTE}}\n\nb {{VERSION}}\n"
    synthetic = dataclasses.replace(project, bundle_kinds=frozenset({"synthetic_fixture"}))
    assert build_dist.with_bundle_state("Text. ", synthetic) == (
        "Text. " + build_dist.SYNTHETIC_ONLY_SENTENCE
    )
    assert build_dist.fill_tokens(template, synthetic, Path("t")) == (
        f"a\n\n{build_dist.SYNTHETIC_ONLY_NOTE}\n\nb {project.version}\n"
    )
    both = dataclasses.replace(
        project, bundle_kinds=frozenset({"synthetic_fixture", "baseline_b2_dev"})
    )
    assert build_dist.with_bundle_state("Text.", both) == (
        "Text. " + build_dist.B2_BASELINE_SENTENCE
    )
    assert build_dist.B2_BASELINE_NOTE in build_dist.fill_tokens(template, both, Path("t"))
    # The B2 note speaks of the synthetic example too, so B2 alone has no sentence yet.
    alone = dataclasses.replace(project, bundle_kinds=frozenset({"baseline_b2_dev"}))
    with pytest.raises(build_dist.BuildError, match="no description sentence"):
        build_dist.with_bundle_state("Text.", alone)


@pytest.mark.regression
def test_regression_skill_description_must_stay_plain_yaml(
    build_dist: ModuleType, dist: Path, tmp_path: Path
) -> None:
    """Trap: ``description: ... only: real ...`` is not a text for a YAML parser (": " starts
    a mapping), so a sentence with a colon appended by the build would break the skill."""
    skill = dist / "staging" / "claude-plugin" / "skills" / "ringpepcert-contact-report"
    build_dist.check_skill(skill / "SKILL.md")

    folder = tmp_path / "ringpepcert-contact-report"
    folder.mkdir()
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    sentence = build_dist.RING_SENTENCE
    assert text.count(sentence) == 1
    (folder / "SKILL.md").write_text(
        text.replace(sentence, "This version ships an example only: no probabilities."),
        encoding="utf-8",
        newline="\n",
    )
    with pytest.raises(build_dist.BuildError, match="YAML"):
        build_dist.check_skill(folder / "SKILL.md")


def test_install_guide_names_every_release_file_and_the_first_start_step() -> None:
    """docs/INSTALL.md follows the build: the four files, the check step, the pre-download."""
    guide = (REPO_ROOT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    for suffix in ("-uv.mcpb", "-claude-plugin.zip", "-codex.zip", "-example-cyc8_demo.zip"):
        assert f"ringpepcert-<version>{suffix}" in guide, suffix
    assert "Verify installation" in guide
    assert "uv run --directory <absolute-path>/server server.py" in guide
    assert "--update-lock" in guide


# --------------------------------------------------------------------------- real start


def _structured(result: Any) -> dict[str, Any]:
    assert not result.is_error, result.content
    content = result.structured_content
    assert isinstance(content, dict)
    inner = content.get("result")
    return inner if set(content) == {"result"} and isinstance(inner, dict) else content


@pytest.mark.anyio
async def test_unzipped_bundle_serves_the_three_tools(dist: Path, tmp_path: Path) -> None:
    """The install check of docs/INSTALL.md, without a host: the unzipped extension analyses
    the unzipped example archive and reports what the example README says."""
    from mcp import Client, StdioServerParameters

    tree = tmp_path / "unzipped bundle"  # a space in the path, as under "Program Files"
    with zipfile.ZipFile(_one(dist, "*-uv.mcpb")) as bundle:
        bundle.extractall(tree)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    allowed = tmp_path / "allowed"
    # Explorer's "Extract all" makes a folder named after the archive; the case folder is
    # then one level below the folder the user sees.
    example = _one(dist, "*-example-cyc8_demo.zip")
    unzipped_example = allowed / example.stem
    with zipfile.ZipFile(example) as bundle:
        bundle.extractall(unzipped_example)
    readme = (unzipped_example / "cyc8_demo" / "README.md").read_text(encoding="utf-8")

    # The package must come from the unzipped tree, not from the development install.
    # A script in the same folder as server.py sees the same import path as server.py.
    probe = tree / "probe_import.py"
    probe.write_text(
        "import ringpepcert\nprint(ringpepcert.__file__)\n", encoding="utf-8", newline="\n"
    )
    clean = {
        k: v
        for k, v in os.environ.items()
        if k != "PYTHONPATH" and not k.startswith("RINGPEPCERT_")
    }
    done = subprocess.run(
        [sys.executable, str(probe)],
        cwd=elsewhere,
        env=clean,
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(done.stdout.strip()).resolve().is_relative_to(tree.resolve())

    # The stdio client passes only a short allow-list of environment variables to the
    # child (no PYTHONPATH, no RINGPEPCERT_*), plus what is given here.
    server = StdioServerParameters(
        command=sys.executable,
        args=[
            str(tree / "server.py"),
            "--allow-dir",
            str(allowed),
            "--state-dir",
            str(tmp_path / "state"),
        ],
        env={"PYTHONDONTWRITEBYTECODE": "1"},
        cwd=elsewhere,
    )
    async with Client(server, read_timeout_seconds=120) as client:
        listed = await client.list_tools()
        assert sorted(tool.name for tool in listed.tools) == sorted(TOOLS)

        # One pass through the tools: the bundled model bundle (data/bundles) and the
        # report template (report/templates) are found from the unzipped tree.
        validated = _structured(
            await client.call_tool("validate_case", {"path": str(unzipped_example)})
        )
        assert validated["status"] == "supported", validated
        analysed = _structured(
            await client.call_tool("analyze_case", {"case_handle": validated["case_handle"]})
        )
        assert analysed["status"] == "completed", analysed
        report = Path(analysed["report_path"])
        assert report.is_file() and report.resolve().is_relative_to(allowed.resolve())
        summary = _structured(await client.call_tool("get_report", {"run_id": analysed["run_id"]}))

    header = summary["header"]
    assert header["bundle_kind"] == "synthetic_fixture"
    # The numbers the example README promises are the numbers the tool reports.
    assert header["candidate_count"] == header["scored_count"] == 133
    assert header["withheld_count"] == 0
    assert "133" in readme
    promised = {0.02, 0.1, 0.25, 0.45, 0.65, 0.8}
    assert all(str(value) in readme for value in promised)
    assert {row["p_contact"] for row in summary["scored"]} <= promised
    assert report.resolve().is_relative_to((unzipped_example / "cyc8_demo").resolve())


@pytest.mark.anyio
async def test_uv_run_starts_the_locked_server(dist: Path, tmp_path: Path) -> None:
    """Start the unzipped extension as a host does, with ``uv run``, and keep uv to the lock.

    ``--locked`` makes uv stop instead of resolving anew when ``uv.lock`` does not fit
    ``pyproject.toml``, so a pass shows that this uv accepts the shipped lock as it is.
    The environment is created inside the unzipped tree under ``tmp_path``.
    """
    if os.environ.get("RINGPEPCERT_TEST_UV_RUN") != "1":
        pytest.skip("installs packages with uv; set RINGPEPCERT_TEST_UV_RUN=1 to run it")
    uv = shutil.which("uv")
    assert uv is not None, "RINGPEPCERT_TEST_UV_RUN=1 needs uv on PATH"
    from mcp import Client, StdioServerParameters

    tree = tmp_path / "unzipped bundle"
    with zipfile.ZipFile(_one(dist, "*-uv.mcpb")) as bundle:
        bundle.extractall(tree)
    lock = (tree / "uv.lock").read_bytes()
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    server = StdioServerParameters(
        command=uv,
        args=[
            "run",
            "--locked",
            "--directory",
            str(tree),
            "server.py",
            "${user_config.allowed_directories}",  # what Desktop passes when nothing is chosen
            str(allowed),
            "--state-dir",
            str(tmp_path / "state"),
        ],
        cwd=tmp_path,
    )
    async with Client(server, read_timeout_seconds=900) as client:
        listed = await client.list_tools()
        assert sorted(tool.name for tool in listed.tools) == sorted(TOOLS)
    assert (tree / "uv.lock").read_bytes() == lock
    assert (tree / ".venv").is_dir()
