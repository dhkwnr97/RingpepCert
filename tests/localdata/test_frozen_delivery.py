"""Local interface parity with only the selected RING bundle in an extra folder."""

import json
import shutil
from pathlib import Path

import pytest
from mcp import Client
from typer.testing import CliRunner

from ringpepcert import cli, mcp_server
from ringpepcert.io.hashing import sha256_file
from ringpepcert.names import ENV_ALLOWED_DIRS, ENV_BUNDLE_DIRS, ENV_OUTPUT_DIR

pytestmark = [pytest.mark.localdata, pytest.mark.research, pytest.mark.anyio]


async def test_selected_bundle(protenix_copy, tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    manifest = root / "configs/FREEZE_v5.sha256"
    if not manifest.exists():
        pytest.skip("No private v5 manifest")
    digest, name = next(
        line.split("  ")
        for line in manifest.read_text().splitlines()
        if line.endswith("/rp-ring-dev-protenix-v2-s20261205.bundle.json")
    )
    folder = tmp_path / "selected"
    folder.mkdir()
    path = Path(shutil.copy(root / name, folder))
    assert sha256_file(path) == digest
    (folder / "SHA256SUMS").write_text(f"{digest}  {path.name}\n")
    condition = "holo_receptor_template_given"
    for env in (ENV_OUTPUT_DIR, ENV_BUNDLE_DIRS, ENV_ALLOWED_DIRS):
        monkeypatch.delenv(env, raising=False)

    def command(*args):
        run = CliRunner().invoke(
            cli.app, ["--state-dir", str(tmp_path / "cli"), "--bundle-dir", str(folder), *args]
        )
        assert run.exit_code == 0, run.stderr
        return json.loads(run.stdout)

    a = command("validate", str(protenix_copy), "--condition", condition)
    assert a["default_bundle"] == path.name.removesuffix(".bundle.json")
    result = command("analyze", a["case_handle"])
    one = json.loads(Path(result["files"]["result.json"]).read_text(encoding="utf-8"))
    monkeypatch.setattr(mcp_server, "_configured", {})
    mcp_server.configure(
        allow_dirs=[str(tmp_path)],
        state_dir=str(tmp_path / "server"),
        bundle_dirs=[str(folder)],
        env={},
    )
    async with Client(mcp_server.mcp, raise_exceptions=True) as client:
        b = (
            await client.call_tool(
                "validate_case", dict(path=str(protenix_copy), condition=condition)
            )
        ).structured_content
        assert b["default_bundle"] == a["default_bundle"]
        run = (
            await client.call_tool("analyze_case", dict(case_handle=b["case_handle"]))
        ).structured_content
        two = json.loads(Path(run["files"]["result.json"]).read_text(encoding="utf-8"))
    assert one["header"]["bundle_sha256"] == two["header"]["bundle_sha256"] == digest
    assert one["scored"] and one["scored"] == two["scored"]
    assert one["withheld"] == two["withheld"]
