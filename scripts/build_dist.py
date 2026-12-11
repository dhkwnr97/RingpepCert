#!/usr/bin/env python3
"""Build the distributable archives of RingpepCert. Standard library only.

Usage::

    python scripts/build_dist.py [--out dist] [--only TARGET]... [--binary-dir DIR]
    python scripts/build_dist.py --update-lock      # rewrite packaging/server-uv.lock

Targets (``--only`` can be repeated; without it the first four are built, and
``binary-mcpb`` is added when ``--binary-dir`` is given):

``uv-mcpb``
    ``<name>-<version>-uv.mcpb``. A Claude Desktop extension (MCPB manifest 0.4, server
    type ``uv``). The host starts ``uv run --directory <extension dir> server.py``.
``claude-plugin``
    ``<name>-<version>-claude-plugin.zip``. A Claude plugin: skill, ``.mcp.json`` and the
    same server tree under ``server/``.
``codex``
    ``<name>-<version>-codex.zip``. A ``config.toml`` block for Codex, the server tree and
    the skill.
``example``
    ``<name>-<version>-example-cyc8_demo.zip``. The synthetic example input
    ``examples/synthetic/cyc8_demo`` with a short README, so that a person who received
    only an archive has a folder to try the tool on. It is the one input the built-in
    synthetic bundle scores.
``binary-mcpb``
    ``<name>-<version>-binary-<platform>.mcpb``. Wraps a PyInstaller one-folder build that
    already exists at ``--binary-dir`` (see ``packaging/pyinstaller/ringpepcert-mcp.spec``).

The server tree is the same in every archive: a generated deploy-only ``pyproject.toml``
(a ``[project]`` table only, so uv installs the dependencies and does not build the
folder), ``uv.lock``, ``.python-version``, a three-line ``server.py`` and a copy of
``src/ringpepcert`` without ``research/``. The package is imported from the folder next to
``server.py``; it is not installed.

The licence. ``license`` in the root ``pyproject.toml`` (an SPDX expression, PEP 639) is
written into both extension manifests and into ``plugin.json``; the templates do not hold
it, so ``pyproject.toml`` stays its one source. The root ``LICENSE`` file is copied, byte
for byte, to the top level of every archive that holds the server (both ``.mcpb`` files,
the plugin and the Codex archive). The example archive holds the synthetic input only.
The build stops when ``pyproject.toml`` has no ``license`` text or ``LICENSE`` is missing.

The lock. ``uv run`` installs what ``uv.lock`` names and resolves anew only when the lock
does not fit ``pyproject.toml``. Without a lock every user's first start would resolve the
open-ended version ranges on that day, so the installed packages would not be the ones the
tests ran with. The lock is kept in the repository as ``packaging/server-uv.lock`` and
copied into the server tree. The build stops when it is stale, that is when it does not
state the name, version, ``requires-python`` and requirements of the generated
``pyproject.toml`` (uv treats each of these as a reason to resolve again), and when it
names a package version that the development lock ``uv.lock`` does not hold (then the
tests ran with something else). ``--update-lock`` rewrites it; that step runs ``uv lock``
and needs the network, the build itself needs neither.

Each target is first written as a plain folder under ``<out>/staging/<target>/`` (kept, so
that ``mcpb validate`` and ``claude plugin validate`` can be run on it) and then zipped.
Archives are deterministic: entries sorted by name, fixed file modes, and for each entry a
date computed from its own name and bytes (see ``entry_timestamp`` for why it is not one
fixed date), so the same sources give the same bytes and the same SHA-256.

Checks made before an archive is written: text files are UTF-8 without a byte-order mark
and without carriage returns, JSON and TOML files parse, no file name ends in ``.log`` or
``.map`` (``mcpb pack`` drops those silently), the plugin has no top-level ``bin/`` (Claude
refuses to install such a plugin), and the skill front matter uses only the fields that
every host accepts and names the licence of ``pyproject.toml``.

The bundle-state sentence. The descriptions a user reads before the first run (extension
manifests, plugin, skill) promise contact probabilities; what a build can give for a real
prediction depends on the built-in model bundles. The build therefore appends one sentence
chosen by the set of built-in bundle kinds (``bundle_state_texts``), and puts a Korean note
of the same content into the three README files. Only synthetic examples: real
predictions get no probabilities. A ``baseline_b2_dev`` bundle besides: probabilities for
real predictions only for its engine and condition, calibrated on DEV, not evaluated on
TEST, provisional labels. Any other set of kinds stops the build until a sentence for it
is written here, so that a new kind of bundle cannot ship under an old description.

Version strings. ``pyproject.toml`` holds a PEP 440 version. The MCPB manifest
specification defines ``version`` as a semantic version (``mcpb validate`` 2.1.2 does not
enforce it), so ``semver_from_pep440`` converts it. ``plugin.json`` and the skill metadata
accept any text and get the same converted value. File names and the generated
``pyproject.toml`` keep the PEP 440 text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"

TARGETS: tuple[str, ...] = ("uv-mcpb", "claude-plugin", "codex", "example", "binary-mcpb")
DEFAULT_TARGETS: tuple[str, ...] = ("uv-mcpb", "claude-plugin", "codex", "example")
TOOL_NAMES: tuple[str, ...] = ("validate_case", "analyze_case", "get_report")
SKILL_NAME = "ringpepcert-contact-report"
BINARY_NAME = "ringpepcert-mcp"
STAGING_DIRNAME = "staging"

# The lock of the server tree, kept in the repository and shipped as ``uv.lock``.
SERVER_LOCK = PACKAGING / "server-uv.lock"
LOCK_NAME = "uv.lock"

# The licence text at the repository root; copied to the top of each archive with a server.
LICENSE_NAME = "LICENSE"

# The example input that is shipped as its own archive, and the engine name it must carry.
# The engine check keeps anything but the synthetic fixture out of a release file.
EXAMPLE_ID = "cyc8_demo"
EXAMPLE_ENGINE = "synthetic-fixture"

# Built-in model bundles, the kind that marks a hand-written example and the kind of the
# DEV-calibrated B2 baseline.
BUNDLE_GLOB = "*.bundle.json"
SYNTHETIC_KIND = "synthetic_fixture"
B2_KIND = "baseline_b2_dev"
# Appended to the descriptions; one sentence per set of built-in bundle kinds (see
# ``bundle_state_texts``). No colon followed by a blank and no " #": the skill description
# is an unquoted YAML value.
SYNTHETIC_ONLY_SENTENCE = (
    "This version ships a synthetic example bundle only, so real predictions get "
    "pose-support counts and distances and no probabilities."
)
SYNTHETIC_ONLY_NOTE_KO = (
    "이 버전에는 합성 예제 번들만 들어 있다. 실제 예측을 넣으면 확률은 나오지 않고 "
    "포즈 지지수와 거리만 나온다. 합성 예제의 확률은 손으로 적은 예시 숫자다."
)
B2_BASELINE_SENTENCE = (
    "Probabilities for real predictions come only from a B2 baseline bundle for Protenix-v2 "
    "predictions made with the experimental receptor structure given as a template "
    "(calibrated on DEV data only, not evaluated on TEST, provisional labels), and the tool "
    "asks for that condition; other real predictions get pose-support counts and distances "
    "and no probabilities."
)
B2_BASELINE_NOTE_KO = (
    "이 버전에는 모델 번들이 두 종류 들어 있다. 합성 예제 번들(`synthetic_fixture`)은 동작 확인용이며 "
    "그 확률은 손으로 적은 예시 숫자다. B2 기준선 번들(`baseline_b2_dev`)은 실험으로 얻은 수용체 "
    "구조를 주형(template)으로 주고 만든 Protenix-v2 예측에만 쓰인다. 그 확률은 다섯 포즈 가운데 "
    "4.5 Å 안에 든 포즈 수를 프로젝트 벤치마크의 DEV 자료로만 보정한 값이며, TEST로 평가하지 않았고 "
    "라벨 근거는 잠정(`provisional`)이다. Protenix 출력 폴더를 넣으면 도구가 이 조건을 묻는다. "
    "그 밖의 실제 예측에는 확률 없이 포즈 지지수와 거리만 나온다."
)
# The descriptions for each set of built-in bundle kinds: (English sentence, Korean note).
BUNDLE_STATE_TEXTS: dict[frozenset[str], tuple[str, str]] = {
    frozenset({SYNTHETIC_KIND}): (SYNTHETIC_ONLY_SENTENCE, SYNTHETIC_ONLY_NOTE_KO),
    frozenset({SYNTHETIC_KIND, B2_KIND}): (B2_BASELINE_SENTENCE, B2_BASELINE_NOTE_KO),
}

# A zip entry stores a local date and time in steps of two seconds, 1980-01-01 00:00:00 at
# the earliest. ``entry_timestamp`` picks one of this many steps after that moment.
ZIP_EPOCH = datetime(1980, 1, 1)
ZIP_TIME_STEPS = 40 * 365 * 86400 // 2  # two-second steps in 40 years of 365 days

BOM = b"\xef\xbb\xbf"
TEXT_SUFFIXES = frozenset({".json", ".md", ".toml", ".py", ".j2", ".txt", ".cif", ".lock"})
TOML_SUFFIXES = frozenset({".toml", ".lock"})
TEXT_NAMES = frozenset({".python-version", "SHA256SUMS", LICENSE_NAME})
FORBIDDEN_SUFFIXES = (".log", ".map")
JUNK_NAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini", "__MACOSX", "__pycache__"})
COMPILED_SUFFIXES = frozenset({".pyc", ".pyo"})

# The six front-matter fields of the Agent Skills specification. Hosts other than Claude
# Code reject a SKILL.md that has any other key.
SKILL_KEYS = frozenset(
    {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
)
SKILL_DESCRIPTION_MAX = 1024
SKILL_COMPATIBILITY_MAX = 500

# Limits Claude documents for an uploaded plugin.
PLUGIN_MAX_FILES = 5000
PLUGIN_MAX_BYTES = 200 * 1024 * 1024

SERVER_PY = "import sys\nimport ringpepcert.mcp_server\nsys.exit(ringpepcert.mcp_server.main(sys.argv[1:]))\n"


class BuildError(Exception):
    """A problem that stops the build. The message says what to change."""


@dataclass(frozen=True)
class Project:
    """What the build takes from the root ``pyproject.toml`` and ``.python-version``."""

    name: str
    version: str  # PEP 440 text, as written in pyproject.toml
    semver: str  # the same version as a semantic version
    requires_python: str
    dependencies: tuple[str, ...]
    license: str  # SPDX expression, as written in pyproject.toml
    license_file: Path  # the root LICENSE file
    python_pin: str  # MAJOR.MINOR written to .python-version
    bundle_kinds: frozenset[str]  # the bundle_kind values of the built-in model bundles


# --------------------------------------------------------------------------- versions

_PEP440_SUPPORTED = re.compile(
    r"^(?P<release>\d+(?:\.\d+){0,2})"
    r"(?:(?P<pre_label>a|b|rc)(?P<pre_n>\d+))?"
    r"(?:\.dev(?P<dev_n>\d+))?$"
)


def semver_from_pep440(version: str) -> str:
    """Convert a normalised PEP 440 version to a semantic version (semver 2.0.0).

    Supported forms and their images::

        X[.Y[.Z]]              ->  X.Y.Z          (missing parts become 0)
        X[.Y[.Z]]{a|b|rc}N     ->  X.Y.Z-{a|b|rc}.N
        X[.Y[.Z]].devN         ->  X.Y.Z-0.dev.N

    Examples: ``0.1.0.dev0`` -> ``0.1.0-0.dev.0``; ``1.2rc1`` -> ``1.2.0-rc.1``;
    ``1.0`` -> ``1.0.0``.

    Why only these. A host compares versions by semver precedence, so the conversion must
    not reverse an order that PEP 440 defines. For one release ``X.Y.Z`` PEP 440 orders
    ``.devN < aN < bN < rcN < release``, and within each kind by the number ``N``. The
    images keep that order by the rules of semver 2.0.0, section 11:

    * A version with a pre-release part sorts before the same version without one, so
      every image of ``.devN``, ``aN``, ``bN`` and ``rcN`` is below the release.
    * Pre-release parts are compared identifier by identifier, left to right. The first
      identifier of a dev image is the number ``0``; the first identifier of the others is
      ``a``, ``b`` or ``rc``. A numeric identifier is always lower than an alphanumeric
      one, so dev is below ``a``, ``b`` and ``rc``. This is the reason for the leading
      ``0``: with ``dev`` in first place the comparison would be alphabetic and would put
      dev between ``b`` and ``rc``.
    * ``a < b < rc`` holds in the ASCII order that semver uses for alphanumeric
      identifiers.
    * The last identifier ``N`` is numeric, so it is compared as a number (``a.10`` is
      above ``a.2``), as PEP 440 does. It is written without leading zeros, which semver
      requires of numeric identifiers.
    * Rejected: a dev release of a pre-release (``1.0a1.dev2`` sorts before ``1.0a1`` in
      PEP 440, but ``a.1.dev.2`` sorts after ``a.1`` in semver), post-releases and local
      versions (semver build metadata carries no precedence, so they would compare equal
      to the release), epochs, and release numbers with more than three parts.
    """
    match = _PEP440_SUPPORTED.match(version)
    if match is None or (match["pre_label"] and match["dev_n"] is not None):
        raise BuildError(
            f"version {version!r} has no order-preserving semantic version. Use X.Y.Z, "
            "X.Y.ZaN, X.Y.ZbN, X.Y.ZrcN or X.Y.Z.devN in pyproject.toml."
        )
    numbers = [int(part) for part in match["release"].split(".")]
    numbers += [0] * (3 - len(numbers))
    core = ".".join(str(n) for n in numbers)
    if match["pre_label"]:
        return f"{core}-{match['pre_label']}.{int(match['pre_n'])}"
    if match["dev_n"] is not None:
        return f"{core}-0.dev.{int(match['dev_n'])}"
    return core


_CLAUSE = re.compile(r"^(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+){0,2})$")


def _version_tuple(text: str) -> tuple[int, int, int]:
    numbers = [int(part) for part in text.split(".")]
    numbers += [0] * (3 - len(numbers))
    return (numbers[0], numbers[1], numbers[2])


def python_pin_allowed(pin: str, requires_python: str) -> bool:
    """True when the interpreter line ``pin`` (MAJOR.MINOR) satisfies ``requires_python``.

    The pin stands for its first release ``MAJOR.MINOR.0``; each comma-separated clause of
    ``requires_python`` is compared with that. Only the operators ``>=``, ``>``, ``<=``,
    ``<``, ``==`` and ``!=`` on plain versions are understood. Any other clause (``~=``,
    wildcards) raises ``BuildError`` rather than being guessed.

    Example: pin ``3.13`` against ``>=3.12,<3.15`` gives (3,13,0) >= (3,12,0) and
    (3,13,0) < (3,15,0), so True; pin ``3.15`` gives False at the second clause.
    """
    if re.fullmatch(r"\d+\.\d+", pin) is None:
        raise BuildError(f".python-version must be MAJOR.MINOR, found {pin!r}")
    value = _version_tuple(pin)
    for raw in requires_python.split(","):
        clause = _CLAUSE.match(raw.strip())
        if clause is None:
            raise BuildError(
                f"requires-python clause {raw.strip()!r} is not understood by build_dist.py; "
                "extend python_pin_allowed()."
            )
        operator, bound = clause[1], _version_tuple(clause[2])
        holds = {
            ">=": value >= bound,
            ">": value > bound,
            "<=": value <= bound,
            "<": value < bound,
            "==": value == bound,
            "!=": value != bound,
        }[operator]
        if not holds:
            return False
    return True


def python_lower_bound(requires_python: str) -> str:
    """The ``>=X.Y`` clause of ``requires_python``, for ``compatibility.runtimes.python``."""
    for raw in requires_python.split(","):
        clause = _CLAUSE.match(raw.strip())
        if clause is not None and clause[1] == ">=":
            return f">={clause[2]}"
    raise BuildError(f"requires-python {requires_python!r} has no '>=' clause")


# --------------------------------------------------------------------------- file helpers


def read_text_strict(path: Path) -> str:
    """Read a UTF-8 text file; refuse a byte-order mark, carriage returns and bad bytes."""
    data = path.read_bytes()
    if data.startswith(BOM):
        raise BuildError(
            f"{path} starts with a UTF-8 byte-order mark (EF BB BF). Save it as UTF-8 "
            "without BOM; hosts do not load connector files that start with one."
        )
    if b"\r" in data:
        raise BuildError(f"{path} contains carriage returns. Save it with LF line ends.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BuildError(f"{path} is not valid UTF-8: {exc}") from exc


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, value: object) -> None:
    write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def load_json_template(path: Path) -> dict:
    try:
        value = json.loads(read_text_strict(path))
    except json.JSONDecodeError as exc:
        raise BuildError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise BuildError(f"{path} must hold a JSON object")
    return value


def bundle_state_texts(kinds: Iterable[str]) -> tuple[str, str]:
    """The English sentence and the Korean note that describe this set of built-in bundle kinds.

    Raises ``BuildError`` for a set that has no texts in ``BUNDLE_STATE_TEXTS``: a build
    whose descriptions do not say what its bundles can give must not be made.
    """
    key = frozenset(kinds)
    texts = BUNDLE_STATE_TEXTS.get(key)
    if texts is None:
        raise BuildError(
            f"the built-in model bundles have the kind(s) {', '.join(sorted(key)) or 'none'}, "
            "and build_dist.py has no description sentence for that set. Add one to "
            "BUNDLE_STATE_TEXTS that says what this build can give for a real prediction."
        )
    return texts


def fill_tokens(text: str, project: Project, source: Path) -> str:
    """Fill ``{{VERSION}}``, ``{{SEMVER}}`` and ``{{BUNDLE_NOTE}}`` of a README template.

    ``{{BUNDLE_NOTE}}`` stands on a line of its own. It becomes the Korean note of
    ``bundle_state_texts`` for the built-in bundle kinds.
    """
    filled = text.replace("{{VERSION}}", project.version).replace("{{SEMVER}}", project.semver)
    filled = filled.replace("{{BUNDLE_NOTE}}", bundle_state_texts(project.bundle_kinds)[1])
    if "{{" in filled:
        raise BuildError(f"{source} has a placeholder that build_dist.py does not know")
    return filled


def with_bundle_state(description: str, project: Project) -> str:
    """``description`` plus the sentence of ``bundle_state_texts`` for the built-in bundle kinds."""
    sentence = bundle_state_texts(project.bundle_kinds)[0]
    return f"{description.rstrip()} {sentence}"


def with_license(document: dict, project: Project, source: Path) -> dict:
    """``document`` with ``license`` set to the licence of pyproject.toml, after ``author``.

    A template that sets ``license`` itself is refused: two places for one value would
    drift apart. Without an ``author`` key the licence goes last.
    """
    if "license" in document:
        raise BuildError(
            f"{source} sets 'license'; remove it. The build writes the licence of "
            "pyproject.toml there."
        )
    filled: dict = {}
    for key, value in document.items():
        filled[key] = value
        if key == "author":
            filled["license"] = project.license
    filled.setdefault("license", project.license)
    return filled


def iter_files(tree: Path) -> list[Path]:
    """All files under ``tree``, sorted by their POSIX relative path."""
    files = [p for p in tree.rglob("*") if p.is_file()]
    return sorted(files, key=lambda p: p.relative_to(tree).as_posix())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# --------------------------------------------------------------------------- project


def builtin_bundle_kinds(name: str, root: Path = ROOT) -> dict[str, str]:
    """``bundle_kind`` of every model bundle that ships inside the package, by file name."""
    folder = root / "src" / name / "data" / "bundles"
    return {
        path.name: str(load_json_template(path).get("bundle_kind"))
        for path in sorted(folder.glob(BUNDLE_GLOB))
    }


def read_project(root: Path = ROOT) -> Project:
    """Read name, version, requires-python, dependencies and the licence of the project.

    The values come from the root ``pyproject.toml``; the licence text is the root
    ``LICENSE`` file, which must exist.
    """
    pyproject = root / "pyproject.toml"
    try:
        table = tomllib.loads(read_text_strict(pyproject))["project"]
        name = str(table["name"])
        version = str(table["version"])
        requires_python = str(table["requires-python"])
        dependencies = tuple(str(dep) for dep in table["dependencies"])
    except (OSError, KeyError, tomllib.TOMLDecodeError) as exc:
        raise BuildError(f"cannot read the [project] table of {pyproject}: {exc!r}") from exc

    # PEP 639 form only: the older table form (license = {text = ...}) is no SPDX expression.
    license_expression = table.get("license")
    if not isinstance(license_expression, str) or not license_expression.strip():
        raise BuildError(
            f"{pyproject} has no licence: the [project] table needs license = "
            '"<SPDX expression>" (PEP 639, for example license = "MIT") and '
            f'license-files = ["{LICENSE_NAME}"]. The manifests and archives carry it.'
        )
    license_file = root / LICENSE_NAME
    if not license_file.is_file():
        raise BuildError(
            f"{license_file} is missing. Every archive that holds the server ships the licence "
            f"text; put it in {LICENSE_NAME} at the repository root."
        )
    read_text_strict(license_file)  # UTF-8 without byte-order mark and carriage returns

    pin = read_text_strict(root / ".python-version").strip()
    if not python_pin_allowed(pin, requires_python):
        raise BuildError(
            f".python-version {pin!r} is outside requires-python {requires_python!r}; "
            "change one of them."
        )

    # The bundled package is a plain folder, not an installed distribution, so the version
    # it reports must be a literal in the source and must agree with pyproject.toml.
    init_text = read_text_strict(root / "src" / name / "__init__.py")
    literal = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', init_text, re.MULTILINE)
    if literal is None or literal[1] != version:
        found = literal[1] if literal else "no literal"
        raise BuildError(
            f"src/{name}/__init__.py __version__ ({found}) differs from pyproject.toml "
            f"version ({version}); make them equal."
        )

    kinds = builtin_bundle_kinds(name, root)
    if not kinds:
        raise BuildError(
            f"src/{name}/data/bundles holds no {BUNDLE_GLOB} file; the archives need at least "
            "the synthetic example bundle (scripts/make_synthetic_bundle.py writes it)."
        )
    bundle_kinds = frozenset(kinds.values())
    bundle_state_texts(bundle_kinds)  # stop here, before anything is staged, for an unknown set
    return Project(
        name=name,
        version=version,
        semver=semver_from_pep440(version),
        requires_python=requires_python,
        dependencies=dependencies,
        license=license_expression.strip(),
        license_file=license_file,
        python_pin=pin,
        bundle_kinds=bundle_kinds,
    )


def deploy_pyproject(project: Project) -> str:
    """Text of the deploy-only ``pyproject.toml``: a ``[project]`` table and nothing else.

    Values are written as TOML basic strings. ``json.dumps`` produces the same escapes
    that TOML basic strings use (``\\"``, ``\\\\``, ``\\uXXXX``, control characters), and the
    result is parsed again and compared with the input, so a dependency with quotes in an
    environment marker cannot be written wrongly without the build failing.
    """

    def quoted(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    lines = [
        "# Generated by scripts/build_dist.py from the root pyproject.toml. Do not edit.",
        "# Deploy-only project: there is no [build-system] table, so uv installs the",
        "# dependencies and does not build this folder. server.py imports the ringpepcert/",
        "# folder next to it.",
        "[project]",
        f"name = {quoted(project.name)}",
        f"version = {quoted(project.version)}",
        f"requires-python = {quoted(project.requires_python)}",
        "dependencies = [",
        *[f"    {quoted(dep)}," for dep in project.dependencies],
        "]",
        "",
    ]
    text = "\n".join(lines)
    expected = {
        "project": {
            "name": project.name,
            "version": project.version,
            "requires-python": project.requires_python,
            "dependencies": list(project.dependencies),
        }
    }
    if tomllib.loads(text) != expected:
        raise BuildError("the generated pyproject.toml does not parse back to the project data")
    return text


# --------------------------------------------------------------------------- lock

_UPDATE_LOCK_HINT = (
    "Rewrite it with: python scripts/build_dist.py --update-lock (runs 'uv lock'; needs uv "
    "and the network)."
)
_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*(.*)$")
_SPECIFIER_TEXT = re.compile(r"[<>=!~0-9A-Za-z.*+,\s]*")


def _normal_name(name: str) -> str:
    """A distribution name as package indexes compare it: lower case, ``-_.`` runs as ``-``."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _normal_specifier(text: str) -> str:
    """Version clauses without blanks, sorted: ``">=3.12, <3.15"`` equals ``">=3.12,<3.15"``."""
    clauses = (re.sub(r"\s+", "", clause) for clause in text.split(","))
    return ",".join(sorted(clause for clause in clauses if clause))


def requirement_key(requirement: str) -> tuple[str, str]:
    """``(name, version clauses)`` of a requirement of the form ``name<version clauses>``.

    Extras, environment markers and direct references are refused instead of being
    guessed: the lock stores them in other fields, and a comparison that ignored them
    could call a stale lock current.
    """
    match = _REQUIREMENT.match(requirement)
    if match is None or _SPECIFIER_TEXT.fullmatch(match[2]) is None:
        raise BuildError(
            f"requirement {requirement!r} is not of the form 'name<version clauses>'; the "
            "lock check of build_dist.py understands no extras, markers or URLs. Extend "
            "requirement_key() and check_server_lock() together."
        )
    return _normal_name(match[1]), _normal_specifier(match[2])


def _lock_versions(lock: dict) -> dict[str, set[str]]:
    versions: dict[str, set[str]] = {}
    for package in lock.get("package", []):
        versions.setdefault(_normal_name(str(package.get("name", ""))), set()).add(
            str(package.get("version", ""))
        )
    return versions


def check_server_lock(lock_text: str, project: Project, source: Path = SERVER_LOCK) -> None:
    """Stop when the lock does not belong to the deploy ``pyproject.toml`` of ``project``.

    uv uses a lock as it is only while the lock states what the project file states. Run
    with uv 0.6.17 on a staged tree (2026-12-09): changing the project version, one
    requirement, or ``requires-python`` each made ``uv lock --check`` fail, and then
    ``uv run`` resolves again on the user's computer. So all three are compared here,
    together with the project name and the kind of source (``virtual``: a project
    without a build system, which is what the server tree is).

    The comparison reads the lock as TOML and never calls uv, so the build stays free of
    tools and network. What it cannot show: that the lock is complete and consistent in
    itself. That is uv's own check and belongs to the step that writes the lock.
    """
    try:
        lock = tomllib.loads(lock_text)
    except tomllib.TOMLDecodeError as exc:
        raise BuildError(f"{source} does not parse as TOML: {exc}. {_UPDATE_LOCK_HINT}") from exc

    own = _normal_name(project.name)
    entries = [p for p in lock.get("package", []) if _normal_name(str(p.get("name", ""))) == own]
    if len(entries) != 1:
        raise BuildError(
            f"{source} must hold exactly one package entry for {project.name!r}, found "
            f"{len(entries)}. {_UPDATE_LOCK_HINT}"
        )
    entry = entries[0]

    problems: list[str] = []
    if entry.get("source") != {"virtual": "."}:
        problems.append(
            f"the project is locked as {entry.get('source')!r}, not as a virtual project"
        )
    if entry.get("version") != project.version:
        problems.append(
            f"it locks version {entry.get('version')!r}, the project is {project.version!r}"
        )
    locked_python = _normal_specifier(str(lock.get("requires-python", "")))
    if locked_python != _normal_specifier(project.requires_python):
        problems.append(
            f"it locks requires-python {lock.get('requires-python')!r}, the project has "
            f"{project.requires_python!r}"
        )

    locked: set[tuple[str, str]] = set()
    for item in entry.get("metadata", {}).get("requires-dist", []):
        if set(item) - {"name", "specifier"}:
            raise BuildError(
                f"{source}: the requirement entry {item!r} has fields the lock check of "
                "build_dist.py does not understand. Extend requirement_key() and "
                "check_server_lock() together."
            )
        locked.add(
            (_normal_name(str(item["name"])), _normal_specifier(str(item.get("specifier", ""))))
        )
    wanted = {requirement_key(dependency) for dependency in project.dependencies}
    if locked != wanted:
        problems.append(
            f"its requirements differ from pyproject.toml (only in pyproject.toml: "
            f"{sorted(wanted - locked)}; only in the lock: {sorted(locked - wanted)})"
        )
    versions = _lock_versions(lock)
    unlocked = sorted(name for name, _ in wanted if name not in versions)
    if unlocked:
        problems.append(f"it has no package entry for {unlocked}")
    if problems:
        raise BuildError(f"{source} is stale: " + "; ".join(problems) + f". {_UPDATE_LOCK_HINT}")


def check_lock_is_tested_set(
    lock_text: str,
    development_lock_text: str,
    project: Project,
    source: Path = SERVER_LOCK,
    *,
    hint: str = _UPDATE_LOCK_HINT,
) -> None:
    """Stop when the server lock names a package version the development lock does not hold.

    The tests run in the environment of the root ``uv.lock``. The server lock is the set a
    user installs. The claim "what was tested is what is installed" therefore needs: every
    (package, version) of the server lock is a (package, version) of the root lock. The
    reverse is not needed, since the root lock also holds the test, lint, build and
    research packages. The project's own entry is left out; ``check_server_lock`` covers it.

    This is a statement about versions only. Which files of a version are installed (wheel
    or source, platform) is decided by uv on the user's computer from the same lock entry.
    """
    tested = _lock_versions(tomllib.loads(development_lock_text))
    own = _normal_name(project.name)
    untested = [
        f"{name} {version} (uv.lock has {', '.join(sorted(tested.get(name, set()))) or 'no entry'})"
        for name, found in sorted(_lock_versions(tomllib.loads(lock_text)).items())
        if name != own
        for version in sorted(found - tested.get(name, set()))
    ]
    if untested:
        raise BuildError(
            f"{source} names package versions that the development lock uv.lock does not "
            f"hold, so the tests did not run with them: {'; '.join(untested)}. {hint}"
        )


def read_server_lock(project: Project, root: Path = ROOT) -> str:
    """Text of ``packaging/server-uv.lock`` after both checks; this is what gets shipped."""
    if not SERVER_LOCK.is_file():
        raise BuildError(f"{SERVER_LOCK} is missing. {_UPDATE_LOCK_HINT}")
    text = read_text_strict(SERVER_LOCK)
    check_server_lock(text, project, SERVER_LOCK)
    development_lock = root / LOCK_NAME
    if not development_lock.is_file():
        raise BuildError(
            f"{development_lock} is missing; the server lock is compared with it so that the "
            "archives install the package versions the tests ran with."
        )
    check_lock_is_tested_set(text, read_text_strict(development_lock), project, SERVER_LOCK)
    return text


def update_server_lock(root: Path = ROOT) -> Path:
    """Write ``packaging/server-uv.lock`` anew with ``uv lock``. Needs uv and the network.

    The deploy ``pyproject.toml`` and ``.python-version`` are written to a temporary
    folder and locked there, so nothing of the development environment is touched. The
    root ``uv.lock`` is copied in first: uv keeps the versions of an existing lock where
    they still fit (``uv lock --help``: only ``--upgrade`` ignores "pinned versions in any
    existing output file"), so the result names the versions the tests ran with instead of
    whatever is newest today. Seen on 2026-12-09 with uv 0.6.17: a lock made without that
    copy took uvicorn 0.56.0 where the root lock has 0.55.0; with it all 43 packages
    agreed. The result is checked like any lock before it replaces the old file.
    """
    uv = shutil.which("uv")
    if uv is None:
        raise BuildError("--update-lock runs 'uv lock', and uv is not on PATH")
    project = read_project(root)
    development_lock = read_text_strict(root / LOCK_NAME)
    # uv lock creates no environment, but a variable that points at the development
    # environment has no business in a run on another project.
    environment = {k: v for k, v in os.environ.items() if k != "UV_PROJECT_ENVIRONMENT"}
    with tempfile.TemporaryDirectory(prefix="ringpepcert-lock-") as folder:
        work = Path(folder)
        write_text(work / "pyproject.toml", deploy_pyproject(project))
        write_text(work / ".python-version", project.python_pin + "\n")
        write_text(work / LOCK_NAME, development_lock)
        done = subprocess.run(
            [uv, "lock"],
            cwd=work,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if done.returncode != 0:
            raise BuildError(f"'uv lock' failed with exit code {done.returncode}:\n{done.stderr}")
        text = (work / LOCK_NAME).read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    check_server_lock(text, project, Path("the new lock"))
    check_lock_is_tested_set(
        text,
        development_lock,
        project,
        Path("the new lock"),
        hint=(
            "The versions in uv.lock no longer fit the requirements. Bring uv.lock up to "
            "date first ('uv lock'), run the tests, then run --update-lock again."
        ),
    )
    write_text(SERVER_LOCK, text)
    return SERVER_LOCK


# --------------------------------------------------------------------------- staging


def _skip_source(relative: Path) -> bool:
    parts = relative.parts
    return (
        parts[0] == "research"
        or any(part in JUNK_NAMES for part in parts)
        or relative.suffix in COMPILED_SUFFIXES
    )


def stage_server_tree(dest: Path, project: Project, root: Path = ROOT) -> None:
    """Write the server tree: pyproject.toml, uv.lock, .python-version, server.py, the package."""
    write_text(dest / "pyproject.toml", deploy_pyproject(project))
    write_text(dest / LOCK_NAME, read_server_lock(project, root))
    write_text(dest / ".python-version", project.python_pin + "\n")
    write_text(dest / "server.py", SERVER_PY)

    source = root / "src" / project.name
    for path in iter_files(source):
        relative = path.relative_to(source)
        if _skip_source(relative):
            continue
        if path.is_symlink():
            raise BuildError(f"{path} is a symbolic link; the package must hold plain files")
        target = dest / project.name / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)

    if not (dest / project.name / "mcp_server.py").is_file():
        raise BuildError(
            f"src/{project.name}/mcp_server.py is missing; the archive could not start a server."
        )


def stage_license(stage: Path, project: Project) -> None:
    """Copy the root LICENSE, unchanged, to the top level of an archive that holds the server."""
    shutil.copyfile(project.license_file, stage / LICENSE_NAME)


def stage_skill(dest_skills: Path, project: Project) -> None:
    """Copy the one skill source; fill in its version line and the bundle-state sentence."""
    source = PACKAGING / "skill" / SKILL_NAME / "SKILL.md"
    text = read_text_strict(source)
    placeholder = '  version: "0.0.0"\n'
    if text.count(placeholder) != 1:
        raise BuildError(f"{source} must contain the line {placeholder.strip()!r} exactly once")
    licence_lines = [line for line in text.split("\n") if line.startswith("license:")]
    if licence_lines != [f"license: {project.license}"]:
        raise BuildError(
            f"{source} must have the front-matter line 'license: {project.license}' once (the "
            f"licence of pyproject.toml); found {licence_lines!r}"
        )
    lines = text.replace(placeholder, f'  version: "{project.semver}"\n').split("\n")
    found = [i for i, line in enumerate(lines) if line.startswith("description: ")]
    if len(found) != 1:
        raise BuildError(f"{source} must have exactly one line that starts with 'description: '")
    lines[found[0]] = with_bundle_state(lines[found[0]], project)
    write_text(dest_skills / SKILL_NAME / "SKILL.md", "\n".join(lines))


def stage_uv_mcpb(stage: Path, project: Project) -> None:
    template = PACKAGING / "mcpb-uv" / "manifest.template.json"
    manifest = with_license(load_json_template(template), project, template)
    manifest["version"] = project.semver
    manifest["description"] = with_bundle_state(manifest["description"], project)
    manifest["compatibility"]["runtimes"]["python"] = python_lower_bound(project.requires_python)
    write_json(stage / "manifest.json", manifest)
    stage_server_tree(stage, project)
    stage_license(stage, project)
    check_uv_manifest(stage)


def stage_claude_plugin(stage: Path, project: Project) -> None:
    source = PACKAGING / "claude-plugin"
    template = source / "plugin.template.json"
    plugin = with_license(load_json_template(template), project, template)
    plugin["version"] = project.semver
    plugin["description"] = with_bundle_state(plugin["description"], project)
    write_json(stage / ".claude-plugin" / "plugin.json", plugin)
    write_json(stage / ".mcp.json", load_json_template(source / "mcp.template.json"))
    readme = source / "README.template.md"
    write_text(stage / "README.md", fill_tokens(read_text_strict(readme), project, readme))
    stage_skill(stage / "skills", project)
    stage_server_tree(stage / "server", project)
    stage_license(stage, project)
    check_plugin(stage)


def stage_codex(stage: Path, project: Project) -> None:
    source = PACKAGING / "codex"
    readme = source / "README.template.md"
    write_text(stage / "README.md", fill_tokens(read_text_strict(readme), project, readme))
    config = read_text_strict(source / "config.template.toml")
    try:
        server = tomllib.loads(config)["mcp_servers"][project.name]
    except (KeyError, tomllib.TOMLDecodeError) as exc:
        raise BuildError(f"packaging/codex/config.template.toml: {exc!r}") from exc
    if server.get("command") != "uv" or "server.py" not in server.get("args", []):
        raise BuildError("packaging/codex/config.template.toml must start server.py with uv")
    check_codex_placeholder(config, project.name)
    write_text(stage / "codex-config.toml", config)
    stage_skill(stage / "skills", project)
    stage_server_tree(stage / "server", project)
    stage_license(stage, project)
    check_skill(stage / "skills" / SKILL_NAME / "SKILL.md")


def check_codex_placeholder(config: str, name: str) -> None:
    """Stop unless a Windows path pasted over the placeholder still gives valid TOML.

    The user replaces ``REPLACE_WITH_ABSOLUTE_PATH`` with the folder the archive was
    unzipped into. In a TOML basic string (double quotes) a backslash starts an escape:
    ``C:\\Users`` is an error for the whole file (``\\U`` wants eight hex digits) and
    ``D:\\tools\\new`` silently becomes a tab and a line feed. In a literal string (single
    quotes) every character stands for itself. So the placeholder must sit in a literal
    string, and both spellings of a Windows path are parsed here to prove it.
    """
    placeholder = "REPLACE_WITH_ABSOLUTE_PATH"
    for path in (r"C:\Users\me\ringpepcert-codex", r"D:\tools\new", "C:/Users/me/x", "/home/me/x"):
        try:
            args = tomllib.loads(config.replace(placeholder, path))["mcp_servers"][name]["args"]
        except tomllib.TOMLDecodeError as exc:
            raise BuildError(
                f"packaging/codex/config.template.toml: with the path {path!r} in place of "
                f"{placeholder} the block is not valid TOML ({exc}). Write the path argument "
                "as a literal string in single quotes."
            ) from exc
        if f"{path}/server" not in args:
            raise BuildError(
                f"packaging/codex/config.template.toml: the path {path!r} put in place of "
                f"{placeholder} does not reach uv unchanged (args: {args!r}). Write the path "
                "argument as a literal string in single quotes."
            )


def stage_example(stage: Path, project: Project, root: Path = ROOT) -> None:
    """Stage the synthetic example input as ``<EXAMPLE_ID>/`` with a README.

    Only the files that ``case.json`` names are copied (the manifest, the poses, the
    summaries), so a run folder left by trying the demo in place never gets into a release
    file. Everything sits under one top folder: whichever way the archive is unzipped, no
    loose file lands in the user's Downloads folder.
    """
    source = root / "examples" / "synthetic" / EXAMPLE_ID
    manifest = load_json_template(source / "case.json")
    if manifest.get("engine") != EXAMPLE_ENGINE:
        raise BuildError(
            f"{source / 'case.json'}: engine is {manifest.get('engine')!r}; only the synthetic "
            f"example ({EXAMPLE_ENGINE!r}) may be shipped as an example."
        )
    names = ["case.json", *manifest.get("poses", []), *(manifest.get("summaries") or [])]
    for name in names:
        path = source / str(name)
        if Path(str(name)).name != name or not path.is_file() or path.is_symlink():
            raise BuildError(
                f"{source / 'case.json'} names {name!r}, which is not a file beside it"
            )
        target = stage / EXAMPLE_ID / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    readme = PACKAGING / "example" / "README.template.md"
    if "README.md" in names:
        raise BuildError("the example must not hold a file named README.md of its own")
    write_text(
        stage / EXAMPLE_ID / "README.md", fill_tokens(read_text_strict(readme), project, readme)
    )


def stage_binary_mcpb(stage: Path, project: Project, binary_dir: Path | None) -> str:
    """Stage the binary extension and return the platform name used in the file name."""
    if binary_dir is None or not binary_dir.is_dir():
        raise BuildError(
            "binary-mcpb needs --binary-dir pointing to a PyInstaller one-folder build "
            f"(the folder that holds {BINARY_NAME} or {BINARY_NAME}.exe). Build it with "
            "packaging/pyinstaller/ringpepcert-mcp.spec first."
        )
    if (binary_dir / f"{BINARY_NAME}.exe").is_file():
        platform, executable = "win32", f"{BINARY_NAME}.exe"
    elif (binary_dir / BINARY_NAME).is_file():
        platform, executable = ("darwin" if sys.platform == "darwin" else "linux"), BINARY_NAME
    else:
        raise BuildError(f"{binary_dir} holds neither {BINARY_NAME}.exe nor {BINARY_NAME}")

    for path in iter_files(binary_dir):
        target = stage / "server" / path.relative_to(binary_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)

    template = PACKAGING / "mcpb-binary" / "manifest.template.json"
    manifest = with_license(load_json_template(template), project, template)
    manifest["version"] = project.semver
    manifest["description"] = with_bundle_state(manifest["description"], project)
    manifest["server"]["entry_point"] = f"server/{executable}"
    manifest["compatibility"]["platforms"] = [platform]
    write_json(stage / "manifest.json", manifest)
    stage_license(stage, project)
    check_manifest_common(stage, server_type="binary")
    return platform


# --------------------------------------------------------------------------- checks


def check_names(tree: Path) -> None:
    """Refuse file names that a host or ``mcpb pack`` would drop or reject."""
    for path in iter_files(tree):
        relative = path.relative_to(tree)
        if path.name.lower().endswith(FORBIDDEN_SUFFIXES):
            raise BuildError(
                f"{relative.as_posix()}: file names ending in .log or .map are left out by "
                "mcpb pack; rename the file."
            )
        if any(part in JUNK_NAMES for part in relative.parts) or path.suffix in COMPILED_SUFFIXES:
            raise BuildError(f"{relative.as_posix()}: build leftovers must not be archived")


def check_text_files(tree: Path, files: Iterable[Path] | None = None) -> None:
    """UTF-8 without BOM and without CR for text files; JSON and TOML must parse."""
    for path in iter_files(tree) if files is None else files:
        if path.suffix not in TEXT_SUFFIXES and path.name not in TEXT_NAMES:
            continue
        text = read_text_strict(path)
        try:
            if path.suffix == ".json":
                json.loads(text)
            elif path.suffix in TOML_SUFFIXES:
                tomllib.loads(text)
        except (json.JSONDecodeError, tomllib.TOMLDecodeError) as exc:
            raise BuildError(f"{path} does not parse: {exc}") from exc


def check_server_tree(tree: Path, project: Project) -> None:
    package = tree / project.name
    for required in ("pyproject.toml", LOCK_NAME, ".python-version", "server.py"):
        if not (tree / required).is_file():
            raise BuildError(f"server tree lacks {required}")
    if (package / "research").exists():
        raise BuildError("the research path must not be in the server tree")
    # An environment or bundled packages must not travel in the archive: uv builds the
    # environment on the user's computer from pyproject.toml and uv.lock.
    for forbidden in (".venv", "server/lib", "server/venv"):
        if (tree / forbidden).exists():
            raise BuildError(f"{forbidden} must not be in a uv-type server tree")
    table = tomllib.loads(read_text_strict(tree / "pyproject.toml"))
    if set(table) != {"project"}:
        raise BuildError("the deploy pyproject.toml must hold the [project] table only")
    # Checked on the staged file, which is the one that gets shipped.
    check_server_lock(read_text_strict(tree / LOCK_NAME), project, tree / LOCK_NAME)


def check_manifest_common(stage: Path, *, server_type: str) -> dict:
    manifest = load_json_template(stage / "manifest.json")
    if manifest.get("manifest_version") != "0.4":
        raise BuildError("manifest_version must be 0.4")
    server = manifest.get("server", {})
    if server.get("type") != server_type:
        raise BuildError(f"server.type must be {server_type!r}")
    if not (stage / str(server.get("entry_point", ""))).is_file():
        raise BuildError(f"entry_point {server.get('entry_point')!r} is not in the archive")
    if "command" not in server.get("mcp_config", {}):
        raise BuildError("the 0.4 schema needs server.mcp_config.command")
    names = tuple(tool.get("name") for tool in manifest.get("tools", []))
    if names != TOOL_NAMES:
        raise BuildError(f"manifest tools must be {TOOL_NAMES}, found {names}")
    return manifest


def check_uv_manifest(stage: Path) -> None:
    manifest = check_manifest_common(stage, server_type="uv")
    config = manifest["server"]["mcp_config"]
    if config["command"] != "uv" or config.get("args", [])[:3] != [
        "run",
        "--directory",
        "${__dirname}",
    ]:
        raise BuildError("the uv manifest must start with: uv run --directory ${__dirname}")
    option = manifest.get("user_config", {}).get("allowed_directories", {})
    if option.get("required") is not False or "default" in option:
        raise BuildError("user_config.allowed_directories must be optional and have no default")


def check_skill(path: Path) -> None:
    """Check the skill front matter. A small line-based check, not a YAML parser.

    It relies on the way the skill source is written: every top-level key starts in column
    one and the values of ``name``, ``description`` and ``compatibility`` are on one line.
    """
    text = read_text_strict(path)
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        raise BuildError(
            f"{path}: the first line must be '---' and the front matter must be closed"
        )
    front = lines[1 : lines.index("---", 1)]
    values: dict[str, str] = {}
    for line in front:
        key = re.match(r"^([A-Za-z][A-Za-z0-9_-]*):\s*(.*)$", line)
        if key is not None:
            raw = key[2].strip()
            # An unquoted YAML value ends, or stops being a plain text, at ": " and at
            # " #", and must not end with ":". A description with such a sequence makes
            # the whole front matter unreadable for a YAML parser.
            if raw[:1] not in {'"', "'"} and (": " in raw or " #" in raw or raw.endswith(":")):
                raise BuildError(
                    f"{path}: the unquoted value of {key[1]!r} contains ': ' or ' #' or ends "
                    "with ':', which YAML does not read as plain text. Reword it."
                )
            values[key[1]] = raw.strip("\"'")
    unknown = sorted(set(values) - SKILL_KEYS)
    if unknown:
        raise BuildError(f"{path}: front-matter keys {unknown} are rejected outside Claude Code")
    if values.get("name") != path.parent.name:
        raise BuildError(f"{path}: name must equal the folder name {path.parent.name!r}")
    description = values.get("description", "")
    if not 1 <= len(description) <= SKILL_DESCRIPTION_MAX:
        raise BuildError(f"{path}: description must have 1 to {SKILL_DESCRIPTION_MAX} characters")
    if len(values.get("compatibility", "")) > SKILL_COMPATIBILITY_MAX:
        raise BuildError(
            f"{path}: compatibility is longer than {SKILL_COMPATIBILITY_MAX} characters"
        )
    for number, line in enumerate(lines, start=1):
        if re.search(r"\$\d", line):
            raise BuildError(
                f"{path}:{number}: '$' followed by a digit is read as an argument placeholder"
            )


def check_plugin(stage: Path) -> None:
    if (stage / "bin").exists():
        raise BuildError("a plugin with a top-level bin/ folder is not installed by Claude")
    plugin = load_json_template(stage / ".claude-plugin" / "plugin.json")
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", str(plugin.get("name", ""))) is None:
        raise BuildError("plugin.json name must be kebab-case")
    for key in ("engines", "userConfig"):
        if key in plugin:
            raise BuildError(f"plugin.json must not have {key!r} (breaks older clients or Cowork)")
    servers = load_json_template(stage / ".mcp.json").get("mcpServers", {})
    if not servers or any("${user_config." in json.dumps(server) for server in servers.values()):
        raise BuildError(".mcp.json needs a server and must not use ${user_config.*}")
    check_skill(stage / "skills" / SKILL_NAME / "SKILL.md")
    files = iter_files(stage)
    if len(files) > PLUGIN_MAX_FILES or sum(p.stat().st_size for p in files) > PLUGIN_MAX_BYTES:
        raise BuildError("the plugin is over the documented limit of 5,000 files or 200 MB")


# --------------------------------------------------------------------------- archives


def entry_timestamp(name: str, data: bytes) -> tuple[int, int, int, int, int, int]:
    """Date and time stored for one zip entry, computed from its name and its bytes.

    Two requirements meet here.

    1. Reproducible archives: the stored time must not depend on when or where the build
       ran. Any function of the sources satisfies this; one fixed date did too.
    2. A fresh byte-code cache after an update. Python reuses ``__pycache__/x.pyc`` when the
       modification time (in whole seconds) and the size of ``x.py`` equal the two numbers
       stored in the ``.pyc``. ``unzip``, PowerShell ``Expand-Archive`` and Explorer give an
       extracted file the time stored in the archive. With one fixed date for every entry of
       every version, a new ``x.py`` of the same size as the old one (a last-digit version
       bump, an edited constant) kept the old time, and the interpreter went on running the
       old code. So the time has to change when the bytes change.

    The time is ``ZIP_EPOCH + 2 s * (h mod ZIP_TIME_STEPS)``, where ``h`` is the first eight
    bytes of SHA-256 over the entry name, a zero byte and the entry bytes.

    * Same bytes, same name: same time. An unchanged file keeps a valid cache, and the
      build is reproducible.
    * Different bytes: two hash values taken modulo ``ZIP_TIME_STEPS`` = 630,720,000.
      Treating the hash as uniform, they give the same time with probability
      1 / 630,720,000, about 1.6e-9 per changed file (reducing a 64-bit number modulo
      that count shifts single probabilities by less than one part in 2e10). A stale
      cache needs equal size on top of that.
    * Range: the largest value is 1980-01-01 plus 40 * 365 days minus two seconds, that is
      2019-12-21 23:59:58 (the forty years hold ten leap days). It lies inside what a zip
      entry can store (1980 to 2107) and in the past. Seconds are even, so the two-second
      step of the format loses nothing.

    Not covered, and not needed: a tool that ignores the stored time (Python's
    ``zipfile.extractall``) stamps the time of extraction, which differs between two
    extractions anyway. The stored time is a local time without zone; one computer maps it
    to the same instant every time, which is all the comparison needs.
    """
    digest = hashlib.sha256(name.encode("utf-8") + b"\0" + data).digest()
    step = int.from_bytes(digest[:8], "big") % ZIP_TIME_STEPS
    moment = ZIP_EPOCH + timedelta(seconds=2 * step)
    return (moment.year, moment.month, moment.day, moment.hour, moment.minute, moment.second)


def write_zip(tree: Path, archive: Path, *, executables: Sequence[str] = ()) -> None:
    """Zip ``tree`` deterministically; entry names are relative to ``tree``.

    Entries are sorted, carry the time ``entry_timestamp`` computes from their content and
    a fixed mode (0644, or 0755 for the names in ``executables``), and are marked as
    created on Unix whatever the build platform is. There are no directory entries. The
    file is written under a temporary name and moved into place, so a failed build leaves
    no half-written archive.
    """
    temporary = archive.with_name(archive.name + ".tmp")
    with zipfile.ZipFile(temporary, "w") as bundle:
        for path in iter_files(tree):
            name = path.relative_to(tree).as_posix()
            data = path.read_bytes()
            info = zipfile.ZipInfo(name, date_time=entry_timestamp(name, data))
            info.create_system = 3
            info.external_attr = (0o100755 if name in executables else 0o100644) << 16
            bundle.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    os.replace(temporary, archive)


def _check_out_dir(out: Path) -> None:
    resolved = out.resolve()
    guarded = [ROOT / name for name in ("src", "data", "packaging", "scripts", "tests", "docs")]
    guarded += [ROOT / "configs", ROOT / "examples", ROOT / "refgitrepos"]
    if resolved == ROOT or any(resolved == g or g in resolved.parents for g in guarded):
        raise BuildError(f"--out {out} is inside the source tree; choose a build folder")


def _fresh_stage(out: Path, target: str) -> Path:
    stage = out / STAGING_DIRNAME / target
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    return stage


def build(
    out: Path, targets: Sequence[str], *, binary_dir: Path | None = None
) -> list[tuple[Path, Path]]:
    """Build ``targets`` into ``out``. Returns ``(archive, staging folder)`` per target."""
    _check_out_dir(out)
    project = read_project()
    out.mkdir(parents=True, exist_ok=True)
    produced: list[tuple[Path, Path]] = []
    for target in targets:
        stage = _fresh_stage(out, target)
        executables: tuple[str, ...] = ()
        own_text: list[Path] | None = None
        if target == "uv-mcpb":
            stage_uv_mcpb(stage, project)
            check_server_tree(stage, project)
            archive = out / f"{project.name}-{project.version}-uv.mcpb"
        elif target == "claude-plugin":
            stage_claude_plugin(stage, project)
            check_server_tree(stage / "server", project)
            archive = out / f"{project.name}-{project.version}-claude-plugin.zip"
        elif target == "codex":
            stage_codex(stage, project)
            check_server_tree(stage / "server", project)
            archive = out / f"{project.name}-{project.version}-codex.zip"
        elif target == "example":
            stage_example(stage, project)
            archive = out / f"{project.name}-{project.version}-example-{EXAMPLE_ID}.zip"
        elif target == "binary-mcpb":
            platform = stage_binary_mcpb(stage, project, binary_dir)
            executables = (f"server/{BINARY_NAME}",)
            # The rest is third-party build output.
            own_text = [stage / "manifest.json", stage / LICENSE_NAME]
            archive = out / f"{project.name}-{project.version}-binary-{platform}.mcpb"
        else:
            raise BuildError(f"unknown target {target!r}; choose from {', '.join(TARGETS)}")
        check_names(stage)
        check_text_files(stage, own_text)
        write_zip(stage, archive, executables=executables)
        produced.append((archive, stage))
    return produced


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="build_dist.py", description="Build the RingpepCert distribution archives."
    )
    parser.add_argument("--out", default="dist", help="Output folder (default: dist).")
    parser.add_argument(
        "--only",
        action="append",
        choices=TARGETS,
        metavar="TARGET",
        help=f"Build only this target; repeatable. One of: {', '.join(TARGETS)}.",
    )
    parser.add_argument(
        "--binary-dir",
        help=f"PyInstaller one-folder build that holds {BINARY_NAME}(.exe); enables binary-mcpb.",
    )
    parser.add_argument(
        "--update-lock",
        action="store_true",
        help="Build nothing; rewrite packaging/server-uv.lock with 'uv lock' (needs uv and "
        "the network).",
    )
    args = parser.parse_args(argv)

    if args.update_lock:
        try:
            written = update_server_lock()
        except BuildError as exc:
            print(f"build_dist.py: error: {exc}", file=sys.stderr)
            return 2
        print(f"{written}  sha256={sha256_file(written)}")
        return 0

    binary_dir = Path(args.binary_dir) if args.binary_dir else None
    if args.only:
        targets = list(dict.fromkeys(args.only))
    else:
        targets = [*DEFAULT_TARGETS, *(["binary-mcpb"] if binary_dir is not None else [])]

    try:
        produced = build(Path(args.out), targets, binary_dir=binary_dir)
    except BuildError as exc:
        print(f"build_dist.py: error: {exc}", file=sys.stderr)
        return 2
    for archive, stage in produced:
        size = archive.stat().st_size
        print(f"{archive.name}  {size} bytes  sha256={sha256_file(archive)}")
        print(f"    archive: {archive.resolve()}")
        print(f"    staged:  {stage.resolve()}")
    if "binary-mcpb" not in targets:
        print("binary-mcpb: not built (needs a PyInstaller build and --binary-dir).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
