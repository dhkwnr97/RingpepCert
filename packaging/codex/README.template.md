# RingpepCert {{VERSION}} for Codex

{{BUNDLE_NOTE}}

1. Install uv and extract the archive to a permanent directory.
2. Copy the server block in `codex-config.toml` to `~/.codex/config.toml`. Replace
   `REPLACE_WITH_ABSOLUTE_PATH` with the absolute directory path. Keep single quotes
   around Windows paths. If a path contains a single quote, use double quotes and forward slashes.
3. Run `uv run --directory <absolute-path>/server server.py` once to install the locked dependencies.
   Stop the process with Ctrl+C after startup.
4. Optionally copy `skills/ringpepcert-contact-report` to `~/.agents/skills/`.
5. Restart Codex and check `/mcp`.

Extract the matching example archive under Documents. Ask Codex to validate the absolute
path to `cyc8_demo`, analyze it and show the report. By default the server can access
existing Desktop, Documents and Downloads folders. Add explicit roots using `--allow-dir`.
Only enable directories that the server needs.
