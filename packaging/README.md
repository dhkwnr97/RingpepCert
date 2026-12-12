# Building the release archives

Run the following commands from the repository root with uv on PATH.
The portable archives contain the inference package, pinned dependencies, local
server entry point, model bundles and license. The example contains synthetic inputs.
The build excludes the research package and local datasets.

```sh
uv sync --locked
uv run python scripts/build_dist.py --out dist
```

To include the standalone extension, build the server on Windows x64 first.

```powershell
uv run --group build pyinstaller --noconfirm --distpath build/frozen packaging/pyinstaller/ringpepcert-mcp.spec
uv run python scripts/build_dist.py --out dist --binary-dir build/frozen/ringpepcert-mcp
```

Use a fresh output directory for each release. The binary directory must contain the
executable and all support files. Review the staged manifests and test the server on a
copy of the synthetic input. Compare the final archives against the release checksums.

When changing package metadata or dependencies, update the project lock first, then run
`uv run python scripts/build_dist.py --update-lock`. Review both lockfiles and run the
installation tests. The build derives release filenames and descriptions from project
metadata and installed bundle kinds.
