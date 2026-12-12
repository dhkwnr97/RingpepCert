# P1 — Tooling survey for building, testing and shipping a local Python stdio MCP server

Survey date: 2026-12-07. Every version/date below was read in this run from the PyPI JSON API
(`https://pypi.org/pypi/<name>/json`), the npm registry (`https://registry.npmjs.org/<name>`),
tagged source on `raw.githubusercontent.com`, Context7, or files already on disk. Nothing was
installed or executed; all code snippets are assembled from the quoted sources and are marked
`[Unverified: not executed]` where they go beyond a verbatim copy.

Notes already on disk that this report builds on and does not repeat:
`r2.txt` (SDK/spec facts) and `r1.txt` (MCPB manifest/runtime facts), both local work notes
(not published); the project's MCP 2.0 study guide; the project's interface design document (not published).

---

## 0. Verdict table

| # | Tool | Latest (date) | Source of version | Verdict | One-line reason |
|---|---|---|---|---|---|
| 1 | `mcp` (official Python SDK) | 2.3.0 (2026-10-02) | PyPI JSON | **Adopt for runtime** (`mcp>=2.3,<3`) | `MCPServer`, stdio, both protocol eras from one server; in-process `Client(server)` is the test harness |
| 1a | `mcp[cli]` extra (`mcp dev/run/install/version`) | same | v2.3.0 `src/mcp/cli/cli.py` | **Dev-only, optional** | Convenience wrappers around `uv run` + Inspector + `claude_desktop_config.json`; not needed by the shipped server |
| 2 | MCP Inspector `@modelcontextprotocol/inspector` | 2.18.0 (2026-12-05); v1 line 1.0.8 (2026-12-04) | npm registry | **Dev-only, adopt** (pin `@2.18.0`) | Official web/CLI/TUI client; `--cli` gives scriptable `tools/list`, `tools/call`, `--strict`, `--protocol-era` |
| 3 | `mcp-use` (Python, import `mcp_use`) | 1.7.1 (2026-09-10) | PyPI JSON | **Skip** | Requires `mcp>=1.24.0,<2.0.0` — cannot be installed next to `mcp` 2.x; agent/LangChain framework with telemetry deps |
| 3a | `mcp-use` (npm, TypeScript) | 2.13.1 (2026-12-03) | npm registry | **Skip** | TypeScript server framework/CLI; no use for a Python server |
| 4 | `fastmcp` (standalone, PrefectHQ) | 4.2.7 (2026-12-04); 3.x line 3.4.13 (2026-12-04) | PyPI JSON | **Skip for v0.1** (record as fallback for Tasks) | v4 supports 2026-07-28 because it sits on `mcp>=2.3.0,<3`; adds a second framework and ~20 extra deps for nothing we need |
| 5 | `mcpb` CLI `@anthropic-ai/mcpb` | 2.1.2 (2025-12-04) | npm registry | **Dev-only, adopt** (`validate`, `pack`, `info`; not `sign`) | Only official packer/validator for `.mcpb` |
| 6 | `@modelcontextprotocol/conformance` | 0.1.16 (2026-03-30) `latest`; 0.2.0-alpha.12 (2026-10-01) `alpha` | npm registry | **Skip** (optional smoke later) | Tests SDK-level protocol conformance over an HTTP URL only; the SDK already runs it in its own CI |
| 7 | pytest stack: `pytest` 9.2.0, anyio pytest plugin (in `anyio` 4.16.0), `inline-snapshot` 0.37.1 (optional) | 2026-10-27 / 2026-11-01 / 2026-12-06 | PyPI JSON | **Dev-only, adopt** | Exactly what the SDK testing guide uses |
| 7a | Third-party pytest plugins (`pytest-mcp-server`/mcptest 0.4.0, `mcp-test-framework` 0.1.1, `pytest-mcp` 0.1.0, `mcp-testing` 0.1.0b4, `mcp-conformance` 0.7.1) | see §7 | PyPI JSON | **Skip** | Small/young third-party projects; SDK `Client` + Inspector `--strict` cover the same ground officially |
| 8 | One-click packaging: MCPB `server.type: "uv"` (primary), PyInstaller 6.22.3 `binary` (fallback), Claude Code plugin with `mcpServers` (`claude plugin validate`) | see §8 | r1.txt + PyPI + cached docs | **Adopt** as already decided in r1 | — |
| 8a | `mcp install`, `fastmcp install`, MCP Registry `server.json` | see §8 | SDK source / Context7 / registry docs | **Skip** as end-user install path | Developer-machine helpers or metadata-only registry (preview) |

Dev prerequisites found on this machine (read-only checks, 2026-12-07): Windows Node `v24.3.0`;
WSL Ubuntu-22.04 interactive shell: `uv 0.6.17`, Node `v24.20.0` (nvm), uv-managed CPython 3.12.10 and 3.13.5.
**Inspector 2.x requires Node `^22.23.4 || ^24.22.1 || >=26.12.1`** (npm `engines` of 2.18.0;
`https://raw.githubusercontent.com/modelcontextprotocol/inspector/2.18.0/docs/v1-to-v2-migration.md`),
so neither installed Node satisfies it; that guide says npm only warns and "it fails later, obscurely".
Action: `nvm install 24` (>= 24.22.1) in WSL before using Inspector 2.18.0. uv latest is 0.13.13 (2026-12-04, PyPI).

---

## 1. Official MCP Python SDK (`mcp` on PyPI)

### 1.1 Version facts (PyPI JSON, fetched 2026-12-07)
- `mcp` **2.3.0**, uploaded 2026-10-02T22:06:52, `requires_python >=3.10`, still the newest release
  (2.x history: 2.0.0 2026-07-28, 2.1.0 08-24, 2.1.1 08-25, 2.0.1 08-26, 2.2.0 09-07, 2.3.0 10-02; v1 line 1.30.0 2026-09-07).
  Source: `https://pypi.org/pypi/mcp/json`.
- `requires_dist` of 2.3.0 (same source): `anyio>=4.9` (`>=4.10` on 3.14), `httpx2>=2.10.0`, `jsonschema>=4.20.0`,
  `mcp-types==2.3.0`, `opentelemetry-api>=1.28.0`, `pydantic>=2.12.0`, `pyjwt[crypto]>=2.10.1`,
  `python-multipart>=0.0.9`, `pywin32>=311` (win32), `sse-starlette>=3.0.0`, `starlette`, `typing-extensions>=4.13.0`,
  `typing-inspection>=0.4.1`, `uvicorn>=0.31.1`; extras `cli` = `typer>=0.16.0`, `python-dotenv>=1.0.0`; `rich` = `rich>=13.9.4`.
- Console script: `mcp = "mcp.cli:app [cli]"` — the `mcp` command only works with the `cli` extra.
  Source: `https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/pyproject.toml`.

### 1.2 What it gives us
**Server side** (details in r2.txt, not repeated): `from mcp.server import MCPServer`, `mcp.run()` defaults to stdio.

**In-process client = the test utility.** v2.3.0 `docs/get-started/testing.md`
(`https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/docs/get-started/testing.md`):
> "The SDK's `Client` class, the same one that connects to a URL or launches a subprocess, also connects **in memory**: pass it your server object and it talks to it directly. No subprocess. No port. Nothing on a wire."

`Client` accepts (v2.3.0 `src/mcp/client/client.py`, class `Client`, a dataclass):
```python
server: Server[Any] | MCPServer | Transport | StdioServerParameters | str
# keyword-only:
raise_exceptions: bool = False
read_timeout_seconds: float | None = None
mode: ConnectMode = "auto"        # "auto" | "legacy" | a modern version string e.g. "2026-07-28"
elicitation_callback: ElicitationFnT | None = None
client_info: Implementation | None = None
cache: CacheConfig | None = field(default_factory=CacheConfig)
# (also sampling_callback, list_roots_callback, logging_callback, log_level, message_handler,
#  prior_discover, input_required_max_rounds, extensions)
```
Method signatures (same file):
```python
async def list_tools(self, *, cursor: str | None = None, meta: RequestParamsMeta | None = None,
                     cache_mode: CacheMode = "use") -> ListToolsResult
async def call_tool(self, name: str, arguments: dict[str, Any] | None = None,
                    read_timeout_seconds: float | None = None,
                    progress_callback: ProgressFnT | None = None, *,
                    input_responses: InputResponses | None = None, request_state: str | None = None,
                    meta: RequestParamsMeta | None = None) -> CallToolResult
```
Top-level exports confirmed in v2.3.0 `src/mcp/__init__.py`: `Client`, `ClientSession`, `StdioServerParameters`,
`stdio_client`, `stdio_server`, `MCPError`.

Era behaviour that tests must know (v2.3.0 `docs/protocol-versions.md`):
> "`MCPServer` answers `server/discover` on every transport — Streamable HTTP, stdio, and the in-process connection your tests use — so against your own server `auto` always lands on `2026-07-28`."

| You write | Negotiation traffic | You get |
|---|---|---|
| `Client(target)` | one `server/discover` probe; `initialize` if it fails | newest version both sides speak |
| `Client(target, mode="legacy")` | the `initialize` handshake | a handshake-era version (docs show `2025-11-25`) |
| `Client(target, mode="2026-07-28")` | none | pinned; `server_info` is `None` |

`client.protocol_version` reports which one was negotiated (same doc).

`raise_exceptions=True` (testing.md): a tool-body exception is always an `is_error=True` result; the flag only
un-sanitises failures **outside** a tool body on the in-process modern connection. In legacy mode the docs say to drop it
("the flag re-raises the failure inside the server task instead of in your test").

Removed v1 helper: `mcp.shared.memory.create_connected_server_and_client_session` is gone; `Client` replaces it
(v2.3.0 `docs/migration.md`, via Context7 `/modelcontextprotocol/python-sdk` version 2.3.0). The low-level
`create_client_server_memory_streams()` still exists in `src/mcp/shared/memory.py` at v2.3.0 but is not needed.

**stdio client.** v2.3.0 `docs/client/transports.md`: "stdio is `Client(StdioServerParameters(...))`. Wrap it in
`stdio_client(...)` yourself only to redirect the child's stderr." `StdioServerParameters` fields
(v2.3.0 `src/mcp/client/stdio.py`): `command: str`, `args: list[str]`, `env: dict[str,str] | None`,
`cwd: str | Path | None`, `encoding: str = "utf-8"`, `encoding_error_handler`.
The child does **not** inherit the parent environment; on Windows only this allow-list is passed
(`DEFAULT_INHERITED_ENV_VARS`, same file): `APPDATA, HOMEDRIVE, HOMEPATH, LOCALAPPDATA, PATH, PATHEXT,
PROCESSOR_ARCHITECTURE, SYSTEMDRIVE, SYSTEMROOT, TEMP, USERNAME, USERPROFILE`; on POSIX `HOME, LOGNAME, PATH, SHELL, TERM, USER`.
`env=` is merged on top. Consequence for us: input/output-root variables and anything like `PYTHONPATH`/`VIRTUAL_ENV`
must be passed explicitly in a subprocess test.

**`mcp` CLI** (v2.3.0 `src/mcp/cli/cli.py`, `docs/run/index.md`, `docs/get-started/real-host.md`):
- `mcp version` — prints the SDK version.
- `mcp run <file.py[:object]> [--transport stdio|sse|streamable-http]` — imports the file, finds a module-level
  `mcp`/`server`/`app` object and calls `run()`; "the only option it forwards is `--transport`"; "`mcp dev` and `mcp run`
  only understand `MCPServer`".
- `mcp dev <file.py[:object]> [--with pkg ...] [--with-editable DIR]` — source builds and runs
  `[npx, "@modelcontextprotocol/inspector"] + ["uv","run","--with","mcp==<installed>", ..., "mcp","run",file_spec]`
  (unpinned Inspector → today 2.18.0). Needs `npx` on PATH.
- `mcp install <file.py[:object]> [--name] [--with] [--with-editable] [-v KEY=VALUE] [-f .env]` — writes into
  `claude_desktop_config.json` (`%APPDATA%\Claude\` on Windows) an entry
  `{"command": "<abs path to uv>", "args": ["run","--frozen","--with","mcp[cli]==<ver>", ..., "mcp","run","<abs file>"]}`
  (v2.3.0 `src/mcp/cli/claude.py`). Fails with `Claude app not found` if the config directory does not exist.

### 1.3 Verdict
- **Runtime: adopt `mcp>=2.3.0,<3`** (no extras). Our own console script (`ringpepcert mcp`) calls `MCPServer.run()`; the
  shipped server does not need typer/python-dotenv from `mcp[cli]`.
- **Dev: `Client` in-process + `Client(StdioServerParameters)`** are the two test harnesses (snippets §9).
- **`mcp dev` / `mcp install`: optional dev conveniences, do not build the product on them.** Reasons: (a) both operate
  on a *file path* (`server.py[:object]`) and `uv run --with`, not on an installed package entry point; (b) `mcp install`
  writes a developer-machine config, not an installable artifact; (c) on WSL `mcp install` looks for `~/.config/Claude`
  (Linux branch of `get_claude_config_path`) and cannot see Windows Claude Desktop.
- `[Unverified]` whether `mcp dev` from SDK 2.3.0 works unchanged with Inspector 2.18.0's argument parser (it passes
  `uv run --with ...` as the ad-hoc target without a `--` separator). The Inspector overview page shows an equivalent
  form working for the web client (`npx @modelcontextprotocol/inspector uvx mcp-server-git --repository ...`,
  `https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector.md`), but the combination was not run here.

---

## 2. MCP Inspector (`@modelcontextprotocol/inspector`)

### 2.1 Version facts (npm registry, fetched 2026-12-07)
- dist-tags: `latest` **2.18.0** (2026-12-05), `v1-latest` 1.0.8 (2026-12-04), `next` 2.0.0-rc.3. 2.0.0 was published 2026-07-28.
- bins in 2.18.0: `mcp-inspector`, `inspector` (launcher), `mcpdo`. `engines.node`: `^22.23.4 || ^24.22.1 || >=26.12.1`.
- v1 is "deprecated and receives security fixes only" (`docs/v1-to-v2-migration.md` at tag 2.18.0); v1 needs Node `>=22.7.5`.

### 2.2 What it gives us (docs: `https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector.md` and sub-pages; cached copies
`insp_cli.md`, `insp_configuration.md`, `insp_protocol-eras.md`, `insp_mcpdo.md`, local work notes, not published)
- Three clients behind one binary: web (default, port 6274), `--cli`, `--tui`; plus `mcpdo` (experimental; connect once, many commands).
- **CLI**: "Each CLI run connects to a server, invokes the single request you name with `--method`, prints the result, and exits."
  Methods include `initialize`, `tools/list`, `tools/call` (`--tool-name`, `--tool-arg key=value` repeatable, or `--tool-args-json`),
  `resources/*`, `prompts/*`, `skills/list`, `skills/get`.
- Output: `--format text` (default) or `--format json` ("a single JSON object on stdout with no banners").
- Exit codes: `0` ok, `1` usage/unexpected, `3` auth, `4` unreachable, `5` "`tools/call` returned `isError: true`, or the tool wasn't found",
  `6` `--strict` schema-portability error, `7/8/9` skills `--verify` failures. Non-zero exits also write one JSON error line on stderr.
- CI gates: `--strict` with `tools/list` ("reports tool-schema portability problems ... exits `6` if any is error-severity").
- **Protocol-era flag** (`insp_protocol-eras.md`; also option text in `clients/cli/src/cli.ts` at tag 2.18.0):
  `--protocol-era <legacy|auto|modern>`; "`legacy` — **The default.** Plain `initialize`, no probing at all";
  `auto` probes `server/discover` then falls back; `modern` pins exactly `2026-07-28`, no fallback. CLI help text:
  "ad-hoc --server-url / target runs otherwise default to legacy".
- **Argument order in `--cli` mode** (`insp_configuration.md`): "everything *before* `--` is the target, and everything after it is the
  Inspector's own options. Without a `--`, the CLI's target is only the leading run of arguments that don't start with a dash,
  so a server that takes flags needs the separator". Web/TUI are the other way round (after `--` goes to the target).
- stdio-specific shared flags: `--cwd <path>`, `-e KEY=VALUE` (repeatable), `--transport stdio|sse|http` (ad-hoc targets).
- `--tool-arg` coercion: each value is JSON-parsed when it parses (`count=1` sends a number); otherwise sent as a string and then
  converted to the schema's declared type. `--tool-args-json` passes the object verbatim.
- Cancellation note: "Over stdio, cancellation is still `notifications/cancelled`" (protocol-eras page).

### 2.3 Verdict
**Dev-only, adopt, pinned (`@modelcontextprotocol/inspector@2.18.0`)**. Use it for: (1) manual exploration in the web UI,
(2) a CI/acceptance gate from outside our own SDK version (it is built on the TypeScript SDK, so it is an independent client
implementation), (3) the `legacy` vs `modern` acceptance test already listed in 05_interfaces_v3.md §8.
Do not make it a Python test dependency: it needs Node >= 24.22.1/22.23.4 and network access for `npx`.
`skills/list --verify` is unusable against `mcp` 2.3.0 (Skills extension not released; r2.txt S8).

---

## 3. mcp-use (`mcp_use`)

### 3.1 Version facts
- PyPI `mcp-use` **1.7.1** (2026-09-10), `requires_python >=3.11`, summary "Full Stack MCP framework for python, build MCP agents,
  clients, and servers." Classifier in repo pyproject: `Development Status :: 3 - Alpha`.
  `requires_dist`: `mcp<2.0.0,>=1.24.0`, `langchain>=1.0.0`, `posthog>=3.0.0`, `scarf-sdk>=0.1.0`, `authlib`, `httpx>=0.27.1`,
  `websockets>=15.0`, `jsonschema-pydantic`, `pydantic<3.0.0,>=2.11.0`, `python-dotenv`, `rich`.
  Sources: `https://pypi.org/pypi/mcp-use/json`; `https://raw.githubusercontent.com/mcp-use/mcp-use/main/libraries/python/pyproject.toml`
  (main branch still says `mcp>=1.24.0,<2.0.0`, version 1.7.1).
- npm `mcp-use` **2.13.1** (2026-12-03), description "MCP framework and CLI built on the official v2 SDK" (TypeScript; `engines.node >=22.22.2`).

### 3.2 What it is
Python README (`libraries/python/README.md`, main): three parts — **MCP Agent** (LangChain-driven agent over MCP tools),
**MCP Client** (`MCPClient.from_dict({"mcpServers": {...}})`, `create_all_sessions()`, `session.list_tools()`,
`session.call_tool(name=..., arguments=...)`), **MCP Server** (`from mcp_use.server import MCPServer`; `server.run(transport="stdio")`).
Direct tool call without an LLM (Context7 `/mcp-use/mcp-use`, `docs/python/client/direct-tool-calls.mdx`):
```python
client = MCPClient(config)
await client.create_all_sessions()
session = client.get_session("everything")
tools = await session.list_tools()
result = await session.call_tool(name="add", arguments={"a": 1, "b": 2})
await client.close_all_sessions()
```

### 3.3 Does it help us?
- **Server features: no.** Its Python server layer sits on SDK v1 (`mcp<2.0.0`), i.e. the pre-`MCPServer`, pre-2026-07-28 SDK.
- **Testing: marginal.** Its client could act as a second, SDK-v1-based (legacy-handshake) client against our stdio server, but it
  **cannot be installed in the same environment as `mcp` 2.x** (the pin conflicts), so it would need its own venv, and
  `Client(..., mode="legacy")` from the official SDK plus the Inspector's default `legacy` era already cover the legacy handshake.
- It also pulls LangChain and two telemetry packages (`posthog`, `scarf-sdk`).

**Verdict: skip** (runtime and dev). Revisit only if an LLM-in-the-loop agent test is wanted, and then in an isolated environment.
`[Unverified]` whether an `mcp-use` Python release compatible with `mcp` 2.x is planned — none exists on PyPI or on the repo's main branch today.

---

## 4. Standalone `fastmcp` (PrefectHQ)

### 4.1 Version facts (PyPI JSON)
- **Current major: 4.** `fastmcp` **4.2.7** (2026-12-04), `requires_python >=3.11`, Apache-2.0. 4.0.0a1 2026-07-21, 4.0.0b1 2026-07-28,
  **4.0.0 GA 2026-08-31**, 4.1.0 2026-10-08, 4.2.0 2026-11-13. A 3.x line is still published (3.4.13, 2026-12-04; 3.0.0 was 2026-02-18).
- `fastmcp` 4.2.7 is a meta-package: `fastmcp-slim[client,server]==4.2.7`. `fastmcp-slim` 4.2.7 server extra requires
  **`mcp<3.0.0,>=2.3.0`** plus `cyclopts`, `griffelib`, `joserfc`, `jsonref`, `jsonschema-path`, `openapi-pydantic`,
  `py-key-value-aio[filetree,memory]`, `pyperclip`, `pyyaml`, `uncalled-for`, `uvicorn`, `watchfiles`, `websockets`, `httpx2`,
  `starlette>=1.0.1`, `pydantic-settings`, `pydantic[email]`, `platformdirs`, `rich`, `python-dotenv` (`https://pypi.org/pypi/fastmcp-slim/json`).

### 4.2 2026-07-28 support — confirmed
Context7 `/prefecthq/fastmcp`:
- `docs/getting-started/upgrading/from-fastmcp-3.mdx`: "FastMCP servers built on the SDK v2 serve multiple protocol eras from the same
  server. ... the sessionless `2026-07-28` era (which discovers capabilities through `server/discover`) and earlier session-based
  handshake versions are all handled simultaneously."
- `docs/updates.mdx`, FastMCP 4.0.0: "the FastMCP release for the new MCP protocol and the rewritten Python SDK v2 ...
  one deployment serves `2026-07-28` and legacy clients"; "**Background tasks** — `@mcp.tool(task=True)` via the
  `io.modelcontextprotocol/tasks` extension in the optional `fastmcp-tasks` package."
This resolves the open item in 05_interfaces_v3.md §10 ("Support for the 2026-07-28 protocol in standalone `fastmcp` was unverified").

### 4.3 Verdict
**Skip for v0.1.** FastMCP 4 is a layer on the same official SDK we already use; it gives nothing our three tools need and
contradicts the agreed minimal deployment dependency set (gemmi, numpy, scipy, pydantic, mcp). Keep one note for the P3+ backlog:
FastMCP 4 is the only surveyed Python route to the Tasks extension (`fastmcp-tasks`), which the official SDK does not implement
(r2.txt S7). `[Unverified]` maturity and host interoperability of `fastmcp-tasks` — not examined.
Its installers (`fastmcp install claude-desktop server.py`, `fastmcp install claude-code server.py`, `fastmcp.json`;
Context7 `docs/integrations/claude-desktop.mdx`, `claude-code.mdx`) are developer-machine helpers like `mcp install`.

---

## 5. `mcpb` CLI (`@anthropic-ai/mcpb`)

- npm `latest` **2.1.2**, published 2025-12-04; bin `mcpb`; description "Tools for building MCP Bundles". No newer release in 12 months
  (registry `modified` 2026-10-07 without a new version).
- Commands (`CLI.md` of `github.com/modelcontextprotocol/mcpb`, cached as a local work note, not published):
  ```
  init [directory]           Create a new MCPB extension manifest
  validate <manifest>        Validate a MCPB manifest file
  pack <directory> [output]  Pack a directory into a MCPB extension
  sign / verify / info / unsign <mcpb-file>
  ```
  - `mcpb init` is interactive and offers "Server type (Node.js, Python, or Binary)" only — it cannot scaffold a `uv` manifest.
  - `mcpb validate manifest.json` or `mcpb validate .` validates against the schema.
  - `mcpb pack . out.mcpb` "Validates the manifest.json", excludes dev files, "Creates a compressed .mcpb file (ZIP with maximum compression)";
    `.mcpbignore` adds exclusions. Note the default exclusion list contains `package-lock.json`, `yarn.lock`, `*.log`, `*.map` — it does not
    list `uv.lock` or `.venv`; add `.venv/`, `__pycache__/`, tests and research data to `.mcpbignore` ourselves.
- Manifest/runtime findings (uv type needs `manifest_version: "0.4"` and an explicit `mcp_config`; do not sign with 2.1.2; env delivery bug
  reports; etc.) are in r1.txt M1–M7 and are not repeated.

**Verdict: dev-only, adopt** — hand-write `manifest.json` (skip `init`), then `mcpb validate` → `mcpb pack` → `mcpb info` in the release script,
invoked as `npx -y @anthropic-ai/mcpb@2.1.2 <cmd>`. `[Unverified]` that `mcpb validate` in 2.1.2 validates a `manifest_version: "0.4"` /
`server.type: "uv"` manifest as expected (r1 reports the strict 0.4 schema requires `mcp_config`; not run here).

---

## 6. Conformance / official test harness

- `@modelcontextprotocol/conformance`: `latest` **0.1.16** (2026-03-30), `alpha` **0.2.0-alpha.12** (2026-10-01); bin `conformance`
  (npm registry). The Python SDK's own CI at tag v2.3.0 pins `@modelcontextprotocol/conformance@0.2.0-alpha.11` and runs
  `--spec-version 2025-11-25` and `--spec-version 2026-07-28` legs against its *everything server*
  (`https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/.github/workflows/conformance.yml`).
- README (`https://raw.githubusercontent.com/modelcontextprotocol/conformance/main/README.md`): server testing is
  `npx @modelcontextprotocol/conformance server --url http://localhost:3000/mcp [--scenario <s>] [--suite active|all|draft|pending]
  [--requirements 2026-07-28] [--expected-failures file.yml]`. **Only `--url` is offered for servers — no stdio launcher.**
  It "validates each JSON-RPC message on the wire against the spec's JSON schema" (`wire-schema-valid` check).

**Verdict: skip.** It measures the SDK's protocol implementation (already done upstream on both wire versions), needs our server on
`streamable-http`, and its scenarios target reference fixtures. `[Unverified]` how many `server` scenarios are meaningful against an
application server that exposes only three tools (scenario list not inspected). If wanted later, the only cheap use is a one-off
`--requirements 2026-07-28` run against `ringpepcert mcp --transport streamable-http` and reading `wire-schema-valid`.

---

## 7. pytest helpers

### 7.1 What the SDK itself prescribes
`docs/get-started/testing.md` @ v2.3.0: `uv add --dev pytest inline-snapshot`; tests use `@pytest.mark.anyio` with an
`anyio_backend` fixture returning `"asyncio"` — i.e. the pytest plugin built into anyio (PyPI package `pytest-anyio` 0.0.0 says:
"The pytest anyio plugin is built into anyio. You don't need this package."). `anyio` is already a runtime dependency of `mcp`.
The SDK's own dev group (v2.3.0 pyproject): `pytest>=8.4.0`, `inline-snapshot>=0.23.0`, `dirty-equals>=0.9.0`, `pytest-xdist`,
`pytest-examples`, `trio`, `pyright`, `ruff`. No pytest-asyncio.

Current versions (PyPI): `pytest` 9.2.0 (2026-10-27), `anyio` 4.16.0 (2026-11-01), `inline-snapshot` 0.37.1 (2026-12-06),
`dirty-equals` 0.11 (2025-11-17), `pytest-asyncio` 1.5.0 (2026-11-12; not needed), `pytest-timeout` 2.4.0 (2025-05-05).

**Verdict: adopt `pytest` + anyio marker; `inline-snapshot` optional** (useful for freezing the three tools' `inputSchema`/`outputSchema`
as a golden value). Do not add `pytest-asyncio` next to the anyio plugin (not required by the documented pattern).

### 7.2 Third-party plugins found (all skipped)
| Package | Version (date) | Notes (from PyPI metadata) |
|---|---|---|
| `pytest-mcp-server` (import/CLI `mcptest`) | 0.4.0 (2026-12-07), Beta, MIT, zero deps | pytest `mcp` fixture via `mcp_command` ini, 21 lint rules (e.g. MCP016 missing `readOnlyHint`), schema snapshots + breaking-change diff, CLI `mcptest lint -- <cmd>`. First release 2026-11-06; single-maintainer repo. Speaks the protocol itself; era support not stated in the part read `[Unverified]` |
| `mcp-test-framework` | 0.1.1 (2026-02-07) | pytest plugin; `mcp>=1.0.0` |
| `pytest-mcp` | 0.1.0 (2025-07-07) | "Pytest-style framework for evaluating MCP servers" |
| `mcp-testing` | 0.1.0b4 (2025-10-13) | golf-mcp local testing framework |
| `mcp-conformance` (PyPI, third-party, not the official npm one) | 0.7.1 (2026-11-22) | "Clause-by-clause ... conformance: record any MCP session, judge it against the specification" |

Reason to skip: none is official; the two things they add (tool-definition lint, schema snapshot) are available from the Inspector's
`tools/list --strict` gate and from an `inline-snapshot`/JSON golden file of `client.list_tools()`.

---

## 8. Packaging a Python MCP server for one-click install

| Route | What it is | Source | Verdict |
|---|---|---|---|
| **MCPB, `server.type: "uv"` (manifest 0.4)** | `.mcpb` zip with `pyproject.toml` + `uv.lock`; host runs `uv run`; no user Python | r1.txt M1/M6 (mcpb repo docs) | **Primary** (already decided in r1) |
| **MCPB, `server.type: "binary"`** via PyInstaller 6.22.3 (2026-09-12, `requires_python <3.16,>=3.8`) or Nuitka 4.4.1 (2026-12-01) | Self-contained exe in the bundle | r1.txt M6; PyPI JSON | **Offline fallback** |
| **Claude Code / Cowork plugin** | `.claude-plugin/plugin.json` + `skills/` + `mcpServers` (inline stdio config with `${CLAUDE_PLUGIN_ROOT}`, or a `./bundle.mcpb` path; "A bundle path or URL must end in `.mcpb` or `.dxt`") ; zip upload for claude.ai/Cowork | cached `pluginsref.md`, `pluginbuild.md` as local work notes, not published (code.claude.com / claude.com plugin docs) | **Adopt** for skill + server together; gate with `claude plugin validate ./plugin` ("the authoritative check for a manifest"; MCP entry checks need Claude Code v2.1.281+) |
| `claude mcp add <name> -- <launch command>` | Registers a stdio server in Claude Code | SDK `docs/get-started/real-host.md` @ v2.3.0 | Document in README as the manual path |
| `uvx` / `uv run --with` launch line in a host JSON config | `{"command":"uv","args":["run","--with","mcp[cli]","mcp","run","/abs/server.py"]}` pattern for Claude Desktop/Cursor/VS Code | same doc | Manual/dev path only |
| `mcp install` | Writes the above into `claude_desktop_config.json` | v2.3.0 `src/mcp/cli/claude.py` | Skip as a distribution method |
| `fastmcp install claude-desktop|claude-code` | Same idea for FastMCP servers | Context7 `/prefecthq/fastmcp` | Skip |
| MCP Registry (`server.json`, `registryType: "pypi"`, README marker `<!-- mcp-name: io.github.<user>/<server> -->`) | Metadata registry, "currently in preview"; "not intended to be directly consumed by host applications"; needs a public PyPI package | `https://modelcontextprotocol.io/registry/about.md`, `/registry/package-types.md` | Skip for v0.1 (not an installer; requires public publication) |

Host-independent launch contract to keep in the package regardless of route: a console script that starts stdio with no arguments
required beyond configuration, so every route above is "one command" (SDK real-host.md: "connecting to a host is one act: you tell it
**the command that starts your server**").

---

## 9. Concrete snippets

`ringpepcert.mcp_server:mcp`, the tool names and the env-var names below are placeholders for our own design, not facts from any document.

### 9.1 In-process test: list tools and call one tool on an `MCPServer` instance (no process spawned)
Verbatim pattern from `docs/get-started/testing.md` @ v2.3.0 (fixture, `Client(mcp, raise_exceptions=True)`, `@pytest.mark.anyio`,
`client.call_tool("add", {"a": 1, "b": 2})`, `result.structured_content`), `docs_src/client_transports/tutorial004.py`
(`result = await client.list_tools(); [tool.name for tool in result.tools]`), and `docs/protocol-versions.md` (`client.protocol_version`, `mode="legacy"`).
```python
# tests/test_mcp_inprocess.py            [Unverified: not executed]
import pytest
from mcp import Client

from ringpepcert.mcp_server import mcp   # module-level MCPServer instance


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    # in-process, era-neutral: lands on 2026-07-28 against an MCPServer
    async with Client(mcp, raise_exceptions=True) as c:
        yield c


@pytest.mark.anyio
async def test_lists_tools(client: Client):
    assert client.protocol_version == "2026-07-28"
    result = await client.list_tools()
    assert [tool.name for tool in result.tools] == ["validate_case", "analyze_case", "get_report"]


@pytest.mark.anyio
async def test_call_validate_case(client: Client):
    result = await client.call_tool("validate_case", {"manifest": "case.json"})
    assert not result.is_error
    assert result.structured_content["status"] in {"supported", "needs_input", "unsupported", "input_unreadable"}


@pytest.mark.anyio
async def test_same_contract_on_legacy_handshake():
    # legacy: no raise_exceptions (docs: "drop raise_exceptions=True there")
    async with Client(mcp, mode="legacy") as legacy:
        assert legacy.protocol_version == "2025-11-25"
        names = [t.name for t in (await legacy.list_tools()).tools]
        assert names == ["validate_case", "analyze_case", "get_report"]
```
Notes: `mode="legacy"` in-process uses `InMemoryTransport` with real JSON-RPC framing; any other mode uses a direct dispatcher
"no streams, no JSON-RPC framing, no initialize handshake" (`_connect_inproc` in v2.3.0 `client.py`) — so in-process modern tests do
**not** exercise serialization; the subprocess test below does. `[Unverified]` exact string returned by `protocol_version` in legacy mode
for our server (docs example prints `2025-11-25`).

### 9.2 Subprocess stdio test using the SDK client
From `docs/client/transports.md` + `docs_src/client_transports/tutorial004.py` @ v2.3.0
(`Client(StdioServerParameters(command=..., args=[...], env={...}))`), `StdioServerParameters` fields and the env allow-list in
`src/mcp/client/stdio.py`, and `Client` keyword arguments in `src/mcp/client/client.py`.
```python
# tests/test_mcp_stdio.py                [Unverified: not executed]
import sys

import pytest
from mcp import Client, StdioServerParameters


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_stdio_roundtrip(mode: str, tmp_path):
    server = StdioServerParameters(
        command=sys.executable,                      # same interpreter/venv as the test run
        args=["-m", "ringpepcert", "mcp", "--transport", "stdio"],
        env={                                        # child gets only an allow-list + these
            "RINGPEPCERT_INPUT_ROOT": str(tmp_path / "in"),
            "RINGPEPCERT_OUTPUT_ROOT": str(tmp_path / "out"),
        },
        cwd=tmp_path,
    )
    async with Client(server, mode=mode, read_timeout_seconds=120) as client:
        tools = await client.list_tools()
        assert "validate_case" in [tool.name for tool in tools.tools]
        result = await client.call_tool("validate_case", {"manifest": "case.json"})
        assert not result.is_error
```
To capture the child's stderr instead of inheriting it: `Client(stdio_client(server, errlog=log_file))` with `from mcp import stdio_client`
(transports.md). Leaving the `async with` block closes stdin, waits, then kills the process tree (stdio.py docstring).
This is the test that catches stdout pollution (real-host.md: "On stdio, stdout *is* the protocol").

### 9.3 Inspector CLI: call a tool on a stdio server
Rules used (`insp_cli.md`, `insp_configuration.md`): launcher flag `--cli` first; target = positional command; in CLI mode everything
before `--` is the target and everything after is Inspector options; `-e`, `--cwd`, `--protocol-era`, `--method`, `--tool-name`,
`--tool-arg`, `--tool-args-json`, `--format` are Inspector options; default era is `legacy`.
```bash
# List tools; fail (exit 6) on error-severity schema portability problems.   [Unverified: not executed]
npx -y @modelcontextprotocol/inspector@2.18.0 --cli \
  uv run --directory /abs/path/to/project ringpepcert mcp --transport stdio -- \
  -e RINGPEPCERT_INPUT_ROOT=/abs/in -e RINGPEPCERT_OUTPUT_ROOT=/abs/out \
  --method tools/list --strict --format json

# Call one tool on the legacy handshake (the default era); exit 5 if the result has isError: true.
npx -y @modelcontextprotocol/inspector@2.18.0 --cli \
  uv run --directory /abs/path/to/project ringpepcert mcp --transport stdio -- \
  -e RINGPEPCERT_INPUT_ROOT=/abs/in -e RINGPEPCERT_OUTPUT_ROOT=/abs/out \
  --method tools/call --tool-name validate_case --tool-arg manifest=case.json --format json

# Same call pinned to 2026-07-28 (fails loudly if the server is not modern).
npx -y @modelcontextprotocol/inspector@2.18.0 --cli \
  uv run --directory /abs/path/to/project ringpepcert mcp --transport stdio -- \
  -e RINGPEPCERT_INPUT_ROOT=/abs/in -e RINGPEPCERT_OUTPUT_ROOT=/abs/out \
  --protocol-era modern \
  --method tools/call --tool-name get_report --tool-args-json '{"run_id":"<run_id>","top_n":5}' --format json
```
Doc originals these are modelled on:
`mcp-inspector --cli node build/index.js --config /etc/myserver.conf --verbose -- --method tools/list` (configuration page) and
`mcp-inspector --cli <server> --method tools/call --tool-name mytool --tool-arg key=value --tool-arg count=1` (CLI page).
Use `--tool-args-json` for values that would be JSON-coerced (numeric-looking strings) — but note the docs say a string is still
converted to the type the input schema declares.
Web UI for manual checks: `npx @modelcontextprotocol/inspector@2.18.0 -e KEY=value -- uv run ... ringpepcert mcp --transport stdio`
(web/TUI: target goes after `--`; form shown in the v1→v2 migration guide: `npx @modelcontextprotocol/inspector -e KEY=value -- node build/index.js --server-flag`).

### 9.4 MCPB release commands
```bash
npx -y @anthropic-ai/mcpb@2.1.2 validate ./dist/mcpb            # or: validate ./dist/mcpb/manifest.json
npx -y @anthropic-ai/mcpb@2.1.2 pack ./dist/mcpb ./dist/ringpepcert-0.1.0.mcpb
npx -y @anthropic-ai/mcpb@2.1.2 info ./dist/ringpepcert-0.1.0.mcpb
```
(`CLI.md`: `mcpb validate <manifest>|<dir>`, `mcpb pack <directory> [output]`, `mcpb info <mcpb-file>`.)

---

## 10. Recommended dev dependency set (decision summary)

Runtime (shipped): `mcp>=2.3.0,<3` + pydantic (already an `mcp` dependency) — nothing else from this survey.

`[dependency-groups] dev` (Python): `pytest>=9`, `inline-snapshot` (optional), `ruff`; anyio's pytest plugin comes with `mcp`.
Optional: `mcp[cli]` if `mcp dev`/`mcp run` are wanted for ad-hoc work.

Node dev tools (not Python deps; run through `npx -y`, pinned): `@modelcontextprotocol/inspector@2.18.0`, `@anthropic-ai/mcpb@2.1.2`.
Requires Node `^22.23.4 || ^24.22.1 || >=26.12.1` — upgrade the WSL nvm Node (found v24.20.0) first.

Test layers this supports:
1. Core unit tests (no MCP).
2. In-process MCP tests, `Client(mcp)` in `auto` and `legacy` modes (§9.1) — fast, every commit.
3. Subprocess stdio tests, `Client(StdioServerParameters)` in both modes (§9.2) — catches stdout pollution, entry-point and env wiring.
4. Inspector CLI acceptance (§9.3) — independent client implementation; `tools/list --strict` gate; legacy and modern eras.
5. Packaging gates: `mcpb validate`/`pack`, `claude plugin validate`.
6. Manual host tests in Claude Desktop / Claude Code (cannot be automated by any surveyed tool).

---

## 11. Items marked [Unverified]

1. All snippets in §9 are composed from documented pieces and were **not executed** (nothing was installed in this read-only run).
2. `mcp dev` (SDK 2.3.0) compatibility with Inspector 2.18.0 argument parsing — not run.
3. `client.protocol_version` value for `mode="legacy"` against our server (docs example shows `2025-11-25`).
4. `mcpb validate` 2.1.2 behaviour on a `manifest_version: "0.4"` / `server.type: "uv"` manifest — relies on r1.txt, not run here.
5. Whether Inspector `1.0.x` (v1 line) has `--protocol-era` — not checked; only 2.18.0 source was read.
6. Usefulness of `@modelcontextprotocol/conformance` server scenarios against a three-tool application server; scenario list not inspected.
7. `pytest-mcp-server` (mcptest) support for the 2026-07-28 era — not found in the part of its description read.
8. `fastmcp-tasks` maturity/host interoperability (only its existence was confirmed).
9. Future `mcp-use` Python support for `mcp` 2.x — none on PyPI or repo main today.
10. Whether Inspector 2.18.0 actually refuses to run on Node 24.20.0 / 24.3.0 (docs: npm only warns, "fails later, obscurely").
11. On Windows, whether `uv run --directory <path with spaces/Hangul>` passed through `npx ... --cli` survives quoting — not tested.

## 12. Sources opened in this run
- PyPI JSON: `https://pypi.org/pypi/{mcp,mcp-types,mcp-use,fastmcp,fastmcp-slim,pytest-mcp,mcp-testing,pytest-mcp-server,mcp-test-framework,mcp-conformance,inline-snapshot,pytest,pytest-asyncio,pytest-anyio,anyio,dirty-equals,pytest-timeout,pyinstaller,nuitka,uv}/json`
- npm registry: `https://registry.npmjs.org/@modelcontextprotocol%2finspector`, `@anthropic-ai%2fmcpb`, `@modelcontextprotocol%2fconformance`, `mcp-use`, `create-mcp-use-app`, `@modelcontextprotocol%2fsdk`
- Python SDK tag v2.3.0 (`https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/...`): `docs/get-started/testing.md`, `docs/get-started/real-host.md`, `docs/client/transports.md`, `docs/protocol-versions.md`, `docs/run/index.md`, `docs/troubleshooting.md`, `docs/whats-new.md`, `docs_src/testing/tutorial001.py`, `docs_src/client_transports/tutorial001.py`, `tutorial004.py`, `src/mcp/__init__.py`, `src/mcp/client/__init__.py`, `src/mcp/client/client.py`, `src/mcp/client/stdio.py`, `src/mcp/shared/memory.py`, `src/mcp/cli/cli.py`, `src/mcp/cli/claude.py`, `pyproject.toml`, `.github/workflows/conformance.yml`
- Context7: `/modelcontextprotocol/python-sdk` (version 2.3.0), `/prefecthq/fastmcp`, `/mcp-use/mcp-use`
- Inspector: tag 2.18.0 `clients/cli/src/cli.ts`, `clients/cli/README.md`, `docs/v1-to-v2-migration.md`; `https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector.md`; cached `insp_cli.md`, `insp_configuration.md`, `insp_protocol-eras.md`, `insp_mcpdo.md` as local work notes (not published)
- Conformance: `https://raw.githubusercontent.com/modelcontextprotocol/conformance/main/README.md`
- mcp-use: `https://raw.githubusercontent.com/mcp-use/mcp-use/main/libraries/python/{pyproject.toml,README.md}`
- MCP Registry: `https://modelcontextprotocol.io/registry/about.md`, `/registry/package-types.md`; index `https://modelcontextprotocol.io/llms.txt`
- MCPB: cached `fc/CLI.md`, `fc/README.md` (from `github.com/modelcontextprotocol/mcpb`); plugin docs cached `fc/pluginsref.md`, `fc/pluginbuild.md`; `conn_testing.md`
- Local environment checks: `node --version` (Windows), WSL interactive shell `uv --version`, `node -v`, `uv python list --only-installed`
