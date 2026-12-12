# P1 packaging report — toolchain facts verified on 2026-12-07

Scope: pyproject / uv / ruff / pytest / Typer / Pydantic v2 / PyInstaller / GitHub Actions / import boundary / MCP SDK 2.x re-check.
Rule followed: every API or format claim below was read in this run from Context7, a PyPI/npm/GitHub API response, or a tagged source/doc file. The source is given next to the claim. Anything not opened is tagged **[Unverified]**. Nothing was installed, built or executed against the project; all file bodies are *proposed*, not tested (exception: the AST helper in §9.1 was exercised in memory on 12 synthetic cases, all passed).

Context7 library IDs used: `/astral-sh/uv`, `/astral-sh/setup-uv`, `/websites/astral_sh_ruff`, `/websites/pytest_en_stable`, `/websites/typer_tiangolo`, `/fastapi/typer`, `/pydantic/pydantic`, `/pyinstaller/pyinstaller`, `/websites/pyinstaller_en_stable`, `/pre-commit/pre-commit.com`, `/import-linter/import-linter`, `/modelcontextprotocol/python-sdk` (version 2.3.0), `/websites/hatch_pypa_io`.

---

## 0. Versions (all fetched this run)

| Package | Latest | requires-python | Uploaded | Source |
|---|---|---|---|---|
| uv | 0.13.13 | >=3.8 | 2026-12-04 | https://pypi.org/pypi/uv/json |
| uv-build (`uv_build`) | 0.13.13 | >=3.8 | 2026-12-04 | https://pypi.org/pypi/uv-build/json |
| hatchling | 1.33.0 | >=3.10 | 2026-10-28 | https://pypi.org/pypi/hatchling/json |
| ruff | 0.17.6 | >=3.7 | 2026-11-19 | https://pypi.org/pypi/ruff/json |
| pytest | 9.2.0 | >=3.10 | 2026-10-27 | https://pypi.org/pypi/pytest/json |
| pytest-cov | 7.1.0 | >=3.9 | 2026-03-21 | https://pypi.org/pypi/pytest-cov/json |
| typer | 0.29.3 | >=3.11 | 2026-11-26 | https://pypi.org/pypi/typer/json |
| pydantic | 2.14.4 | >=3.10 | 2026-11-19 | https://pypi.org/pypi/pydantic/json |
| pyinstaller | 6.22.3 | >=3.8,<3.16 | 2026-09-12 | https://pypi.org/pypi/pyinstaller/json |
| pyinstaller-hooks-contrib | 2026.10 | >=3.8 | 2026-11-10 | https://pypi.org/pypi/pyinstaller-hooks-contrib/json |
| pre-commit | 4.7.0 | >=3.11 | 2026-10-12 | https://pypi.org/pypi/pre-commit/json |
| import-linter | 2.17 | >=3.11 | 2026-11-18 | https://pypi.org/pypi/import-linter/json |
| mcp | 2.3.0 | >=3.10 | 2026-10-02 | https://pypi.org/pypi/mcp/json |
| gemmi | 0.7.5 | >=3.9 | 2026-03-02 | https://pypi.org/pypi/gemmi/json |
| numpy | 2.5.5 | >=3.12 | 2026-11-15 | https://pypi.org/pypi/numpy/json |
| scipy | 1.18.1 | >=3.12 | 2026-08-21 | https://pypi.org/pypi/scipy/json |
| Jinja2 | 3.1.6 | >=3.7 | 2025-03-05 | https://pypi.org/pypi/jinja2/json |
| `@anthropic-ai/mcpb` (npm) | 2.1.2 (dist-tag `latest`) | bin `mcpb` -> `dist/cli/cli.js`, no `engines` field | 2025-12-04 | https://registry.npmjs.org/@anthropic-ai/mcpb |

typer 0.29.3 runtime deps: `pydantic>=2.5.3`, `shellingham>=1.3.0`, `rich>=13.8.0`, `annotated-doc>=0.0.2`, `colorama` on Windows (https://pypi.org/pypi/typer/0.29.3/json).
mcp 2.3.0 runtime deps: `anyio`, `httpx2>=2.10.0`, `jsonschema>=4.20.0`, `mcp-types==2.3.0`, `opentelemetry-api>=1.28.0`, `pydantic>=2.12.0`, `pyjwt[crypto]>=2.10.1`, `python-multipart>=0.0.9`, `pywin32>=311` (win32), `sse-starlette>=3.0.0`, `starlette`, `typing-extensions>=4.13.0`, `typing-inspection>=0.4.1`, `uvicorn>=0.31.1` (https://pypi.org/pypi/mcp/2.3.0/json).

GitHub Actions (GitHub REST API `releases/latest` and `git/matching-refs`, fetched this run):

| Action | Latest | Floating major tag exists? | Runtime |
|---|---|---|---|
| astral-sh/setup-uv | v10.4.2 (2026-12-03), commit `36300bab3f61b84e19f32b6bd26b7897f3c7e951` | **No `v10` tag.** Only `v10.0.0` ... `v10.4.2` exist | node24 |
| actions/checkout | v7.0.1 | `v7` yes (= `3d3c42e5aac5ba805825da76410c181273ba90b1`) | node24 |
| actions/upload-artifact | v7.0.2 | `v7` yes | node24 |
| actions/download-artifact | v8.0.2 | `v8` yes | node24 |
| actions/setup-node | v7.2.0 | `v7` yes | node24 |
| softprops/action-gh-release | v3.0.5 | `v3` yes | node24 |
| astral-sh/ruff-pre-commit | v0.17.6 | n/a (use full tag as `rev`) | |

**Consequence:** `uses: astral-sh/setup-uv@v10` will not resolve. Use `@v10.4.2` or the commit SHA. The uv docs themselves pin by SHA (`astral-sh/setup-uv@1db35dd8eee11c5894872e0b383ae6c406cf738d # v10.4.0`, https://github.com/astral-sh/uv/blob/0.13.13/docs/guides/integration/github.md).

---

## 1. pyproject.toml

### 1.1 Build backend: use `uv_build`

Facts (https://github.com/astral-sh/uv/blob/0.13.13/docs/concepts/build-backend.md):

- Exact table given by the docs:
  ```toml
  [build-system]
  requires = ["uv_build>=0.13.13,<0.14"]
  build-backend = "uv_build"
  ```
  "Including an upper bound on the `uv_build` version ensures that your package continues to build correctly as new versions are released." uv warns on sdist builds when the upper bound is missing (`crates/uv-build-backend/src/metadata.rs`, via Context7).
- "The uv build backend currently **only supports pure Python code**." ringpepcert is pure Python, so this is fine.
- Default layout: "a single root module is expected at `src/<package_name>/__init__.py`"; name normalised (lowercase, dots/dashes to underscores). `module-root` default is `src`. So `src/ringpepcert/__init__.py` needs **no** build-backend configuration.
- `uv init` now creates a `uv_build` project by default (0.12.0 changelog, Context7 `/astral-sh/uv`), and the docs tip says to consider hatchling only "when build scripts or a more flexible project layout are required".
- uv bundles a copy of the backend and uses it during `uv build` when its version satisfies the `uv_build` requirement; other frontends download the `uv_build` package.

**Package data in the wheel** (same doc page, "File inclusion and exclusion"):

> When building a wheel, the following files and directories are included: the module under `tool.uv.build-backend.module-root`; the files referenced by `project.license-files` (copied into `.dist-info`); the `project.readme`; all directories under `tool.uv.build-backend.data` (copied into the `.data` directory).
> "There are no specific wheel includes. There must only be one top level module, and all data files must either be under the module root or in the appropriate data directory. Most packages store small data in the module root alongside the source code."

The wheel writer walks the whole module directory with no extension filter (`crates/uv-build-backend/src/wheel.rs`, `WalkDir::new(src_root.join(module_relative))`, via Context7). Default excludes are only `__pycache__`, `*.pyc`, `*.pyo`.

**So:** put JSON model bundles, the CCD subset, Jinja templates and `SKILL.md` *inside* `src/ringpepcert/` and they ship in the wheel with zero configuration. Proposed layout:

```text
src/ringpepcert/
  __init__.py
  _data/
    bundles/<bundle_id>.json        # model bundle(s), JSON arrays
    ccd/ccd_subset.cif              # or .json
    templates/report.html.j2
    skill/SKILL.md
```

Do **not** use `tool.uv.build-backend.data` for these: that maps to `<name>-<version>.data/(purelib|platlib|headers|scripts|data)` and the `data` kind is "Installed over the virtualenv environment root. Warning: This may override existing files!" (uv.schema.json at tag 0.13.13, `BuildBackendSettings.data`).

Other `tool.uv.build-backend` keys (uv.schema.json 0.13.13): `module-name`, `module-root` (default `src`), `namespace`, `source-include` (sdist only, e.g. `["tests/**"]`), `source-exclude` (also applied to wheels), `wheel-exclude`, `default-excludes`, `data`. Include patterns are anchored; excludes are not; `/**` suffix for recursion.

hatchling comparison (https://hatch.pypa.io/latest/config/build, https://hatch.pypa.io/latest/why): `[tool.hatch.build.targets.wheel] packages = ["src/foo"]` is equivalent to `only-include = ["src/foo"]` + `sources = ["src"]`; hatchling "makes no such distinction between file types", so in-package data files also ship. It honours VCS ignore files (the docs warn a VCS-ignored parent directory is not entered; `force-include`/`artifacts` work around it). The project root is currently **not a git repository**, and uv_build has no VCS coupling at all, which is one more reason to prefer uv_build. Exact hatchling `[build-system]` table was **not** opened in this run **[Unverified]** (not needed if uv_build is chosen).

### 1.2 requires-python

uv docs (`docs/concepts/projects/config.md`): `requires-python = ">=3.12"` form; "The Python version requirement determines the Python syntax that is allowed in the project and affects selection of dependency versions (they must support the same Python version range)."

Constraint data (from r2.txt S13, re-checked for numpy/scipy/gemmi/pyinstaller here): floor 3.12 (numpy 2.5.5 and scipy 1.18.1 need `>=3.12`); gemmi 0.7.5 has no cp315 wheel; mcp 2.3.0 classifiers stop at 3.14; pyinstaller 6.22.3 allows `<3.16`.

Recommendation: `requires-python = ">=3.12,<3.15"` now. The user asked for a flexible range "e.g. 3.12 <= ~ < 3.16". `>=3.12,<3.16` would still *resolve* (gemmi declares `>=3.9`), but on 3.15 gemmi would have to compile from sdist (C++/nanobind via scikit-build-core, see gemmi's pyproject at tag v0.7.5), which breaks "installs easily". Widen to `<3.16` when gemmi publishes cp315 wheels. This is a judgment call for the caller.

### 1.3 Complete proposed `pyproject.toml`

```toml
[build-system]
requires = ["uv_build>=0.13.13,<0.14"]
build-backend = "uv_build"

[project]
name = "ringpepcert"
version = "0.1.0"
description = "Per-contact experimental-support probabilities for Protenix-v2 cyclic peptide-receptor poses."
readme = "README.md"
requires-python = ">=3.12,<3.15"
dependencies = [
    "gemmi>=0.7.4,<0.8",     # 0.7.4/0.7.5 are the only releases with cp314 wheels (r2 S13)
    "numpy>=2.5",
    "scipy>=1.18",
    "pydantic>=2.12,<3",     # mcp 2.3.0 itself requires pydantic>=2.12
    "mcp>=2.3,<3",
    "typer>=0.29",           # see decision note D2
    "jinja2>=3.1.6",         # only if the report uses Jinja templates; see D2
]

[project.optional-dependencies]
research = [
    "scikit-learn>=1.9",
    "pandas>=3.1",
    "pyarrow>=26",
]

[project.scripts]
ringpepcert = "ringpepcert.cli:app"

[dependency-groups]
lint = ["ruff>=0.17.6", "import-linter>=2.17", "pre-commit>=4.7"]
test = ["pytest>=9.2", "pytest-cov>=7.1"]
build = ["pyinstaller>=6.22.3"]
dev = [
    { include-group = "lint" },
    { include-group = "test" },
]

[tool.uv]
required-version = ">=0.13.13"
default-groups = ["dev"]

# Defaults shown for clarity; both lines can be deleted.
[tool.uv.build-backend]
module-name = "ringpepcert"
module-root = "src"
```

Sources for each construct:
- `[project.scripts] name = "module:attr"` and "Using the entry point tables requires a build system to be defined": uv `docs/concepts/projects/config.md`. A Typer app object is a valid target: the MCP SDK's own pyproject does `mcp = "mcp.cli:app [cli]"` (https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/pyproject.toml).
- `[project.optional-dependencies]` = extras, not synced by default; `[dependency-groups]` = PEP 735, not published in package metadata; `dev` group special-cased and synced by default; `{include-group = "..."}` nesting; `tool.uv.default-groups = ["dev", ...]` or `"all"`: uv `docs/concepts/projects/dependencies.md`, `docs/concepts/projects/sync.md`.
- `tool.uv.required-version`: "Enforce a requirement on the version of uv ... uv will exit with an error. Accepts a PEP 440 specifier" (uv.schema.json 0.13.13).
- Other `tool.uv` keys that exist (uv.schema.json 0.13.13): `link-mode`, `cache-dir`, `compile-bytecode`, `python-preference`, `managed`, `package`, `environments`, `required-environments`, `constraint-dependencies`, `build-constraint-dependencies`, `exclude-newer`, `index`, `sources`. There is **no** `tool.uv` key for the project environment path; that is the `UV_PROJECT_ENVIRONMENT` environment variable only.
- Lower bounds are "the current release line", chosen conservatively. Compatibility of older releases was not checked. A `license` field was deliberately left out (SPDX/PEP 639 syntax not opened in this run **[Unverified]**).

Decision notes:
- **D1** keep `ringpepcert.research` inside the wheel (its imports only succeed with the `research` extra) or exclude it with `tool.uv.build-backend.wheel-exclude`. The exact glob to exclude a subpackage was not tested **[Unverified]**.
- **D2** the user's Q4-1 deploy list is gemmi, numpy, scipy, pydantic, mcp. A Typer CLI adds `typer` (+ rich, shellingham, annotated-doc, colorama on Windows); Jinja templates add `jinja2` (+ markupsafe). All are pure Python except markupsafe. If the list must stay at five, use `argparse` and `string.Template`/f-strings instead.

---

## 2. uv commands

All from uv docs at tag 0.13.13 unless noted.

| Purpose | Command | Source |
|---|---|---|
| Install a Python | `uv python install 3.13` (also accepts `3.12.3`, `'>=3.8,<3.10'`, several versions) | docs/concepts/python-versions.md |
| Pin project Python | `uv python pin 3.13` -> writes `.python-version` ("Pinned `.python-version` to `3.11`" in README) | README.md, python-versions.md |
| Create/update lockfile | `uv lock`; check only: `uv lock --check`; upgrade: `uv lock --upgrade` | docs/concepts/projects/sync.md |
| Sync default (project + `dev` group, no extras) | `uv sync` | sync.md |
| Sync with research extra | `uv sync --extra research` (all extras: `--all-extras`) | sync.md |
| Deploy-only env (no dev tools) | `uv sync --no-dev` or `uv sync --no-default-groups` | sync.md, dependencies.md |
| Add a group | `uv sync --group build`; exclude: `--no-group <name>`; all: `--all-groups`; groups without the project: `--only-group <name>` | sync.md |
| CI: fail if lock is stale | `uv sync --locked ...`, `uv run --locked ...` | sync.md, guides/integration/github.md (`uv sync --locked --all-extras --dev`) |
| Use lock without checking | `--frozen` | sync.md |
| Non-editable project install | `uv sync --no-editable` (default is editable) | sync.md |
| Run in project env | `uv run pytest`, `uv run ringpepcert ...` (auto lock+sync first); skip sync: `uv run --no-sync ...`; one-off dep: `uv run --with <pkg> ...` | docs/concepts/projects/run.md, sync.md |
| Build sdist + wheel into `dist/` | `uv build`; wheel only `uv build --wheel`; `--sdist`; `--out-dir <dir>`; for publishing `uv build --no-sources` | docs/concepts/projects/build.md (Context7), docs/guides/package.md |
| Bump version | `uv version 1.0.0`, `uv version --bump minor` | guides/package.md |

Notes:
- `uv sync` is exact (removes extraneous packages); `uv run` syncs inexactly.
- `uv.lock` is "a universal or cross-platform lockfile" (docs/concepts/projects/layout.md), so one lockfile serves WSL and Windows.
- "Group exclusions always take precedence over inclusions."

### 2.1 Project on `/mnt/<drive>` (WSL2), venv in the Linux home

Facts:
- `UV_PROJECT_ENVIRONMENT` "can be used to configure the project virtual environment path (`.venv` by default). If a relative path is provided, it will be resolved relative to the workspace root. If an absolute path is provided, it will be used as-is, i.e., a child directory will not be created for the environment. If an environment is not present at the provided path, uv will create it." (docs/concepts/projects/config.md)
- Warning in the same section: "If an absolute path is provided and the setting is used across multiple projects, the environment will be overwritten by invocations in each project. This setting is only recommended for use for a single project in CI or Docker images." => never export it globally in `~/.bashrc`; set it per project.
- "By default, uv does not read the `VIRTUAL_ENV` environment variable during project operations." (`--active` opts in.)
- Cache default: "`$XDG_CACHE_HOME/uv` or `$HOME/.cache/uv` on Linux and macOS, and `%LOCALAPPDATA%\uv\cache` on Windows" (uv.schema.json `cache-dir`).
- "For best performance, locate the cache directory on the same file system as the Python environment uv is operating on. Otherwise, uv cannot link files from the cache into the environment and must fall back to slower copy operations." (docs/concepts/cache.md)
- `link-mode`/`UV_LINK_MODE` values: `clone`, `copy`, `hardlink`, `symlink`. "Defaults to `clone` (also known as Copy-on-Write) on macOS and Linux, and `hardlink` on Windows." (uv.schema.json; `crates/uv-cli/src/lib.rs`). Setting `UV_LINK_MODE=copy` "silences warnings about not being able to link files since the cache and sync target are on separate file systems" (docs/guides/integration/docker.md).

Recommended setup (WSL, as the Linux user):

```bash
# scripts/dev-env.sh  -- `source` it from the project root in each shell
export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/ringpepcert"   # ext4, same filesystem as ~/.cache/uv
# UV_LINK_MODE is NOT needed in this layout: cache and venv are both on the Linux filesystem.
# Only if the venv must live on /mnt/<drive> (not recommended): export UV_LINK_MODE=copy
```

```bash
cd /mnt/<drive>/<path>/RingpepCert
source scripts/dev-env.sh
uv python install 3.13
uv python pin 3.13
uv lock
uv sync                       # project (editable) + dev group
uv sync --extra research      # when the research path is needed
uv run pytest -m smoke
uv run ringpepcert --help
```

The editable install only writes a path entry pointing at `/mnt/<drive>/.../src`; source stays on the Windows drive, the interpreter and site-packages stay on ext4.

Not verified **[Unverified]**: (a) what uv in WSL does if `UV_PROJECT_ENVIRONMENT` is unset and a Windows-created `.venv` already exists in the project folder; (b) actual link/copy behaviour on the drvfs/9p mount (the docs only speak of "separate file systems"). uv 0.13 also documents a `centralized-project-envs` *preview* feature that stores the default env in the cache and "Explicit project environment paths, including `UV_PROJECT_ENVIRONMENT` ... are not centralized" (layout.md); do not rely on a preview feature.

### 2.2 Installing uv on Windows (docs/getting-started/installation.md)

```powershell
# Standalone installer (official)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
# Specific version
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.13.13/install.ps1 | iex"
# WinGet
winget install --id=astral-sh.uv  -e
# Scoop
scoop install main/uv
# PyPI (docs recommend an isolated install)
pipx install uv
pip install uv
```
Linux/WSL: `curl -LsSf https://astral.sh/uv/install.sh | sh`.

---

## 3. Ruff (0.17.6) and pre-commit

Facts:
- Tables: `[tool.ruff]`, `[tool.ruff.lint]`, `[tool.ruff.lint.per-file-ignores]`, `[tool.ruff.lint.isort]`, `[tool.ruff.format]` (https://docs.astral.sh/ruff/settings/, https://docs.astral.sh/ruff/configuration/).
- Defaults: `line-length = 88`, `indent-width = 4`, built-in `exclude` list (includes `.venv`, `build`, `dist`, `node_modules`, `site-packages`); `extend-exclude` adds to it. In 0.17 the documented default config no longer spells out `select` ("See the Default Rules page"), so set `select` explicitly.
- Recommended popular set in docs/linter.md: `["E", "F", "UP", "B", "SIM", "I"]`; "Prefer `lint.select` over `lint.extend-select`".
- `target-version` is inferred from `requires-python` when not set (configuration.md, "Inferring the Python version").
- Formatter conflicts (docs/formatter.md): avoid `W191`, `E111`, `E114`, `E117`, `D206`, `D300`, `Q000`-`Q004`, `COM812`, `COM819`, `ISC002`; `E501` "can be used alongside the formatter" but formatted code may still exceed the limit.
- `per-file-ignores` keys are globs; documented forms: `"__init__.py"`, `"path/to/file.py"`, `"!src/**.py"`, `"{benchmark,scripts}/*.py"`.
- `TID251` `banned-api`: `[tool.ruff.lint.flake8-tidy-imports.banned-api]` with `"module".msg = "..."`; "Bans specific modules or module members from being imported or accessed."
- CLI: `ruff check`, `ruff check --fix`, `ruff check --output-format=github .` (docs/integrations.md), `ruff format`, `ruff format --check` (exit 0 = nothing to format, 1 = would reformat).

```toml
[tool.ruff]
line-length = 100
src = ["src", "tests"]
extend-exclude = ["refgitrepos", "data", "results", "logs", "reports", "docs"]

[tool.ruff.lint]
select = ["E", "F", "W", "I", "UP", "B", "SIM", "TID251"]
ignore = ["E501"]

[tool.ruff.lint.isort]
known-first-party = ["ringpepcert"]

[tool.ruff.lint.flake8-tidy-imports.banned-api]
"sklearn".msg = "Deploy path must not import scikit-learn (research extra only)."
"pandas".msg = "Deploy path must not import pandas (research extra only)."
"pyarrow".msg = "Deploy path must not import pyarrow (research extra only)."
"ringpepcert.research".msg = "Deploy path must not import ringpepcert.research."

[tool.ruff.lint.per-file-ignores]
"src/ringpepcert/research/**.py" = ["TID251"]
"scripts/**.py" = ["TID251"]
"tests/research/**.py" = ["TID251"]

[tool.ruff.format]
quote-style = "double"
docstring-code-format = true
```
**[Unverified]** by running `ruff check`: that `"sklearn"` in `banned-api` also flags `from sklearn.x import y`, and that the `**.py` globs match nested files as intended.

`.pre-commit-config.yaml` (ruff hook ids and `rev` from https://docs.astral.sh/ruff/integrations/; schema keys from pre-commit.com `sections/plugins.md`; local import-linter hook from import-linter `docs/get_started/run.md`):

```yaml
exclude: '^(refgitrepos|data|results|logs)/'
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.17.6
    hooks:
      - id: ruff-check
        args: [--fix]
      - id: ruff-format
  - repo: local
    hooks:
      - id: lint-imports
        name: Lint imports (deploy/research boundary)
        entry: uv run --no-sync lint-imports
        language: system
        pass_filenames: false
```
Ordering rule from the ruff docs: "When running with `--fix`, Ruff's lint hook should be placed *before* Ruff's formatter hook". The hook ids are `ruff-check` and `ruff-format`. pre-commit needs a git repository; the project root is not one yet.

---

## 4. pytest (9.2.0)

Facts (https://docs.pytest.org/en/stable/reference/customize.html, `/explanation/goodpractices.html`, `/how-to/mark.html`, `/reference/reference.html`):
- Since 9.0, `[tool.pytest]` holds native TOML types. `[tool.pytest.ini_options]` (strings) is still supported, "but both tables cannot be used at the same time".
- `markers` is `list[str]`; "Everything past the `:` after the mark name is an optional description."
- `strict_markers = true`: unregistered markers raise errors, "both to markers applied to tests ... and to marker names used in `-m` expressions". Other strict switches: `strict_config`, `strict_parametrization_ids`, `strict_xfail`; `strict = true` enables all, and the docs advise it only with a pinned/locked pytest.

```toml
[tool.pytest]
minversion = "9.0"
testpaths = ["tests"]
addopts = ["-ra"]
strict_markers = true
strict_config = true
strict_xfail = true
markers = [
    "smoke: fast checks that the deploy path imports and runs on the synthetic example",
    "regression: numeric regression against frozen fixtures (may need the research extra)",
    "e2e: CLI / MCP stdio / frozen-executable end-to-end tests (slow)",
]
```
Selection: `uv run pytest -m smoke`, `uv run pytest -m "not e2e"`. With the uv editable install, `src/` needs no `pythonpath` setting.

---

## 5. Typer (0.29.3)

Facts (https://typer.tiangolo.com/ reference and tutorial pages via Context7):
- `typer.Typer(...)` parameters confirmed: `add_completion=False` (removes `--install-completion`/`--show-completion`), `no_args_is_help=True`, `pretty_exceptions_enable=False` ("you will see the usual standard exception trace"), `rich_markup_mode=None`, `invoke_without_command`.
- `@app.command(name=None, *, help=None, no_args_is_help=False, hidden=False, ...)`; `@app.callback(invoke_without_command=True)`.
- Path options: `Annotated[Path, typer.Option(exists=True, file_okay=True, dir_okay=False, writable=False, readable=True, resolve_path=True)]`. "It will not expand a tilde-prefix".
- Option names/help: `typer.Option("--name", "-n")`, `typer.Option(help="...")`.
- `--version`: `Annotated[bool | None, typer.Option("--version", callback=version_callback, is_eager=True)] = None`, callback raises `typer.Exit()`.
- Exit codes: `raise typer.Exit(code=1)` (default 0); `typer.Abort()` prints "Aborted!"; `typer.BadParameter("...")` for validation callbacks.
- stderr: the docs use `rich.console.Console(stderr=True)`.
- Tests: `from typer.testing import CliRunner`; `result.exit_code`, `result.output`, and "`result.stdout` and `result.stderr`" separately.

```python
# src/ringpepcert/cli.py
from __future__ import annotations

import enum
import logging
import sys
from pathlib import Path
from typing import Annotated

import typer

from ringpepcert import __version__

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    rich_markup_mode=None,
)


class ExitCode(enum.IntEnum):
    OK = 0
    FAILURE = 1          # unexpected error
    USAGE = 2            # bad command line (see note)
    INVALID_INPUT = 3    # poses failed validation
    OUT_OF_DOMAIN = 4    # input valid but outside the model's applicability domain


def _emit_json(text: str) -> None:
    """The only writer to stdout in the whole package."""
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _version_callback(value: bool) -> None:
    if value:
        _emit_json(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool | None, typer.Option("--version", callback=_version_callback, is_eager=True)
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """RingpepCert: per-contact experimental-support probabilities."""
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )


PoseDir = Annotated[
    Path,
    typer.Option(
        "--poses",
        exists=True, file_okay=False, dir_okay=True, readable=True, resolve_path=True,
        help="Directory with the 5 Protenix-v2 mmCIF poses.",
    ),
]


@app.command()
def validate(poses: PoseDir) -> None:
    """Check the input poses; print a JSON validation report."""
    from ringpepcert.io import validate_poses          # lazy import keeps --help fast
    report = validate_poses(poses)
    _emit_json(report.model_dump_json(indent=2))
    raise typer.Exit(code=ExitCode.OK if report.ok else ExitCode.INVALID_INPUT)


@app.command()
def analyze(
    poses: PoseDir,
    out: Annotated[Path | None, typer.Option("--out", "-o", dir_okay=False, resolve_path=True)] = None,
) -> None:
    """Compute p_contact per residue pair; JSON to stdout or --out."""
    ...


@app.command()
def report(
    result: Annotated[Path, typer.Option("--result", exists=True, dir_okay=False, readable=True)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False, resolve_path=True)],
) -> None:
    """Render an HTML/Markdown report from an analysis JSON."""
    ...


@app.command()
def mcp() -> None:
    """Run the local stdio MCP server (blocks). Nothing may be printed to stdout here."""
    from ringpepcert.mcp_server import server
    server.run(transport="stdio")
```

Keeping stdout clean:
1. One writer (`_emit_json`); everything else uses `logging` bound to `sys.stderr` (stdlib).
2. Disable Rich help/exception rendering (`rich_markup_mode=None`, `pretty_exceptions_enable=False`); also documented: env var `TYPER_USE_RICH=0`.
3. `--help` output is written by Typer/Click itself; treat "stdout = JSON only" as a contract for successful `validate`/`analyze` runs.
4. In the MCP SDK 2.3.0, `stdio_server()` duplicates fd 1 to a private descriptor for the wire and points fd 1 at a dup of fd 2 (or `os.devnull`) while serving (`_claim_fd`, `_open_stdout_diversion` in https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/src/mcp/server/stdio.py). A stray `print()` or a C-level write to stdout therefore lands on stderr instead of corrupting JSON-RPC. This is best-effort ("when descriptors cannot be duplicated or diverted, serves the sys stream's buffer in place"), so still never print in `mcp_server`.

**[Unverified]**: the exit code Typer/Click uses for usage errors (assumed 2) and for an uncaught exception (assumed 1) was not opened; whether Typer accepts an `IntEnum` for `code=` without `int()` was not tested.

---

## 6. Pydantic v2 (2.14.4)

Facts (pydantic docs at tag v2.14.4 / Context7 `/pydantic/pydantic`):
- Discriminated union: each member has a `Literal[...]` tag field; `pet: Cat | Dog = Field(discriminator='pet_type')` (`docs/concepts/unions.md`). Callable form: `Annotated[Cat, Tag('cat')] | ... = Field(discriminator=Discriminator(fn))`.
- `Model.model_json_schema(mode='validation' | 'serialization')`, default `'validation'` (`docs/concepts/json_schema.md`).
- `model_dump(mode='json')` gives JSON-compatible Python types (tuples -> lists, datetime -> str); `model_dump_json(indent=2)` gives the string (`docs/concepts/serialization.md`).
- Strictness: `StrictFloat = Annotated[float, Strict(True)]`; `Field(strict=True)`; `ConfigDict(strict=True)`; `model_validate(..., strict=True)` (`docs/concepts/strict_mode.md`, `docs/api/types.md`).
- Float conversion table (`docs/plugins/conversion_table.py` at v2.14.4): for a `float` field, strict mode accepts `float` ("`bool` is explicitly forbidden") **and `int`** (Python and JSON input), plus `Decimal`/`Fraction`/objects with `__float__` from Python. `str`, `bytes`, `bool` are lax-only. So `StrictFloat` rejects `"0.5"` and `True` but accepts `1`.
- NaN/inf: `ConfigDict(allow_inf_nan=False)` makes float fields raise `finite_number` ("Input should be a finite number") (`tests/test_config.py`). `ser_json_inf_nan` defaults to `'null'` (`pydantic/config.py`): inf/NaN become JSON `null` when dumping to JSON.
- `ConfigDict(frozen=True)`; `extra='forbid'` was in my query but its doc text was not returned **[Unverified]** (the key name).

```python
# src/ringpepcert/schema.py
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictFloat

Probability = Annotated[StrictFloat, Field(ge=0.0, le=1.0)]
BundleKind = Literal["fitted", "synthetic_example"]
DomainFlag = Literal["in_domain", "out_of_domain", "not_assessed"]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)


class ContactPrediction(_Model):
    peptide_residue: str
    receptor_residue: str
    p_contact: Probability
    n_poses_in_contact: Annotated[int, Field(ge=0, le=5)]
    domain: DomainFlag


class AnalysisOk(_Model):
    status: Literal["ok"] = "ok"
    bundle_id: str
    bundle_kind: BundleKind
    contacts: list[ContactPrediction]


class AnalysisRefused(_Model):
    status: Literal["refused"] = "refused"
    reason_code: Literal["invalid_input", "out_of_domain", "bundle_missing"]
    message: str


class AnalysisEnvelope(_Model):
    schema_version: Literal["1"] = "1"
    result: AnalysisOk | AnalysisRefused = Field(discriminator="status")


def export_schema(path: Path) -> None:
    schema = AnalysisEnvelope.model_json_schema(mode="serialization")
    path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# payload = envelope.model_dump(mode="json")      -> dict for MCP structured content / json.dumps
# text    = envelope.model_dump_json(indent=2)    -> CLI stdout
```
Notes: Literal fields are how the MCP docs say to get enums in tool schemas ("`Literal` adds enums", SDK `docs/servers/tools.md`). The SDK serialises a returned model with `model_dump(mode="json", by_alias=True)` (`func_metadata.py` at v2.3.0).
**[Unverified]**: the exact JSON Schema emitted for the discriminated union (`oneOf` + `discriminator` mapping) and for `Literal` (enum vs const) was not generated here; whether `model_dump(mode="json")` turns NaN into `None` (the `ser_json_inf_nan` doc speaks of JSON serialisation). `allow_inf_nan=False` makes the question moot for validated models.

---

## 7. PyInstaller (6.22.3), one-folder build

Facts:
- Options (https://pyinstaller.org/en/stable/man/pyinstaller.html, titled "PyInstaller 6.22.3 documentation"): `-D/--onedir` is the default; `-n/--name`; `-y/--noconfirm`; `--clean`; `--distpath` (default `./dist`); `--workpath` (default `./build`); `--specpath`; `--contents-directory` ("For onedir builds only ... Use "." to re-enable old onedir layout"); `--add-data SOURCE:DEST` ("both paths are separated by a colon (:)"); `-p/--paths`; `--hidden-import`; `--collect-submodules`; `--collect-data`; `--collect-binaries`; `--collect-all`; `--copy-metadata`; `--recursive-copy-metadata`; `--exclude-module`; `-c/--console` (default); `--debug imports`; `--noupx`.
- When building from a spec file only `--upx-dir`, `--distpath`, `--workpath`, `--noconfirm`, `--clean`, `--log-level` have an effect (https://pyinstaller.org/en/stable/spec-files.html).
- One-folder layout: executables go to the top-level dist directory, everything else under the contents directory, default `_internal` (`PyInstaller/building/api.py`, `COLLECT.assemble`, via Context7).
- Data files inside a package are **not** collected automatically: "it will only include the `.py` files. The data file `help_data.txt` will not be automatically included." (spec-files.html). Use `datas=[(src, dest_dir)]` or `collect_data_files(package, includes=[...])` from `PyInstaller.utils.hooks`.
- Locating data at run time: a module's `__file__` is `sys._MEIPASS + 'mypackage/mymodule.py'`, so `Path(__file__).resolve().with_name("file.dat")` works bundled and unbundled (`doc/runtime-information.rst`).
- Interpreter options: environment variables such as `PYTHONUTF8` do **not** apply to a frozen app; pass `('X utf8', None, 'OPTION')` / `('u', None, 'OPTION')` tuples to `EXE` (spec-files.html, "Specifying Python Interpreter Options").
- Missing-module report: `build/<name>/warn-<name>.txt`; hidden imports arise from `__import__`, `importlib.import_module`, or imports made from C extensions (`when-things-go-wrong`).
- Spec template for onedir: `PyInstaller/building/templates.py` at v6.22.3 (`Analysis(..., hooksconfig={}, noarchive=..., optimize=...)`, `PYZ(a.pure)`, `EXE(pyz, a.scripts, [], exclude_binaries=True, ...)`, `COLLECT(exe, a.binaries, a.datas, ...)`).
- pyinstaller 6.22.3 requires `pyinstaller-hooks-contrib>=2026.7`, plus `pefile` and `pywin32-ctypes` on Windows (PyPI JSON).

Hook coverage for our dependency set (file listings of `pyinstaller/pyinstaller` at v6.22.3 and `pyinstaller/pyinstaller-hooks-contrib` master, read this run):

| Package | Hook | What it does |
|---|---|---|
| numpy | built-in `hook-numpy.py` | collects numpy DLLs incl. delvewheel `numpy.libs` on Windows (comment notes PyPI wheels installed by uv, issue #9360); hidden imports `numpy._core._dtype_ctypes`, `numpy._core._multiarray_tests`, `numpy._core._exceptions` (numpy >= 2.3); excludes scipy/pytest/f2py from numpy's own graph |
| scipy | built-in `hook-scipy.py` + `hook-scipy.linalg`, `.sparse.csgraph`, `.spatial._ckdtree`, `.spatial.transform.rotation`, `.special._ufuncs`, `.special._ellip_harm_2`, `.stats._stats`, `.io.matlab` | Windows DLL bundle and `scipy.libs`; hidden imports `scipy._lib.messagestream`, `_ccallback_c`, `_fpumode`, `scipy._external.array_api_compat.numpy.fft` (scipy >= 1.18.0rc1), `scipy._cyutility` (>= 1.17.0), all of `numpy.f2py` except tests |
| pydantic | contrib `hook-pydantic.py` | `hiddenimports = collect_submodules('pydantic')` |
| anyio | contrib `hook-anyio.py` | `collect_submodules('anyio._backends')` |
| jsonschema | contrib `hook-jsonschema.py`, `hook-jsonschema_specifications.py` | data files + `copy_metadata('jsonschema')` |
| uvicorn, opentelemetry, cryptography, certifi, rich, jinja2, pythoncom/win32com | contrib hooks exist | |
| **gemmi** | **no hook in either repository** | see below |
| **mcp / mcp_types** | **no hook** (only `hook-fastmcp.py`, which copies metadata for `fastmcp`/`fastmcp-slim`) | see below |

gemmi: `python/gemmi/__init__.py` at v0.7.5 is `from . import gemmi_ext` (a static relative import of the compiled extension), which the import analysis can follow; the package directory holds only `__init__.py` and `fetch.py` in the repository. Whether the Windows wheel ships extra DLLs beside the extension was not inspected **[Unverified]**; the spec below adds `collect_dynamic_libs("gemmi")` defensively.
mcp: the files I read at v2.3.0 (`mcp/__init__.py`, `server/__init__.py`, `server/mcpserver/server.py`, `server/lowlevel/server.py`, `server/stdio.py`) contain no `importlib.metadata` use, and the server module imports starlette/anyio/pydantic_core/mcp_types statically. Whether some other mcp module needs package metadata or dynamic imports at run time is **[Unverified]** (the frozen executable must be smoke-tested with a real `initialize` + `tools/list` + one `tools/call`).

Entry script (PyInstaller needs a script, not an entry-point string):

```python
# packaging/pyinstaller/entry.py
from ringpepcert.cli import app

if __name__ == "__main__":
    app()
```

Spec:

```python
# packaging/pyinstaller/ringpepcert.spec
# -*- mode: python ; coding: utf-8 -*-
# Build:  uv sync --locked --no-default-groups --group build --no-editable
#         uv run --no-sync pyinstaller --noconfirm --clean packaging/pyinstaller/ringpepcert.spec
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

datas = collect_data_files("ringpepcert")       # JSON bundles, CCD subset, templates, SKILL.md
datas += copy_metadata("ringpepcert")           # only needed if __version__ comes from importlib.metadata
binaries = collect_dynamic_libs("gemmi")        # defensive; see note above

options = [
    ("X utf8", None, "OPTION"),                 # PYTHONUTF8 env var is ignored by frozen apps
    ("u", None, "OPTION"),                      # unbuffered stdio for the stdio MCP transport
]

a = Analysis(
    ["entry.py"],                               # relative to this spec file
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "ringpepcert.research", "sklearn", "pandas", "pyarrow",
        "pytest", "IPython", "matplotlib", "tkinter",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    options,
    exclude_binaries=True,
    name="ringpepcert",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ringpepcert",
)
```
Output: `dist/ringpepcert/ringpepcert(.exe)` plus `dist/ringpepcert/_internal/`.

Package data access that works in the wheel, in an editable install and frozen:

```python
# src/ringpepcert/_resources.py
from pathlib import Path

_DATA = Path(__file__).resolve().parent / "_data"

def data_path(*parts: str) -> Path:
    return _DATA.joinpath(*parts)
```
(`importlib.resources.files()` in a frozen app is probably fine, a built-in `hook-importlib_resources.py` exists, but the PyInstaller statement about it was not opened **[Unverified]**; the `__file__` form is the documented one.)

Known issues / cautions (each from a source above):
1. Build per OS on that OS. The man page lists platforms but cross-building was not confirmed either way **[Unverified]**; the CI below builds on each runner.
2. Build from an environment that has **no** research extra, so sklearn/pandas/pyarrow cannot be pulled in; `excludes` is the second line of defence.
3. `--debug imports` writes verbose import messages to **stdout**; never use it on a build that will serve MCP over stdio.
4. Options on the command line are ignored when a spec file is given (except the six listed above).
5. On Windows `mcp` pulls `pywin32`; contrib hooks for `pythoncom`/`win32com` exist, but that the frozen stdio server starts on Windows is **[Unverified]**.
6. UPX left off (`upx=False`): the man page says UPX can corrupt certain binaries (`--upx-exclude`).
7. Python: pyinstaller supports `<3.16`; freeze with the pinned 3.13 (or 3.14).

---

## 8. GitHub Actions

Action inputs verified from each `action.yml` at the tag shown in §0:
- `astral-sh/setup-uv@v10.4.2`: `version`, `version-file`, `resolution-strategy`, `python-version` ("The version of Python to set UV_PYTHON to"), `python-arch`, `activate-environment`, `venv-path`, `no-project`, `working-directory`, `checksum`, `require-checksums`, `github-token`, `enable-cache` (`true|false|auto`, default `auto`), `cache-dependency-glob`, `restore-cache`, `save-cache`, `cache-suffix`, `cache-local-path`, `prune-cache`, `cache-python`, `ignore-nothing-to-cache`, `ignore-empty-workdir`, `tool-dir`, `tool-bin-dir`, `manifest-file`, `download-from-astral-mirror`, `add-problem-matchers`, `quiet`. `version` accepts e.g. `"0.5.0"`, `"latest"`, `"latest-known"`; default "searches for version in config files, then latest". Note: `enable-cache: auto` is disabled for "release, tag push, pull_request_target, and workflow_run events".
- `actions/setup-node@v7`: `node-version`, `node-version-file`, `cache`, ...
- `actions/upload-artifact@v7`: `name`, `path`, `if-no-files-found`, `retention-days`, `compression-level`, `overwrite`, `include-hidden-files`, `archive`.
- `actions/download-artifact@v8`: `name`, `path`, `pattern`, `merge-multiple`, ...
- `softprops/action-gh-release@v3`: `files`, `tag_name`, `name`, `body`, `draft`, `prerelease`, `generate_release_notes`, `fail_on_unmatched_files`, ...
- mcpb CLI (https://raw.githubusercontent.com/anthropics/mcpb/main/CLI.md): `mcpb validate <manifest|dir>`, `mcpb pack <directory> [output]` ("Validates the manifest.json", excludes dev files, "Creates a compressed .mcpb file (ZIP with maximum compression)"), `mcpb info <file>`, `mcpb sign/verify/unsign`, `mcpb init`.

```yaml
# .github/workflows/ci.yml
name: ci

on:
  push:
    branches: [main]
    tags: ["v*"]
  pull_request:

permissions:
  contents: read

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10.4.2      # no floating v10 tag exists
        with:
          version: "0.13.13"
          enable-cache: true
      - run: uv sync --locked --no-default-groups --group lint
      - run: uv run --no-sync ruff check --output-format=github .
      - run: uv run --no-sync ruff format --check .
      - run: uv run --no-sync lint-imports

  test:
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, windows-latest]
        python-version: ["3.12", "3.13", "3.14"]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10.4.2
        with:
          version: "0.13.13"
          python-version: ${{ matrix.python-version }}
          enable-cache: true
      # Deploy dependencies only: proves the deploy path runs without scikit-learn/pandas/pyarrow.
      - run: uv sync --locked --no-default-groups --group test
      - run: uv run --no-sync pytest -m "not e2e and not regression"
      # Research path, one platform is enough.
      - if: matrix.os == 'ubuntu-latest'
        run: |
          uv sync --locked --no-default-groups --group test --extra research
          uv run --no-sync pytest -m regression

  wheel:
    if: startsWith(github.ref, 'refs/tags/v')
    needs: [lint, test]
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10.4.2
        with:
          version: "0.13.13"
      - run: uv build --no-sources
      - uses: actions/upload-artifact@v7
        with:
          name: python-dist
          path: dist/*
          if-no-files-found: error

  bundle:
    if: startsWith(github.ref, 'refs/tags/v')
    needs: [lint, test]
    strategy:
      fail-fast: false
      matrix:
        os: [windows-latest, ubuntu-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v7
      - uses: astral-sh/setup-uv@v10.4.2
        with:
          version: "0.13.13"
          python-version: "3.13"
      - run: uv sync --locked --no-default-groups --group build --no-editable
      - run: uv run --no-sync pyinstaller --noconfirm --clean packaging/pyinstaller/ringpepcert.spec
      - name: Smoke-test the frozen CLI
        shell: bash
        run: ./dist/ringpepcert/ringpepcert --version
      - name: Stage the extension directory
        shell: bash
        run: |
          mkdir -p packaging/mcpb/server
          cp -r dist/ringpepcert packaging/mcpb/server/ringpepcert
      - uses: actions/setup-node@v7
        with:
          node-version: "22"
      - name: Validate and pack the .mcpb
        shell: bash
        run: |
          npx --yes @anthropic-ai/mcpb@2.1.2 validate packaging/mcpb/manifest.json
          npx --yes @anthropic-ai/mcpb@2.1.2 pack packaging/mcpb "ringpepcert-${{ github.ref_name }}-${{ runner.os }}.mcpb"
      - uses: actions/upload-artifact@v7
        with:
          name: bundle-${{ runner.os }}
          path: |
            ringpepcert-*.mcpb
            dist/ringpepcert/
          if-no-files-found: error

  release:
    if: startsWith(github.ref, 'refs/tags/v')
    needs: [wheel, bundle]
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: actions/download-artifact@v8
        with:
          path: artifacts
      - uses: softprops/action-gh-release@v3
        with:
          files: |
            artifacts/python-dist/*
            artifacts/bundle-*/*.mcpb
          fail_on_unmatched_files: true
```

**[Unverified]** in this workflow (not opened in this run): generic workflow syntax (`on`, `if: startsWith(...)`, `matrix`, `permissions`, `runner.os`, `github.ref_name`); runner labels `windows-latest` (`ubuntu-latest` appears in the uv docs); `npx --yes`; a suitable Node version for mcpb 2.1.2 (no `engines` field published); how upload-artifact v7 lays out a multi-path artifact and how download-artifact v8 nests directories when no `name` is given (affects the `files:` globs); file permissions of the PyInstaller executable after an artifact round trip on Linux. For a stricter supply chain, pin every action by commit SHA as the uv docs do, and add `require-checksums: true` to setup-uv.

mcpb manifest facts relevant to what `pack` consumes (https://raw.githubusercontent.com/anthropics/mcpb/main/MANIFEST.md, **main branch**, not tied to npm 2.1.2):
- "Four server types are supported": `node`, `python` (dependencies bundled in `server/lib` or `server/venv`), `binary` ("Pre-compiled executable with all dependencies included ... Completely self-contained"), and `uv` ("Python server using UV runtime (v0.4+)": `manifest_version: "0.4"`, `server.type = "uv"`, `entry_point`, a `pyproject.toml` in the bundle, "Must NOT include `server/lib/` or `server/venv/`", "dependencies ... installed by the host application using UV", "Handles compiled dependencies (pydantic, numpy, etc.)", bundle "~100 KB").
- Binary example: `"mcp_config": {"command": "server/my-server", "args": [...], "env": {}}` with "For binaries, apps will automatically append `.exe` on Windows", `platform_overrides` for `win32`/`darwin`, and `compatibility.platforms`.
- **Decision point D3:** PyInstaller one-folder + `binary` type gives one `.mcpb` per OS with no runtime needed. The `uv` type gives one small cross-platform `.mcpb` but relies on the host installing dependencies with uv (network at install time). **[Unverified]**: whether `@anthropic-ai/mcpb@2.1.2` (published 2025-12-04) validates `manifest_version` "0.4"/`uv`; whether current Claude Desktop runs the `uv` type; whether a relative `command` such as `server/ringpepcert/ringpepcert` or `${__dirname}/server/ringpepcert/ringpepcert` is the right form for a one-folder binary.

---

## 9. Import boundary: deploy path never imports research code

Three independent layers; all can be on at once.

### 9.1 pytest (no third-party dependency)

Static check (AST; catches imports inside functions and `TYPE_CHECKING` blocks too) plus a run-time check in a fresh interpreter (catches transitive and dynamic imports at import time).

```python
# tests/test_import_boundary.py
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import ringpepcert

PKG_ROOT = Path(ringpepcert.__file__).resolve().parent
DEPLOY = ("io", "geometry", "predict", "report", "cli", "mcp_server")
FORBIDDEN = ("ringpepcert.research", "sklearn", "pandas", "pyarrow")


def _is_forbidden(name: str) -> bool:
    return any(name == f or name.startswith(f + ".") for f in FORBIDDEN)


def _deploy_files() -> list[Path]:
    files = [PKG_ROOT / "__init__.py"]
    for name in DEPLOY:
        module, package = PKG_ROOT / f"{name}.py", PKG_ROOT / name
        if module.is_file():
            files.append(module)
        elif package.is_dir():
            files.extend(sorted(package.rglob("*.py")))
        else:
            raise AssertionError(f"deploy unit ringpepcert.{name} not found")
    return files


def _module_name(path: Path) -> tuple[str, bool]:
    rel = path.relative_to(PKG_ROOT.parent).with_suffix("")
    parts = list(rel.parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts.pop()
    return ".".join(parts), is_package


def _imported_names(source: str, module: str, is_package: bool) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    pkg_parts = module.split(".") if is_package else module.split(".")[:-1]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            out += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg_parts[: len(pkg_parts) - (node.level - 1)]
                prefix = ".".join(base + ([node.module] if node.module else []))
            else:
                prefix = node.module or ""
            out.append((node.lineno, prefix))
            out += [(node.lineno, f"{prefix}.{a.name}") for a in node.names if a.name != "*"]
    return out


@pytest.mark.smoke
@pytest.mark.parametrize("path", _deploy_files(), ids=lambda p: str(p.relative_to(PKG_ROOT)))
def test_no_forbidden_import_statements(path: Path) -> None:
    module, is_package = _module_name(path)
    hits = [
        f"{path.name}:{lineno}: {name}"
        for lineno, name in _imported_names(path.read_text(encoding="utf-8"), module, is_package)
        if _is_forbidden(name)
    ]
    assert not hits, "deploy path imports research-only code:\n" + "\n".join(hits)


@pytest.mark.smoke
def test_deploy_modules_do_not_load_research_stack() -> None:
    code = (
        "import importlib, sys\n"
        f"for name in {DEPLOY!r}:\n"
        "    importlib.import_module('ringpepcert.' + name)\n"
        f"forbidden = {FORBIDDEN!r}\n"
        "bad = sorted(m for m in sys.modules\n"
        "             if any(m == f or m.startswith(f + '.') for f in forbidden))\n"
        "print('\\n'.join(bad))\n"
        "raise SystemExit(1 if bad else 0)\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, f"loaded at import time:\n{proc.stdout}{proc.stderr}"
```
Status: `_imported_names` + `_is_forbidden` were run in memory on 12 synthetic cases (absolute, `from .. import research`, `from ..research import x`, package `__init__` relative imports, function-level import, near-miss name `pandasx`), all correct. The file as a whole has not been run against the project. Limits: the static test cannot see `importlib.import_module("pan" + "das")`; the run-time test only sees what is imported at module import time (a lazy import inside a function that is never called passes). Run the run-time test in the CI job that has **no** research extra as well as locally where the extra is installed.

### 9.2 import-linter 2.17

Config syntax (https://github.com/import-linter/import-linter `docs/get_started/configure.md`, `docs/contract_types/forbidden.md`, `docs/contract_types/index.md` at v2.17):

```toml
[tool.importlinter]
root_package = "ringpepcert"
include_external_packages = true

[[tool.importlinter.contracts]]
name = "Deploy path must not import research code or research-only libraries"
type = "forbidden"
source_modules = [
    "ringpepcert.io",
    "ringpepcert.geometry",
    "ringpepcert.predict",
    "ringpepcert.report",
    "ringpepcert.cli",
    "ringpepcert.mcp_server",
]
forbidden_modules = [
    "ringpepcert.research",
    "sklearn",
    "pandas",
    "pyarrow",
]
```
Run: `uv run lint-imports` (alias `import-linter lint`).

Verified semantics: `forbidden_modules` "may include root level external packages (i.e. `django`, but not `django.db.models`). If external packages are included, the top level configuration must have `include_external_packages = True`." `as_packages` defaults to true (subpackages included). `allow_indirect_imports` defaults to off, so a chain `cli -> something -> research` also breaks the contract. Optional keys: `ignore_imports = ["a.b -> c.d"]`, `unmatched_ignore_imports_alerting` (`error` default), `broken_contract_guidance`, top-level `exclude_type_checking_imports = true`. Wildcards: `*` one level, `**` recursive, must replace a whole module name. pre-commit: must be `language: system` "to allow Import Linter to analyze your packages from within a virtual environment" (or the published hook id `import-linter`).

**[Unverified]**: whether import-linter counts imports written inside function bodies; what it reports when a forbidden external package (e.g. `pyarrow`) is not imported anywhere in the codebase; behaviour when a listed source module does not exist yet.

### 9.3 Ruff `TID251` (already in §3)

Editor-time feedback: ban the four names globally, lift the ban for `src/ringpepcert/research/**`, `scripts/**`, `tests/research/**` through `per-file-ignores`. Cheapest layer, but it only sees direct imports in each file.

---

## 10. MCP Python SDK 2.3.0 re-check (items requested)

All from the v2.3.0 tag: source under https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/ and docs via Context7 `/modelcontextprotocol/python-sdk` (version 2.3.0).

| Item | Verified fact | Source file |
|---|---|---|
| `MCPServer` import | `from mcp.server import MCPServer` (`mcp/server/__init__.py` `__all__` = CacheHint, Server, ServerRequestContext, MCPServer, NotificationOptions, InitializationOptions) and `from mcp.server.mcpserver import MCPServer` | `src/mcp/server/__init__.py`, `src/mcp/server/mcpserver/__init__.py` |
| `Context` import | `from mcp.server.mcpserver import Context` (**not** exported from `mcp.server`) | `src/mcp/server/mcpserver/__init__.py`, `docs_src/progress/tutorial001.py` |
| Constructor | `MCPServer(name=None, title=None, description=None, instructions=None, website_url=None, icons=None, version="", auth_server_provider=None, token_verifier=None, *, tools=None, resources=None, extensions=None, debug=False, log_level="INFO", warn_on_duplicate_*=True, dependencies=None, lifespan=None, auth=None, resource_security=..., request_state_security=None, cache_hints=None, subscriptions=None, middleware=None)` | `src/mcp/server/mcpserver/server.py` line 158 |
| `instructions` | Pass **by keyword**: `MCPServer("Demo", instructions="...")`. v2 inserted `title` and `description` before `instructions`, so a positional second argument "silently lands in `title`" and the server "stops sending `instructions` in the initialize result". Transport options (`port`, ...) on the constructor raise `TypeError`. | `docs/migration.md`, `docs/run/index.md` |
| `@mcp.tool()` | `tool(name=None, title=None, description=None, annotations: ToolAnnotations | None = None, icons=None, meta=None, structured_output: bool | None = None)`; bare `@mcp.tool` raises `TypeError("... Use @tool() instead of @tool")` | `server.py` line 669 |
| `structured_output` | `None` auto-detects from the return annotation; `True` makes a non-serialisable return type an import-time error; `False` gives text only, no `output_schema`, no validation | `server.py` docstring, `docs/servers/structured-output.md` |
| `ToolAnnotations` | `from mcp.types import ToolAnnotations` (`mcp.types` mirrors the separate `mcp_types` package: "every name is the same object"). Fields used in docs: `read_only_hint`, `open_world_hint`, `destructive_hint`, `idempotent_hint` (snake_case). Hints are "not security". | `docs_src/tools/tutorial005.py`, `docs/servers/tools.md`, `src/mcp/types/__init__.py` |
| Pydantic model return | `-> WeatherData` and `return WeatherData(...)`: the model is the `output_schema` (no `result` wrapper), `structured_content` is the object field for field, and `content` is one `TextContent` holding the same object as indented JSON (`pydantic_core.to_json(result, fallback=str, indent=2)`). The return value is validated against the schema; a mismatch gives `is_error=True` with `Error executing tool <name>`. | `docs/servers/structured-output.md`, `func_metadata.py` `convert_result`, `_convert_to_content` |
| Custom text + structured content | Return a `CallToolResult` yourself. `convert_result` passes a returned `CallToolResult` through unchanged, and when the annotation is `Annotated[CallToolResult, Model]` it uses `Model` as the output model and validates `result.structured_content` against it (unless `is_error`). A bare `-> CallToolResult` annotation yields no output schema. `CallToolResult` may not appear in a Union/Optional. Field names: `content`, `structured_content`, `is_error`. | `func_metadata.py` lines 204-207 and 416-437 (source reading, **not executed**); `docs/migration.md` shows `CallToolResult(content=[TextContent(type="text", text=...)], structured_content=data)` |
| Tool error | `from mcp.server.mcpserver.exceptions import ToolError`; `raise ToolError("message")` -> result with `is_error=True`, content text `"Error executing tool <name>: <message>"`, `structured_content=None`, logged at INFO without traceback. Any other exception (except `MCPError`) is a crash: the model sees only `Error executing tool <name>` and the traceback is logged at ERROR. Inside a pydantic validator raise `ValueError`. | `src/mcp/server/mcpserver/exceptions.py`, `docs/servers/handling-errors.md` |
| Progress | `async def report_progress(self, progress: float, total: float | None = None, message: str | None = None) -> None` on `Context`; `progress` must increase on every report. Usage: `await ctx.report_progress(done, total=len(urls), message=f"...")` | `src/mcp/server/mcpserver/context.py` line 120, `docs/handlers/progress.md` |
| Run | `run(self, transport: Literal["stdio", "sse", "streamable-http"] = "stdio", **kwargs)`; stdio overload takes no other argument; `mcp.run()` == `mcp.run(transport="stdio")`; it blocks; "Keep `run()` under `if __name__ == "__main__":`" | `server.py` line 370-425, `docs/run/index.md` |
| Sync vs async tools | "A plain `def` tool works too: the SDK runs it in a thread so it never blocks the server." | `docs/servers/tools.md` |
| Input schema | Type hints are the schema; `Annotated[int, Field(ge=1, le=50)]`; `Literal[...]` gives an enum; bad arguments are rejected before the function runs with an error the model can read | `docs/servers/tools.md` |

Skeleton consistent with the above (not executed):

```python
# src/ringpepcert/mcp_server.py
from __future__ import annotations

from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from ringpepcert import __version__
from ringpepcert.schema import AnalysisEnvelope

server = MCPServer(
    "RingpepCert",
    instructions=(
        "Reads 5 Protenix-v2 mmCIF poses of a cyclic peptide-receptor complex and returns, per "
        "residue pair, the probability that the contact is also seen experimentally."
    ),
    version=__version__,
)


@server.tool(
    name="analyze_poses",
    title="Analyze predicted poses",
    description="Compute per-contact experimental-support probabilities for 5 predicted poses.",
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    structured_output=True,
)
async def analyze_poses(
    pose_dir: Annotated[str, Field(description="Absolute path of the folder with the 5 mmCIF files.")],
    ctx: Context,
) -> Annotated[CallToolResult, AnalysisEnvelope]:
    try:
        poses = ...  # load + validate
    except FileNotFoundError as exc:
        raise ToolError(f"Pose folder not found: {exc}") from exc
    for i in range(1, 6):
        ...
        await ctx.report_progress(i, total=5, message=f"pose {i}/5 processed")
    envelope: AnalysisEnvelope = ...
    return CallToolResult(
        content=[TextContent(type="text", text="<short human-readable summary>")],
        structured_content=envelope.model_dump(mode="json"),
    )


def main() -> None:
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
```
Simpler variant: annotate `-> AnalysisEnvelope` and return the model; the SDK then puts the full JSON into both `content` and `structured_content`.

**[Unverified]** for this skeleton: (a) the `Annotated[CallToolResult, Model]` path publishes `output_schema` and validates as read from source; run a `tools/list` + `tools/call` test; (b) `structured_output=True` combined with a `CallToolResult` annotation; (c) `read_only_hint=True` is only truthful for tools that write no files; a tool that writes a report file needs different hints; (d) CPU-bound numpy work inside an `async def` tool blocks the event loop; either make the tool a plain `def` (thread, but then `await ctx.report_progress` is unavailable) or off-load with anyio's thread helper, whose API was not opened; (e) the constructor default `version=""` behaviour when omitted.

---

## 11. Consolidated [Unverified] list

1. hatchling `[build-system]` table (only relevant if uv_build is rejected).
2. `license` field syntax; `wheel-exclude` glob to drop `ringpepcert/research` (D1).
3. WSL: behaviour when `UV_PROJECT_ENVIRONMENT` is unset and a Windows `.venv` exists on `/mnt/<drive>`; real link/copy behaviour on the Windows mount.
4. Ruff: `banned-api` coverage of submodule imports; `**.py` per-file-ignore globs.
5. Typer/Click exit codes for usage errors and uncaught exceptions; `IntEnum` accepted by `typer.Exit(code=...)`.
6. Pydantic: `extra='forbid'` key (not returned by the docs query); emitted JSON Schema shape for discriminated unions and Literals; NaN handling in `model_dump(mode="json")`.
7. PyInstaller: gemmi Windows wheel DLL layout; mcp/mcp_types hidden imports or metadata needs; pywin32 in the frozen stdio server; `importlib.resources.files()` when frozen; cross-building statement. All need one real build + smoke test per OS.
8. GitHub Actions: generic workflow syntax, `windows-latest` label, `npx --yes`, Node version for mcpb, artifact directory layout for the release globs, executable bit after artifact round trip.
9. mcpb: whether CLI 2.1.2 accepts manifest 0.4 / `uv` server type; whether Claude Desktop runs the `uv` type; correct `command` path form for a one-folder binary (D3). MANIFEST.md was read from the `main` branch.
10. import-linter: function-level imports; a forbidden external package absent from the import graph; missing source modules.
11. MCP SDK: the five skeleton items in §10.
12. All proposed file bodies are untested against the project (nothing was installed or built).
