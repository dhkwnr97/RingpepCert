# Local plugin and desktop extension design

Engineering note from 7 December 2026. The release packages target two client
interfaces. A client that loads Claude Code plugins reads the plugin manifest
and launches a local server. A desktop extension host reads an MCPB manifest.
A successful server test does not establish that either host accepted an installation.

## Plugin layout

The plugin archive places the manifest under `.claude-plugin/`, includes a server
configuration and provides one skill. The server command uses the plugin root so
that a directory containing spaces remains one argument. The skill explains which
tools to call and which warnings to report. Numerical results come from the server.

## Desktop extension

The uv package uses a locked Python environment. The Windows binary package
contains the entire PyInstaller directory, including the runtime libraries.
The standalone package removes the need to resolve Python dependencies at startup.
It remains platform-specific and unsigned.

## Validation

Check the archive layout, manifest, server initialization and three tool calls
independently. Exercise a directory with spaces and a non-ASCII name. Verify that
the server refuses access outside its allowed roots. Inspect the reported bundle
ID and label basis after every package change. A passing synthetic example tests
the integration only.

Design references include the [plugin manifest](https://code.claude.com/docs/en/plugins/manifest-reference),
[plugin components](https://code.claude.com/docs/en/plugins/components),
[local MCP configuration](https://code.claude.com/docs/en/mcp) and the
[MCPB project](https://github.com/anthropics/mcpb).
