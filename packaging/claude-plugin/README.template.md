# RingpepCert {{VERSION}} for local Claude clients

{{BUNDLE_NOTE}}

The archive contains a local stdio MCP server, a skill and the plugin manifest.
Install uv, then load the archive with the client’s plugin installer or Claude Code's
`--plugin-dir` option. The first launch downloads Python dependencies.

Extract the example under Documents. Ask the client to validate the full path to
`cyc8_demo`, analyze it and retrieve the report. Existing Desktop, Documents and Downloads
folders are allowed by default. Use `RINGPEPCERT_ALLOWED_DIRS` to supply explicit roots
when supported by the host. For a Desktop chat extension, use the separate MCPB package.
