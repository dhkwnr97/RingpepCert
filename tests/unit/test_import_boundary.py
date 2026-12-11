"""The inference path imports neither research code nor the research-only packages.

Inference path = every ``.py`` file of ``src/ringpepcert`` outside ``research/``. Rules
(docs/ARCHITECTURE.md section 1):

* never: ``ringpepcert.research``, ``sklearn``, ``scipy``, ``pandas``, ``pyarrow``;
* one home each: ``gemmi`` in ``io/poses.py``, ``mcp`` in ``mcp_server.py``, ``typer`` in
  ``cli.py``, ``jinja2`` in ``report/html.py``;
* anywhere: the standard library, ``numpy``, ``pydantic``, and ``ringpepcert`` itself;
* nothing else.

Two checks. The static one parses every file, so it also sees imports inside functions
and ``TYPE_CHECKING`` blocks and resolves relative imports. A module name built at run
time cannot be read from the source, so a call of ``import_module`` or ``__import__``
with a computed name, and a call of ``exec`` or ``eval``, count as rule breaks themselves.
The run-time one imports ``ringpepcert.core``, ``ringpepcert.cli`` and
``ringpepcert.mcp_server`` in a fresh interpreter and looks at ``sys.modules``, so it
also sees what third-party packages pull in; it cannot see an import inside a function
that was not called. All three modules must import: a module that fails to import has
shown nothing about what it loads.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import ringpepcert

pytestmark = pytest.mark.smoke

PKG_ROOT = Path(ringpepcert.__file__).resolve().parent
PKG_NAME = PKG_ROOT.name
FORBIDDEN = ("ringpepcert.research", "sklearn", "scipy", "pandas", "pyarrow")
SINGLE_HOME = {
    "gemmi": "io/poses.py",
    "mcp": "mcp_server.py",
    "typer": "cli.py",
    "jinja2": "report/html.py",
}
ALLOWED_ANYWHERE = frozenset({"numpy", "pydantic", PKG_NAME})
# Stands in the list of imported names for a call whose target cannot be read from the source.
COMPUTED = "<computed>"


def _is_forbidden(name: str) -> bool:
    return any(name == f or name.startswith(f + ".") for f in FORBIDDEN)


def _inference_files() -> list[Path]:
    research = PKG_ROOT / "research"
    return sorted(p for p in PKG_ROOT.rglob("*.py") if research not in p.parents)


def _module_name(path: Path) -> tuple[str, bool]:
    """Dotted module name of a file under the package, and whether it is a package ``__init__``."""
    parts = list(path.relative_to(PKG_ROOT.parent).with_suffix("").parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts.pop()
    return ".".join(parts), is_package


def _resolve(package_parts: list[str], level: int, module: str | None) -> str:
    """Absolute name of ``from <level dots><module> import ...`` written inside ``package_parts``."""
    base = package_parts[: len(package_parts) - (level - 1)] if level else []
    return ".".join([*base, *([module] if module else [])])


def _literal(node: ast.expr | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _imported_names(source: str, module: str, is_package: bool) -> list[tuple[int, str]]:
    """``(line, absolute dotted name)`` for everything the source imports.

    ``from a import b`` yields both ``a`` and ``a.b`` because ``b`` may be a submodule.

    Calls that import by name count too: ``importlib.import_module`` and ``__import__``,
    under any name the file gives them (``from importlib import import_module as im``).
    The module name is the first positional argument or the keyword ``name``. A relative
    name (leading dots) is resolved the way ``import_module`` does it: against the second
    argument (keyword ``package``) when that is a literal, against the package of the file
    when it is ``__package__`` or absent. Where the name or that anchor is computed, the
    entry is ``COMPUTED`` and the call itself is the finding; so are ``exec`` and ``eval``,
    which can run an import statement kept in a string.
    """
    package_parts = module.split(".") if is_package else module.split(".")[:-1]
    tree = ast.parse(source)
    base_names = ("import_module", "__import__")
    importers = set(base_names)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module in {"importlib", "builtins"}
        ):
            importers |= {a.asname for a in node.names if a.name in base_names and a.asname}

    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            prefix = _resolve(package_parts, node.level, node.module)
            found.append((node.lineno, prefix))
            found += [(node.lineno, f"{prefix}.{a.name}") for a in node.names if a.name != "*"]
        elif isinstance(node, ast.Call):
            func = node.func
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if isinstance(func, ast.Name) and called in {"exec", "eval"}:
                found.append((node.lineno, COMPUTED))
                continue
            if called not in importers:
                continue
            keywords = {k.arg: k.value for k in node.keywords if k.arg is not None}
            name = _literal(node.args[0] if node.args else keywords.get("name"))
            if name is None:
                found.append((node.lineno, COMPUTED))
                continue
            dots = len(name) - len(name.lstrip("."))
            if dots == 0:
                found.append((node.lineno, name))
                continue
            anchor = node.args[1] if len(node.args) > 1 else keywords.get("package")
            if anchor is None or (isinstance(anchor, ast.Name) and anchor.id == "__package__"):
                base = package_parts
            elif _literal(anchor) is not None:
                base = str(_literal(anchor)).split(".")
            else:
                found.append((node.lineno, COMPUTED))
                continue
            found.append((node.lineno, _resolve(base, dots, name[dots:] or None)))
    return found


def _violations(relative_path: str, names: list[tuple[int, str]]) -> list[str]:
    """Readable rule breaks for one file; ``relative_path`` is POSIX-style under the package."""
    out = []
    for lineno, name in names:
        top = name.split(".")[0]
        where = f"{relative_path}:{lineno}: {name}"
        if name == COMPUTED:
            out.append(
                f"{relative_path}:{lineno}: import by a computed name, exec or eval  (the "
                "scan cannot tell what is loaded; import the module by its literal name)"
            )
        elif _is_forbidden(name):
            out.append(f"{where}  (research-only; not allowed on the inference path)")
        elif top in SINGLE_HOME:
            if relative_path != SINGLE_HOME[top]:
                out.append(f"{where}  ({top} may be imported in {SINGLE_HOME[top]} only)")
        elif top not in ALLOWED_ANYWHERE and top not in sys.stdlib_module_names:
            out.append(f"{where}  ({top} is not on the list of inference-path packages)")
    return out


def _scan(source: str, relative_path: str) -> list[str]:
    module, is_package = _module_name(PKG_ROOT / relative_path)
    return _violations(relative_path, _imported_names(source, module, is_package))


@pytest.mark.parametrize(
    ("relative_path", "source", "n_violations"),
    [
        # --- must be caught
        ("core.py", "import sklearn", 1),
        ("core.py", "import sklearn.linear_model as lm", 1),
        ("core.py", "from scipy import stats", 2),  # scipy and scipy.stats
        ("core.py", "import pandas, pyarrow", 2),
        ("core.py", "import ringpepcert.research.fit", 1),
        ("core.py", "from ringpepcert import research", 1),
        ("core.py", "from . import research", 1),
        ("core.py", "from .research import fit", 2),
        ("geometry/features.py", "from .. import research", 1),
        ("geometry/features.py", "from ..research.fit import run", 2),
        ("geometry/__init__.py", "from ..research import fit", 2),
        ("__init__.py", "from . import research", 1),
        ("core.py", "def f():\n    import pandas\n", 1),
        ("core.py", "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import pandas\n", 1),
        ("core.py", "try:\n    import scipy\nexcept ImportError:\n    scipy = None\n", 1),
        ("core.py", "import importlib\nimportlib.import_module('sklearn.isotonic')\n", 1),
        ("core.py", "__import__('pandas')", 1),
        ("io/case.py", "import importlib\nimportlib.import_module('..research', __package__)\n", 1),
        ("io/case.py", "import gemmi", 1),
        ("core.py", "from mcp.server.fastmcp import FastMCP", 2),
        ("mcp_server.py", "import typer", 1),
        ("report/tables.py", "from jinja2 import Environment", 2),
        ("core.py", "import requests", 1),
        ("core.py", "import typing_extensions", 1),
        ("core.py", "import pandasx", 1),  # not pandas, but not on the list either
        # --- must be caught: forms that used to slip through the scan (regression rows)
        ("core.py", "import importlib\nimportlib.import_module(name='pandas')\n", 1),
        ("core.py", "__import__(name='pandas')", 1),
        ("core.py", "from importlib import import_module as im\nim('pandas')\n", 1),
        ("core.py", "from importlib import import_module as im\nim(name='scipy.stats')\n", 1),
        # relative to the literal package argument, not to the package of the file (io)
        (
            "io/case.py",
            "import importlib\nimportlib.import_module('.research.splits', 'ringpepcert')\n",
            1,
        ),
        (
            "io/case.py",
            "import importlib\nimportlib.import_module('.splits', package='ringpepcert.research')\n",
            1,
        ),
        (
            "io/case.py",
            "from importlib import import_module\n"
            "import_module(name='..research', package=__package__)\n",
            1,
        ),
        # a name the scan cannot read is a finding in itself
        ("core.py", "import importlib\nname = 'pan' + 'das'\nimportlib.import_module(name)\n", 1),
        ("core.py", "import importlib\nimportlib.import_module('.x', package=__name__)\n", 1),
        ("core.py", "exec('import pandas')", 1),
        ("core.py", "eval('__import__(\"pandas\")')", 1),
        # --- must pass
        ("core.py", "import importlib\nimportlib.import_module('json')\n", 0),
        (
            "io/case.py",
            "import importlib\nimportlib.import_module('.paths', 'ringpepcert.io')\n",
            0,
        ),
        ("io/case.py", "import importlib\nimportlib.import_module('..names', __package__)\n", 0),
        ("settings.py", "from importlib import resources\nresources.files('ringpepcert')\n", 0),
        ("report/html.py", "import jinja2\nenv = jinja2.Environment()\nenv.compile('x')\n", 0),
        ("core.py", "import json, os.path\nfrom pathlib import Path\n", 0),
        ("core.py", "import numpy as np\nfrom pydantic import BaseModel\n", 0),
        ("core.py", "from . import __version__\nfrom .io.case import load_case\n", 0),
        ("geometry/features.py", "from ..types import PairTable\nfrom .closure import x\n", 0),
        ("io/poses.py", "import gemmi", 0),
        ("mcp_server.py", "from mcp.server.fastmcp import FastMCP", 0),
        ("cli.py", "import typer", 0),
        ("report/html.py", "from jinja2 import Environment, select_autoescape", 0),
        ("core.py", "research = 'ringpepcert.research'\nname = 'pandas'\n", 0),  # strings only
    ],
)
def test_scanner_on_synthetic_sources(relative_path: str, source: str, n_violations: int) -> None:
    hits = _scan(source, relative_path)
    assert len(hits) == n_violations, hits


def test_scanner_resolves_relative_imports() -> None:
    names = {name for _line, name in _imported_names("from ..a.b import c", "pkg.sub.mod", False)}
    assert names == {"pkg.a.b", "pkg.a.b.c"}
    names = {name for _line, name in _imported_names("from . import c", "pkg.sub", True)}
    assert names == {"pkg.sub", "pkg.sub.c"}
    names = {name for _line, name in _imported_names("from .. import c", "pkg.sub", True)}
    assert names == {"pkg", "pkg.c"}


def test_inference_path_has_no_forbidden_import_statement() -> None:
    files = _inference_files()
    relative = [p.relative_to(PKG_ROOT).as_posix() for p in files]
    assert "core.py" in relative  # the scan looks at the right folder
    assert not any(r.startswith("research/") for r in relative)

    hits: list[str] = []
    for path, rel in zip(files, relative, strict=True):
        module, is_package = _module_name(path)
        source = path.read_text(encoding="utf-8")
        hits += _violations(rel, _imported_names(source, module, is_package))
    assert not hits, "import rules of the inference path are broken:\n" + "\n".join(hits)


def test_importing_core_does_not_load_the_research_stack() -> None:
    entry_points = [name for name in ("cli", "mcp_server") if (PKG_ROOT / f"{name}.py").is_file()]
    code = (
        "import importlib, json, sys\n"
        "try:\n"
        "    importlib.import_module('ringpepcert.core')\n"
        "except ModuleNotFoundError as exc:\n"
        "    print(json.dumps({'missing': exc.name}))\n"
        "    raise SystemExit(0)\n"
        "not_imported = []\n"
        f"for name in {entry_points!r}:\n"
        "    try:\n"
        "        importlib.import_module('ringpepcert.' + name)\n"
        "    except Exception as exc:\n"
        "        not_imported.append(name + ': ' + type(exc).__name__)\n"
        f"forbidden = {FORBIDDEN!r}\n"
        "loaded = sorted(m for m in sys.modules\n"
        "                if any(m == f or m.startswith(f + '.') for f in forbidden))\n"
        "print(json.dumps({'loaded': loaded, 'not_imported': not_imported,\n"
        "                  'origin': sys.modules['ringpepcert'].__file__}))\n"
    )
    env = dict(os.environ)
    paths = [str(PKG_ROOT.parent), *filter(None, [env.get("PYTHONPATH")])]
    env["PYTHONPATH"] = os.pathsep.join(paths)
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, f"fresh interpreter failed:\n{proc.stdout}\n{proc.stderr}"
    result = json.loads(proc.stdout.strip().splitlines()[-1])

    if "missing" in result:
        name = result["missing"] or ""
        if name == PKG_NAME or name.startswith(PKG_NAME + "."):
            pytest.skip(f"ringpepcert.core cannot be imported yet: {name} does not exist")
        pytest.fail(f"importing ringpepcert.core needs a package that is not installed: {name}")
    assert Path(result["origin"]).resolve() == (PKG_ROOT / "__init__.py").resolve()
    # An entry point that did not import has loaded nothing, so "loaded == []" would hold
    # for the wrong reason. Where the research packages are not installed (the CI test job),
    # this is also how a research import in cli.py or mcp_server.py shows up: as a
    # ModuleNotFoundError here.
    assert entry_points == ["cli", "mcp_server"]
    assert result["not_imported"] == [], (
        "an entry point of the inference path could not be imported: "
        + ", ".join(result["not_imported"])
    )
    assert result["loaded"] == [], (
        "importing the inference path loaded research-only modules: " + ", ".join(result["loaded"])
    )
