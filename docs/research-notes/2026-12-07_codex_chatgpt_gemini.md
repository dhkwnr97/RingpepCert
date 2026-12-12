# Local MCP clients and filesystem access

Engineering note from 7 December 2026. The central constraint is where the server
runs. A client can use local prediction folders only when the server has access
to the same filesystem. A hosted connector cannot resolve a workstation path
without a separate local integration.

## Codex

The release includes a TOML configuration block, a local Python server and an
optional skill. Replace the absolute-path placeholder before starting the client.
TOML literal strings preserve backslashes in Windows paths. Use forward slashes
inside a double-quoted path if the path contains an apostrophe. Run the server
once in a terminal to populate the package cache before testing the client.

## Other hosts

The interface uses stdio. An alternative client must be able to launch the server
and pass the allowed directories as arguments or environment variables. Confirm
the working directory and path syntax in the environment that actually runs the
process. WSL and Windows may refer to the same files using different paths.

A server that starts in one client has no implied compatibility with another client.
Tests of the local protocol do not certify a hosted ChatGPT, Gemini or Antigravity
integration. The project does not distribute a public network endpoint.

See the [Codex MCP guide](https://developers.openai.com/codex/mcp/),
[configuration reference](https://developers.openai.com/codex/config-reference/)
and [installation guide](../INSTALL.md).
