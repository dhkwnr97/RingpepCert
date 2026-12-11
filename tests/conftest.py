"""Fixtures shared by all tests.

Kept import-light on purpose: nothing here imports gemmi, mcp or typer, so collecting
the tests does not load them. Tests never read ambient environment variables or the real
home folder: settings are built with ``env={}`` and a state folder under ``tmp_path``.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ringpepcert.names import DEFAULT_OUTPUT_DIRNAME
from ringpepcert.settings import Settings, load_settings

# A run folder left behind by trying the demo inside the repository is not part of the example.
_IGNORE_RUN_FOLDERS = shutil.ignore_patterns(DEFAULT_OUTPUT_DIRNAME)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def example_dir(repo_root: Path) -> Path:
    """The committed ``cyc8_demo`` example (holds ``case.json``). Do not write into it."""
    return repo_root / "examples" / "synthetic" / "cyc8_demo"


@pytest.fixture(scope="session")
def protenix_demo_dir(repo_root: Path) -> Path:
    """The committed folder that holds ``SYNTHETIC_FIXTURE_seq_Protenix``. Do not write into it."""
    return repo_root / "examples" / "synthetic" / "protenix_layout_demo"


@pytest.fixture
def cyc8_copy(example_dir: Path, tmp_path: Path) -> Path:
    """A private copy of ``cyc8_demo``, so that run folders never land in the repository."""
    return Path(shutil.copytree(example_dir, tmp_path / "cyc8_demo", ignore=_IGNORE_RUN_FOLDERS))


@pytest.fixture
def protenix_copy(protenix_demo_dir: Path, tmp_path: Path) -> Path:
    """A private copy of the folder that holds ``SYNTHETIC_FIXTURE_seq_Protenix``."""
    target = tmp_path / "protenix_layout_demo"
    return Path(shutil.copytree(protenix_demo_dir, target, ignore=_IGNORE_RUN_FOLDERS))


@pytest.fixture
def state_dir(tmp_path: Path) -> Path:
    return tmp_path / "state"


@pytest.fixture
def settings(state_dir: Path) -> Settings:
    """CLI-like settings: no path restriction, state under ``tmp_path``, built-in bundles only."""
    return load_settings(restrict_paths=False, state_dir=str(state_dir), env={})


@pytest.fixture
def restricted_settings(tmp_path: Path, state_dir: Path) -> Settings:
    """MCP-like settings: only ``tmp_path`` may be read or written."""
    return load_settings(
        restrict_paths=True, allow_dirs=[str(tmp_path)], state_dir=str(state_dir), env={}
    )


@pytest.fixture
def anyio_backend() -> str:
    """Run ``@pytest.mark.anyio`` tests on asyncio only."""
    return "asyncio"
