# Installing RingpepCert

Choose one server package for each client. The example archive is optional.
Download the files from [GitHub Releases](https://github.com/dhkwnr97/RingpepCert/releases).
Replace `<version>` in the filenames with the release number.

| File | Intended use | Requirements |
|---|---|---|
| `ringpepcert-<version>-uv.mcpb` | Claude Desktop extension | Network access during setup |
| `ringpepcert-<version>-binary-win32.mcpb` | Standalone Windows extension | Windows x64, local extensions enabled |
| `ringpepcert-<version>-claude-plugin.zip` | Claude Code or a compatible local plugin host | uv on PATH |
| `ringpepcert-<version>-codex.zip` | Codex with a local MCP server | uv on PATH |
| `ringpepcert-<version>-example-cyc8_demo.zip` | Installation check | A working server or CLI |

Use `Get-FileHash -Algorithm SHA256 <file>` in PowerShell or `sha256sum <file>` on Linux.
Compare the digest with the corresponding entry in `SHA256SUMS`. The Windows binary is
unsigned. Follow your organization's software policy if Windows blocks it.

## Desktop extension

In Claude Desktop, open the extension settings and select the local installation option.
Choose one MCPB file, review the requested folders and enable the extension. Leave the
file extension unchanged. Some managed installations disable local extensions.

## Codex and Claude Code

Install [uv](https://docs.astral.sh/uv/) and verify that `uv --version` works in the
environment that launches the server. For Codex, extract the archive into a permanent
location. Copy its MCP server block into `~/.codex/config.toml`. Replace the path
placeholder with the absolute path of the extracted directory. Use single quotes around
Windows paths in TOML. When the path itself contains a single quote, use double quotes
with forward slashes. The optional skill goes in `~/.agents/skills/`.

To populate the dependency cache before starting a client, run the following command
with the actual path. Quote the directory if it contains spaces.

```text
uv run --directory <absolute-path>/server server.py
```

Wait for startup, stop the terminal process with Ctrl+C, restart Codex and check
`/mcp`. For Claude Code, load the plugin archive with `claude --plugin-dir` or use
the local plugin installer provided by your client. A remote-only client cannot read a
folder on your computer through this local server.

## Verify installation

Extract the example into a writable folder under Documents. Ask the client to validate
the absolute path of `cyc8_demo`, analyze the returned case handle and retrieve the
report. Confirm that the selected bundle is `synthetic-fixture-v1` and the report labels
the probabilities as illustrative. A copy of the example is included in the source tree.
The [README](../README.md) gives the equivalent CLI commands.

## Folder access and troubleshooting

- The MCP server uses existing Downloads, Documents and Desktop folders by default.
  Pass `--allow-dir` for each explicit root or set `RINGPEPCERT_ALLOWED_DIRS` using
  the system path separator. An explicit list replaces the default roots.
- For `path_not_allowed`, check the resolved path and the server's configured roots.
  A shell and a client may see different environment variables.
- Use `RINGPEPCERT_OUTPUT_DIR` for a writable output location. Keep the state directory
  stable across calls so that case handles and run IDs remain available.
- If the engine condition is uncertain, select `unknown`. You can still inspect distances
  and pose support. Do not guess a condition to obtain probabilities.
- A frozen Windows build must include the whole PyInstaller output directory. The
  executable alone lacks its supporting libraries.

## Building from source

Use Python 3.12–3.14 and run `uv sync --locked`. Run `uv run python scripts/build_dist.py`
to generate the portable archives. Maintainers use `--update-lock` only when intentionally
updating the packaged server lock. See the [packaging guide](../packaging/README.md)
for the Windows build. Automated checks cover server startup and tool calls. Individual
desktop host versions and enterprise installations may behave differently.
