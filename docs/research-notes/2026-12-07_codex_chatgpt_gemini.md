# P1 — RingpepCert 로컬 stdio MCP 서버를 OpenAI 표면(Codex / ChatGPT)과 Gemini·Antigravity에서 쓰는 방법

확인일: 2026-12-07. 이 문서의 모든 형식·명령·기본값은 이번 실행에서 실제로 연 문서에서 가져왔다. 출처는 각 항목 옆에 적었다. 확인하지 못한 것은 `[검증 필요]`로 표시했다. 문서 산문은 의역했고, JSON/TOML은 출처의 형식을 RingpepCert 값으로 바꿔 쓴 템플릿이다.

전제: 서버 실행 명령은 Python 콘솔 스크립트 `ringpepcert mcp --transport stdio` 이고 uv로 띄운다.

참고: `developers.openai.com/codex/mcp` 는 `learn.chatgpt.com/docs/extend/mcp` 로 리다이렉트된다(이번 실행에서 관찰). Codex 사용자 문서는 learn.chatgpt.com, 플러그인 개발 문서는 developers.openai.com/plugins 에 있다.

---

## 0. 표면별 결론 (한 줄씩)

| 표면 | 로컬 stdio 서버 | 근거 |
|---|---|---|
| Codex CLI (Linux/WSL/Windows) | **지금 됨.** `~/.codex/config.toml` 의 `[mcp_servers.<name>]` 또는 `codex mcp add` | https://learn.chatgpt.com/docs/extend/mcp |
| Codex IDE 확장 | **지금 됨.** CLI와 같은 config.toml 공유. 단 **플러그인은 지원 안 함**(MCP 서버·독립 스킬만) | https://learn.chatgpt.com/docs/extend/mcp , https://learn.chatgpt.com/docs/plugins.md |
| ChatGPT 데스크톱 앱의 Codex(로컬 스레드) | **지금 됨.** Settings → MCP servers → Add server → STDIO, 또는 같은 config.toml. 플러그인(로컬 marketplace)도 됨 | https://learn.chatgpt.com/docs/extend/mcp , https://developers.openai.com/plugins/build/plugins |
| ChatGPT 데스크톱 앱의 Work(로컬 실행) | 로컬 stdio 플러그인은 "로컬에서 도는 스레드"에서만 멘션 가능하다고 문서화. 개인 요금제에서 로컬 Work 가용 여부는 "요금제·워크스페이스에 따라"로만 적혀 있음 → **Codex 스레드를 기본 경로로 삼고 Work 로컬은 `[검증 필요]`** | https://developers.openai.com/plugins/deploy/desktop-only.md , https://help.openai.com/en/articles/20001275 |
| ChatGPT 웹·모바일 (Chat / Work Cloud) | **로컬 stdio 직접 연결 불가.** 원격 MCP(SSE/Streamable HTTP, 공개 HTTPS) 또는 Secure MCP Tunnel 필요. 웹은 로컬 Codex 설정 파일을 읽지 않음 | https://learn.chatgpt.com/docs/extend/mcp , https://help.openai.com/en/articles/12584461 |
| 공개 Plugins Directory 등재 | 로컬 MCP 플러그인은 "Desktop only" 로 분류, **제출은 승인된 파트너만**. `.mcpb` 는 포털이 받지 않음 | https://developers.openai.com/plugins/deploy/desktop-only.md , https://developers.openai.com/plugins/guides/submit-claude-plugin.md |
| 워크스페이스(Business/Enterprise) GitHub marketplace 가져오기 | 로컬 stdio MCP 플러그인이 거부된다는 미해결 이슈가 있음(2026-07, 10월에도 재현 보고) | https://github.com/openai/codex/issues/34800 |
| Gemini CLI | 됨. `~/.gemini/settings.json` 의 `mcpServers` | https://geminicli.com/docs/tools/mcp-server/ |
| Google Antigravity (App/IDE/CLI) | 됨. `~/.gemini/config/mcp_config.json` 의 `mcpServers` | https://antigravity.google/docs/mcp |

요금제: Codex(CLI·IDE·데스크톱 Codex 모드)는 Free·Go 포함 모든 ChatGPT 요금제에 들어 있고 사용량 한도만 다르다. Codex Cloud는 Free·Go 제외. (https://help.openai.com/en/articles/11369540) → 월 2만9천원대 개인 요금제 사용자에게 **확실한 경로는 "Codex CLI 또는 ChatGPT 데스크톱 앱의 Codex 스레드 + 로컬 stdio"** 다.

---

## 1. Codex CLI / IDE / 데스크톱 앱: config.toml 과 `codex mcp add`

### 1.1 설정 파일 위치

- 사용자 설정: `~/.codex/config.toml`. 프로젝트 범위: `<repo>/.codex/config.toml` (신뢰한 프로젝트에서만 로드). (https://learn.chatgpt.com/docs/config-file/config-basic.md)
- 우선순위(높은 것부터): CLI 플래그·`--config` → 프로젝트 `.codex/config.toml` → 프로필 파일 → 사용자 `~/.codex/config.toml` → 클라우드 관리 기본값 → 시스템 `/etc/codex/config.toml`(Unix) → 내장 기본값. (같은 문서)
- Codex 홈은 `CODEX_HOME` 환경변수로 바꿀 수 있다(기본 `~/.codex`). (https://learn.chatgpt.com/docs/agent-configuration/agents-md.md)
- **Windows 데스크톱 앱**은 네이티브 Windows Codex와 같은 홈 `%USERPROFILE%\.codex` 를 쓴다. **WSL 안의 Codex CLI**는 리눅스 홈(`~/.codex`)을 쓰므로 설정·인증·세션이 자동 공유되지 않는다. 공유하려면 두 폴더를 동기화하거나 WSL에서 `export CODEX_HOME=/mnt/c/Users/<windows-user>/.codex` 를 설정한다. (https://learn.chatgpt.com/docs/windows/windows-app.md)
- Windows 데스크톱 앱의 에이전트는 기본이 Windows 네이티브(PowerShell)다. Settings에서 에이전트를 WSL로 바꾸고 앱을 재시작하면 에이전트가 WSL2에서 돈다. (같은 문서)
- 데스크톱 앱·CLI·IDE 확장은 같은 Codex 호스트의 MCP 설정을 공유한다. 한 번 설정하면 세 클라이언트에서 같이 쓴다. (https://learn.chatgpt.com/docs/extend/mcp)
- `[검증 필요]` 데스크톱 앱 에이전트를 WSL 모드로 돌릴 때 MCP 서버 설정을 `%USERPROFILE%\.codex\config.toml` 에서 읽는지 WSL `~/.codex/config.toml` 에서 읽는지는 문서에 없다. 실제 기기에서 `/mcp` 로 확인해야 한다.

### 1.2 `[mcp_servers.<name>]` 키 (stdio 관련)

출처: https://learn.chatgpt.com/docs/extend/mcp , https://learn.chatgpt.com/docs/config-file/config-reference.md

| 키 | 타입 | 뜻 / 기본값 |
|---|---|---|
| `command` (필수) | string | 서버를 띄우는 실행 파일 |
| `args` | array<string> | 인자 |
| `env` | map<string,string> | 서버 프로세스에 넣을 환경변수 |
| `env_vars` | array<string \| {name, source}> | 부모 환경에서 추가로 통과시킬 변수 이름. 문자열은 `source="local"` |
| `cwd` | string | 서버 프로세스 작업 디렉터리 |
| `startup_timeout_sec` | number | 서버 시작 제한. **기본 10초**. 별칭 `startup_timeout_ms` |
| `tool_timeout_sec` | number | 도구 호출 1회 제한. **기본 60초** |
| `enabled` | bool | false면 삭제 없이 끔 |
| `required` | bool | true면 서버 준비 실패 시 시작 실패 |
| `startup_readiness` | `connection`(기본) \| `catalog` | catalog면 캐시된 도구 목록으로 준비 완료 처리 |
| `enabled_tools` / `disabled_tools` | array<string> | 허용 / 차단 목록(차단이 나중 적용) |
| `default_tools_approval_mode` | `auto` \| `prompt` \| `writes` \| `approve` | 서버 도구 기본 승인 방식. `writes` 는 read-only로 표시되지 않은 도구에서만 묻는다 |
| `tools.<tool>.approval_mode` | 위와 같음 | 도구별 재정의 |
| `tools.<tool>.output_token_limit` | 양의 정수 | 도구 출력 토큰 예산 |
| `supports_parallel_tool_calls` | bool | 기본 false |
| `tool_input_schema_max_bytes` | 양의 정수 | 입력 스키마가 이 크기를 넘으면 압축. 기본 5,000바이트 |
| `environment_id` | string | 기본 `local` |

전역 관련 키: `mcp_optional_startup_grace_ms`(기본 1000ms, 0이면 서버별 `startup_timeout_sec` 만큼 기다림), `features.mcp_lazy_stdio_startup`(기본 true: 도구 목록이 캐시돼 있으면 첫 도구 호출 때 stdio 서버를 띄움).

환경 상속: Codex는 stdio 자식 프로세스 환경을 "기본 변수 집합 + `env_vars` 로 허용한 이름 + `env` 값"으로 **새로 구성**한다(부모 환경 전체 상속이 아님). 기본 집합에는 PATH·HOME 류가 들어 있다고 소스 설명에 나온다. (Context7 `/openai/codex`: `codex-rs/rmcp-client/src/utils.rs` `create_env_for_mcp_server`, `codex-rs/rmcp-client/src/http_headers.rs` 설명)
- `[검증 필요]` 기본 변수 집합의 정확한 목록(플랫폼별)은 이번에 직접 보지 못했다. `UV_*`, `HTTPS_PROXY`, `XDG_*` 같은 변수가 필요하면 `env_vars` 에 이름을 적는 쪽이 안전하다.

실행 파일 해석: Unix에서는 `command` 문자열을 그대로 OS에 넘기고(PATH·shebang은 OS가 처리), Windows에서는 PATH에서 스크립트 확장자를 찾아 해석한다. `~` 나 환경변수 치환은 하지 않는다. (Context7 `/openai/codex`: `codex-rs/rmcp-client/src/program_resolver.rs`) → `command` 에 `~/.local/bin/uv` 를 쓰면 안 된다. 절대 경로 또는 PATH에 있는 이름을 쓴다.

서버 instructions: Codex는 초기화 때 서버가 돌려준 MCP `instructions` 를 서버 전체 지침으로 쓴다. 앞 512자가 자립적으로 읽히게 쓰라고 문서가 권한다. (https://learn.chatgpt.com/docs/extend/mcp)

### 1.3 템플릿 A — 개발 체크아웃을 uv로 실행 (`~/.codex/config.toml`, WSL/Linux)

```toml
# ~/.codex/config.toml  (WSL 안의 Codex CLI / IDE 확장용)
[mcp_servers.ringpepcert]
command = "uv"                       # PATH에 없으면 절대 경로: "/home/<linux-user>/.local/bin/uv"
args = [
  "run",
  "--project", "<프로젝트 루트의 절대 경로>",   # 프로젝트 루트(절대 경로)
  "ringpepcert", "mcp", "--transport", "stdio",
]
cwd = "<프로젝트 루트의 절대 경로>"
startup_timeout_sec = 120            # 기본 10초. uv가 처음 환경을 만들 때 넘길 수 있어 늘림
tool_timeout_sec = 300               # 기본 60초
enabled = true
default_tools_approval_mode = "writes"   # read-only로 표시 안 된 도구만 승인 요청
# env_vars = ["UV_CACHE_DIR"]        # 부모 환경에서 넘겨야 할 변수가 있으면 이름만 적는다

# [mcp_servers.ringpepcert.env]
# KEY = "VALUE"                      # 서버에 고정으로 줄 환경변수
```

- `uv run` 의 `--project`(프로젝트 루트만 바꿈)와 `--directory`(해당 디렉터리로 이동 후 실행)는 uv CLI 레퍼런스에 있다. (Context7 `/websites/astral_sh_uv` → https://docs.astral.sh/uv/reference/cli/)
- `[검증 필요]` `uv run --project <dir> ringpepcert …` 가 해당 프로젝트 환경의 콘솔 스크립트를 실행하는지는 한 번 실제 실행으로 확인한다(문서에서 이 조합의 예제는 보지 못함). 동작이 다르면 `uv run --directory <dir> ringpepcert …` 로 바꾼다.
- stdout에는 JSON-RPC 외에 아무것도 쓰면 안 된다(로그는 stderr). Codex 소스 주석도 stdout을 깨끗한 프로토콜 스트림으로 유지한다고 적는다. (Context7 `/openai/codex`: `stdio_server_launcher.rs`)

### 1.4 템플릿 B — 설치된 패키지를 uvx로 실행 (최종 사용자용)

```toml
[mcp_servers.ringpepcert]
command = "uvx"
args = ["--from", "ringpepcert==0.1.0", "ringpepcert", "mcp", "--transport", "stdio"]
startup_timeout_sec = 120
tool_timeout_sec = 300
```

- `uvx` 는 `uv tool run` 의 별칭이고, 명령 이름과 패키지 이름이 다르거나 버전 지정이 복잡하면 `--from` 을 쓴다. 이미 `uv tool install` 로 설치돼 있으면 그 설치본을 쓴다. (https://docs.astral.sh/uv/reference/cli/ , https://docs.astral.sh/uv/guides/tools/)
- `[검증 필요]` `--from` 에 로컬 wheel 경로나 Git URL을 주는 형태는 이번에 문서로 확인하지 못했다. PyPI 미게시 상태라면 `uv tool install <wheel>` 후 `command = "ringpepcert"` (절대 경로 권장)로 두는 방법을 실기기에서 확인한다.

### 1.5 `codex mcp add`

```bash
# 문법: codex mcp add [OPTIONS] <NAME> (--url <URL> | -- <COMMAND>...)
codex mcp add ringpepcert -- uvx --from ringpepcert==0.1.0 ringpepcert mcp --transport stdio

# 환경변수 포함(반복 가능, stdio 전용)
codex mcp add ringpepcert --env KEY=VALUE -- uv run --project /abs/path/RingpepCert ringpepcert mcp --transport stdio

codex mcp list            # 설정된 서버 목록 (--json 가능)
codex mcp get ringpepcert # 한 서버 설정 (--json 가능)
codex mcp remove ringpepcert
```

- 이 명령은 `~/.codex/config.toml` 의 서버 항목을 관리한다. TUI 안에서는 `/mcp` 로 활성 서버를 본다. (https://learn.chatgpt.com/docs/developer-commands?surface=cli , https://learn.chatgpt.com/docs/extend/mcp ; 문법은 Context7 `/openai/codex` `codex-rs/cli/src/mcp_cmd.rs`)
- 문서화된 `add` 옵션은 `--env`, `--url`, `--bearer-token-env-var`, `--oauth-client-id`, `--oauth-client-secret`, `--oauth-resource` 뿐이다. **cwd·타임아웃 플래그는 없다** → `add` 후 config.toml을 직접 열어 `startup_timeout_sec` / `tool_timeout_sec` / `cwd` 를 추가한다.
- 설치: Linux/macOS `curl -fsSL https://chatgpt.com/codex/install.sh | sh`, Windows PowerShell `irm https://chatgpt.com/codex/install.ps1 | iex`, 또는 `npm install -g @openai/codex`. (https://learn.chatgpt.com/docs/codex/cli.md)
- Linux/WSL2 샌드박스는 `bubblewrap` 이 필요하다(`sudo apt install bubblewrap`). WSL1은 지원하지 않는다. (https://learn.chatgpt.com/docs/sandboxing.md , https://learn.chatgpt.com/docs/windows/wsl.md)

### 1.6 GUI로 추가 (데스크톱 앱 / IDE 확장)

- 데스크톱 앱: Settings → **MCP servers** → **Add server** → 이름 입력 → **STDIO** 선택 → 명령 입력 → 저장 → **Restart**. 작성창에서 `/mcp` 로 연결 확인.
- IDE 확장: 톱니 메뉴 → **MCP servers** → **Add server** → STDIO → 저장 → **Restart extension**. `config.toml` 은 톱니 → Codex Settings → Open config.toml.
- (https://learn.chatgpt.com/docs/extend/mcp , https://learn.chatgpt.com/docs/config-file/config-basic.md)

### 1.7 Windows 네이티브 에이전트에서 WSL 안의 서버를 띄우는 경우

문서에 예제가 없다. 아래는 제안이고 전부 `[검증 필요]` 다.

```toml
# %USERPROFILE%\.codex\config.toml  — 미검증 제안
[mcp_servers.ringpepcert]
command = "wsl.exe"
args = ["-d", "<distro>", "-u", "<linux-user>", "--",
        "/home/<linux-user>/.local/bin/uv", "run", "--project", "<프로젝트 루트의 절대 경로>",
        "ringpepcert", "mcp", "--transport", "stdio"]
startup_timeout_sec = 120
tool_timeout_sec = 300
```

이 구성에서는 모델이 넘기는 파일 경로가 Windows 형식(`<드라이브>:\...`)일 수 있어 서버가 `/mnt/<드라이브>/...` 로 바꿔 읽어야 한다. 더 단순한 선택지는 (a) Windows에 uv를 설치해 네이티브로 서버를 띄우거나(배포 의존성이 gemmi·numpy·scipy·pydantic·mcp 뿐이면 가능성이 높음, wheel 가용성은 `[검증 필요]`), (b) 앱 에이전트를 WSL로 전환하는 것이다.

### 1.8 샌드박스와 파일 접근

- Codex 샌드박스는 에이전트가 띄운 명령에 적용된다고 문서화돼 있다. MCP 서버 프로세스에 대한 서술은 샌드박스 문서에 없다. (https://learn.chatgpt.com/docs/sandboxing.md)
- 소스 발췌상 executor 경유로 띄우는 MCP 서버는 `sandbox: None` 으로 시작한다. (Context7 `/openai/codex`: `stdio_server_launcher.rs`)
- `[검증 필요]` 로컬 경로에서 띄운 stdio MCP 서버가 플랫폼 샌드박스 밖에서 사용자 권한으로 도는지(=사용자 디스크의 임의 mmCIF 폴더를 읽을 수 있는지)는 실기기에서 프로젝트 폴더 밖 경로로 한 번 호출해 확인한다.

---

## 2. Codex / ChatGPT 플러그인

플러그인은 존재하고 문서화돼 있다. ChatGPT와 Codex가 하나의 공개 디렉터리를 공유한다. 플러그인은 스킬, MCP 서버, 브라우저 확장, 훅을 담을 수 있다. (https://learn.chatgpt.com/docs/plugins.md)

지원 표면: Chat·Work(웹/데스크톱/모바일), 데스크톱 앱의 Codex, Codex CLI(`/plugins` 브라우저). **IDE 확장은 플러그인 미지원.** "Desktop only" 플러그인은 데스크톱 앱에서만 설치·사용된다. (같은 문서)

### 2.1 두 가지 패키지 형식

출처: https://developers.openai.com/plugins/build/plugins , https://developers.openai.com/plugins/deploy/submission.md , https://agent-plugins.org

| | 포터블 Agent Plugins 형식 (새 패키지 권장) | Codex 호환 형식 (기존, 계속 지원) |
|---|---|---|
| 매니페스트 | 플러그인 루트 `plugin.json` (`$schema` 필수, `name` 필수) | `.codex-plugin/plugin.json` (`name`, `version`, `description`, `author.name`, `interface` 필수) |
| 스킬 선언 | 루트 `skills/` 자동 발견. 매니페스트에 `skills` 필드 불필요 | `"skills": "./skills/"` |
| MCP 선언 | 루트 `mcp.json` 자동 발견. `$schema` 필수, 서버마다 `type` 필수 | `"mcpServers": "./.mcp.json"`, `.mcp.json` 은 스키마 없이 `mcpServers` 만 |
| OpenAI 전용 설정 | 루트 `plugin.json` 의 `extensions.com.openai` | 매니페스트 루트(`interface`, `apps`, `hooks` 등) |
| `@plugin-creator` 가 만드는 것 | — | 이 형식(`.codex-plugin/plugin.json`, `.mcp.json`, `.app.json`, `skills/`, `hooks/`, `scripts/`, `assets/`) |

규칙:
- 포터블 루트 매니페스트가 인식되면 스킬은 항상 `skills/`, MCP는 항상 `mcp.json` 에서 찾는다. 호환 오버레이의 `skills`/`mcpServers` 선언은 이를 대체·추가하지 못한다. 그 선언은 포터블 루트 매니페스트가 없는 패키지에만 적용된다. (submission.md "Manifest fields")
- 루트 `plugin.json` 에 `extensions.com.openai` 객체가 있으면 `.codex-plugin/plugin.json` 오버레이 전체를 대신한다(병합 안 함). 없으면 오버레이가 OpenAI 전용 설정을 공급한다. (build/plugins "Add OpenAI-specific metadata")
- `.mcp.json` 을 `mcp.json` 으로 이름만 바꾸면 안 된다. 포터블 형식은 서버마다 transport `type` 을 선언한다. (build/plugins)
- 플러그인 이름: 1–64자, 소문자·숫자·하이픈·마침표, 영숫자로 시작·끝, `--`·`..` 금지. 제출용은 소문자·숫자·단일 하이픈 권장. (https://agent-plugins.org/plugin-authors/manifest , submission.md)
- Agent Plugins 1.0.0 호환 클라이언트 목록에 ChatGPT & Codex(Agent Skills, MCP stdio·Streamable HTTP), Google Antigravity, VS Code, Cursor, GitHub Copilot 등이 올라 있다. (https://agent-plugins.org/compatible-clients)

### 2.2 포터블 `mcp.json` 의 stdio 규칙

출처: https://agent-plugins.org/schemas/1.0.0/mcp.schema.json , https://agent-plugins.org/plugin-authors/mcp-servers , https://developers.openai.com/plugins/deploy/desktop-only.md

- stdio 서버 객체: `type: "stdio"`(필수), `command`(필수), `args`, `env`, `cwd`. **스키마가 닫혀 있어 다른 키(타임아웃 등)는 허용되지 않는다.**
- `command` 는 셸 명령이 아닌 실행 파일 토큰 하나다. PATH에서 찾는 이름이거나 `./` 로 시작하는 플러그인 상대 경로다. **`command` 에는 placeholder 치환이 적용되지 않는다.**
- `${PLUGIN_ROOT}`(설치된 플러그인 루트 절대 경로)와 `${PLUGIN_DATA}`(업데이트에도 남는 쓰기 가능 데이터 폴더)는 `args`, `env` 값, `cwd` 에서 치환된다. 두 이름은 자식 프로세스 환경변수로도 주어지며 `env` 에서 재정의할 수 없다.
- `cwd` 생략 시 플러그인 루트. 명시하면 `./…`, `${PLUGIN_ROOT}…`, `${PLUGIN_DATA}…` 중 하나여야 하고 그 안에 머물러야 한다.
- Codex 구현도 같다: `./` 명령은 플러그인 루트 기준으로 해석, `args`·`env` 값 치환, `cwd` 기본 `${PLUGIN_ROOT}`. (Context7 `/openai/codex`: `codex-rs/codex-mcp/src/agent_plugin_config.rs`)
- 참고: OpenAI 문서는 HTTP 서버 항목 안에 `extensions["com.openai"].auth` 를 두는 예를 보이지만, 공개된 mcp 스키마의 서버 객체에는 `extensions` 가 없다(문서와 스키마 불일치). stdio·무인증인 RingpepCert에는 해당 없음.

### 2.3 설치되면 어디서 실행되나

- 데스크톱 앱은 marketplace에서 플러그인을 `~/.codex/plugins/cache/$MARKETPLACE_NAME/$PLUGIN_NAME/$VERSION/` 에 설치한다. 로컬 플러그인은 `$VERSION` 이 `local` 이고, **marketplace가 가리키는 원본이 아니라 이 캐시 사본을 로드**한다. 플러그인을 고치면 원본을 갱신하고 앱을 재시작한다. (build/plugins "How local marketplaces work")
- 따라서 `${PLUGIN_ROOT}` 는 캐시 경로다. 서버 코드를 플러그인 폴더 안에 넣거나(사본에 포함됨), PyPI 등에서 `uvx` 로 받아 오게 해야 한다. 프로젝트 체크아웃의 상대 경로에 의존하면 안 된다.
- 설치 후 사용자가 조정할 수 있는 플러그인 MCP 설정은 `plugins.<plugin>.mcp_servers.<server>` 아래 `enabled`, `default_tools_approval_mode`, `enabled_tools`, `disabled_tools`, `tools.<tool>.approval_mode` 다. 전송 명령은 플러그인이 정한다. (https://learn.chatgpt.com/docs/extend/mcp "Plugin-provided MCP servers", config-reference)
- **플러그인 번들 MCP 서버의 타임아웃을 바꾸는 문서화된 키가 없다.** 기본값(시작 10초, 도구 60초)이 적용된다고 보고 설계한다: 서버 시작을 빠르게(환경 사전 설치, import 지연), 도구 1회 호출을 60초 안에 끝낸다. `[검증 필요]` 호환 형식 `.mcp.json` 항목에 `startup_timeout_sec`/`tool_timeout_sec` 를 넣으면 먹는지.

### 2.4 템플릿 — 플러그인 폴더 전체 (포터블 형식 + 로컬 marketplace)

```
ringpepcert-marketplace/                 ← marketplace 루트 (GitHub 저장소 루트 또는 ZIP을 푼 폴더)
├── .agents/
│   └── plugins/
│       └── marketplace.json
└── plugins/
    └── ringpepcert/                     ← 플러그인 루트
        ├── plugin.json
        ├── mcp.json
        ├── skills/
        │   └── ringpepcert-certify/
        │       └── SKILL.md
        └── assets/
            └── icon.png                 (선택)
```

`ringpepcert-marketplace/.agents/plugins/marketplace.json`

```json
{
  "name": "ringpepcert-local",
  "interface": {
    "displayName": "RingpepCert"
  },
  "plugins": [
    {
      "name": "ringpepcert",
      "source": {
        "source": "local",
        "path": "./plugins/ringpepcert"
      },
      "policy": {
        "installation": "AVAILABLE",
        "authentication": "ON_INSTALL"
      },
      "category": "Productivity"
    }
  ]
}
```

- `source.path` 는 marketplace 루트 기준(`.agents/plugins/` 기준 아님), `./` 로 시작, 루트 안에 있어야 한다. 항목마다 `policy.installation`, `policy.authentication`, `category` 를 항상 넣는다. `policy.installation` 값: `AVAILABLE`, `INSTALLED_BY_DEFAULT`, `NOT_AVAILABLE`. 로컬 항목의 `source` 는 `"./plugins/ringpepcert"` 같은 문자열도 된다. (build/plugins "Marketplace metadata")
- 데스크톱 앱이 읽는 marketplace 파일: `$REPO_ROOT/.agents/plugins/marketplace.json`, 레거시 호환 `$REPO_ROOT/.claude-plugin/marketplace.json`, 개인용 `~/.agents/plugins/marketplace.json`. (같은 문서)
- `[검증 필요]` `category` 허용 값 목록(문서 예시에는 `Productivity`, `Developer Tools` 만 보임). 이슈 #34800 에 나오는 `policy.products: ["CODEX"]` 는 공식 문서에서 확인하지 못했다.

`plugins/ringpepcert/plugin.json`

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
  "name": "ringpepcert",
  "version": "0.1.0",
  "description": "Score peptide-receptor residue contacts from five predicted cyclic-peptide complex poses (mmCIF) with a local RingpepCert MCP server.",
  "author": {
    "name": "RingpepCert developers"
  },
  "keywords": ["cyclic-peptide", "structure-prediction", "mmcif", "contacts"],
  "extensions": {
    "com.openai": {
      "interface": {
        "displayName": "RingpepCert",
        "shortDescription": "Contact probabilities for cyclic peptide poses",
        "longDescription": "Reads five predicted mmCIF poses of a cyclic peptide-receptor complex from a local folder and returns, per peptide-residue and receptor-residue pair, a probability that the contact is also seen experimentally. Runs entirely on this computer.",
        "developerName": "RingpepCert developers",
        "category": "Productivity",
        "capabilities": ["Read"],
        "defaultPrompt": [
          "Use RingpepCert to score the five poses in a folder I name."
        ]
      }
    }
  }
}
```

- 포터블 최상위 필드는 `$schema`, `name`, `version`, `description`, `author`, `homepage`, `repository`, `license`, `keywords`, `extensions` 로 제한된다. `interface` 필드 이름(`displayName`, `shortDescription`, `longDescription`, `developerName`, `category`, `capabilities`, `defaultPrompt`, `websiteURL`, `privacyPolicyURL`, `termsOfServiceURL`, `brandColor`, `composerIcon`, `logo`)은 build/plugins 예제에서 가져왔다. 로컬 설치에서 `interface` 는 포터블 패키지에 선택 사항이다. (https://agent-plugins.org/plugin-authors/manifest , build/plugins, submission.md)
- `license`, `homepage`, `repository` 는 값이 정해지면 추가한다.

`plugins/ringpepcert/mcp.json` — 변형 1: 패키지를 uvx로 받아 실행

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
  "mcpServers": {
    "ringpepcert": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "ringpepcert==0.1.0", "ringpepcert", "mcp", "--transport", "stdio"]
    }
  }
}
```

변형 2: 플러그인 폴더에 서버 소스를 넣어 실행 (`plugins/ringpepcert/server/` 에 `pyproject.toml` 과 패키지)

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
  "mcpServers": {
    "ringpepcert": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--project", "${PLUGIN_ROOT}/server", "ringpepcert", "mcp", "--transport", "stdio"],
      "cwd": "${PLUGIN_ROOT}"
    }
  }
}
```

- 변형 2의 형태는 desktop-only 문서의 Node 예(`"command": "node"`, `"args": ["${PLUGIN_ROOT}/server/dist/index.js"]`, `"cwd": "${PLUGIN_ROOT}"`)와 같은 구조다. 서버와 의존성을 패키지에 포함하라고 그 문서가 요구한다(공개 제출 기준).
- `[검증 필요]` 변형 2에서 uv가 `.venv` 를 `${PLUGIN_ROOT}/server` (캐시 폴더) 안에 만든다. 그 폴더가 쓰기 가능한지, 플러그인 갱신 때 지워지는지 확인한다. 가상환경을 `${PLUGIN_DATA}` 로 보내려면 `"env": {"UV_PROJECT_ENVIRONMENT": "${PLUGIN_DATA}/venv"}` 를 쓸 수 있을 것으로 보이나 이 uv 변수는 이번에 문서로 확인하지 못했다.
- `[검증 필요]` 변형 1·2 모두 첫 실행에서 의존성 설치가 10초 시작 제한을 넘길 수 있다. 설치 안내에 "먼저 터미널에서 같은 명령을 한 번 실행해 캐시를 채운다"는 단계를 넣거나, 온보딩 스킬(`extensions.com.openai.onboardingSkill`)로 사전 설치를 안내한다.
- 데스크톱 앱(GUI)에서 띄운 프로세스의 PATH에 `uv`/`uvx` 가 있는지는 `[검증 필요]`. 포터블 형식에서는 `command` 에 절대 경로나 placeholder를 쓸 수 없으므로(이름 또는 `./` 경로만), uv가 PATH에 있어야 한다.

`plugins/ringpepcert/skills/ringpepcert-certify/SKILL.md`

```md
---
name: ringpepcert-certify
description: Score residue-residue contacts for a cyclic peptide-receptor complex from five predicted mmCIF poses using the RingpepCert MCP tools. Use when the user names a folder of Protenix poses and asks which contacts are likely real. Do not use for structure prediction itself.
---

Use this skill when the user wants contact probabilities for predicted cyclic peptide poses.

1. Ask for the absolute path of the folder that holds the five pose mmCIF files if the user did not give one.
2. Call the RingpepCert MCP tool that lists or validates the input folder. Report any missing or unreadable pose before scoring.
3. Call the RingpepCert scoring tool once with that folder. Do not read or parse the mmCIF files yourself.
4. Report the pairs the tool returns, with the probability and any flags the tool attached. Keep the tool's labels and warnings verbatim.
5. If the tool reports that it is running with an example model bundle, say so in the first line of the answer.

Do not invent probabilities, residue numbers, or thresholds that the tool did not return.
```

- `SKILL.md` 는 YAML 머리말에 `name` 과 `description` 이 필수다. description이 암묵적 호출을 결정한다. 폴더는 `skills/<skill-name>/SKILL.md`. 선택 폴더: `scripts/`, `references/`, `assets/`, `agents/openai.yaml`. (https://developers.openai.com/plugins/build/skills.md , https://learn.chatgpt.com/docs/build-skills.md)
- 도구 이름은 실제 서버가 내놓는 이름으로 바꿔 적는다(이 템플릿은 이름을 일부러 비워 둠).
- `[검증 필요]` 스킬 `name` 의 문자 제약(agentskills.io 명세)은 이번에 열지 않았다. 소문자·하이픈으로 두면 안전하다.
- 독립 스킬의 MCP 의존성은 `agents/openai.yaml` 의 `dependencies.tools` 로 선언하는데 문서 예는 `transport: "streamable_http"` + `url` 뿐이다. stdio 의존성 표기는 `[검증 필요]`. 플러그인이 `mcp.json` 으로 서버를 같이 싣는 경우에는 필요 없다.

### 2.5 템플릿 — Codex 호환 형식(루트 `plugin.json` 없이 쓰는 경우)

`plugins/ringpepcert/.codex-plugin/plugin.json`

```json
{
  "name": "ringpepcert",
  "version": "0.1.0",
  "description": "Score peptide-receptor residue contacts from five predicted cyclic-peptide complex poses (mmCIF) with a local RingpepCert MCP server.",
  "author": {
    "name": "RingpepCert developers"
  },
  "skills": "./skills/",
  "mcpServers": "./.mcp.json",
  "interface": {
    "displayName": "RingpepCert",
    "shortDescription": "Contact probabilities for cyclic peptide poses",
    "longDescription": "Reads five predicted mmCIF poses from a local folder and returns per-pair contact probabilities. Runs entirely on this computer.",
    "developerName": "RingpepCert developers",
    "category": "Productivity",
    "capabilities": ["Read"]
  }
}
```

`plugins/ringpepcert/.mcp.json`

```json
{
  "mcpServers": {
    "ringpepcert": {
      "command": "uvx",
      "args": ["--from", "ringpepcert==0.1.0", "ringpepcert", "mcp", "--transport", "stdio"]
    }
  }
}
```

- 호환 매니페스트의 필수/선택 필드와 `"mcpServers": "./.mcp.json"` 은 submission.md 의 "Codex format" 과 "Manifest fields" 에서 가져왔다. 공식 문서의 `.mcp.json` 예는 HTTP(`url`)뿐이고, stdio 모양(`command`/`args`/`cwd`)은 이슈 #34800 의 예와 Codex 설정 구조체(`command`, `args`, `env`, `env_vars`, `cwd`)에서 확인했다. 호환 형식에서 상대 `cwd` 는 플러그인 루트에 붙여 해석한다. (https://github.com/openai/codex/issues/34800 ; Context7 `/openai/codex`: `codex-rs/config/src/mcp_types.rs`, `codex-rs/codex-mcp/src/plugin_config.rs`)
- 포터블 형식과 호환 형식을 한 폴더에 같이 둘 수 있다. 그때 OpenAI 쪽은 루트 `plugin.json` + `mcp.json` 을 쓰고 `.mcp.json` 선언은 무시한다(2.1 규칙).
- `[검증 필요]` 포터블 루트 `plugin.json` 을 지원하기 시작한 Codex/데스크톱 앱 최소 버전. 구버전 호환이 필요하면 두 형식을 같이 싣는다.

### 2.6 사용자가 로컬 폴더·ZIP에서 설치하는 방법

문서화된 경로는 "marketplace 등록 → 플러그인 설치" 다. 개인 사용자가 ZIP 파일을 앱에 직접 끌어다 설치하는 경로는 문서에 없다. ZIP 업로드는 (a) 워크스페이스 관리자의 Admin console(Plugins → Add → Upload plugin), (b) 공개 제출 포털(platform.openai.com/plugins)에만 나온다. (https://help.openai.com/en/articles/20001256 , submission.md)

GitHub ZIP을 받은 개인 사용자 절차:

1. ZIP을 푼다. 푼 폴더가 marketplace 루트다(안에 `.agents/plugins/marketplace.json` 과 `plugins/ringpepcert/`).
2. marketplace 등록 — 셋 중 하나:
   - CLI: `codex plugin marketplace add /abs/path/ringpepcert-marketplace` (로컬 marketplace 루트 디렉터리를 받는다고 문서화). 확인: `codex plugin marketplace list`.
   - 설정 파일: `~/.codex/config.toml` 에
     ```toml
     [marketplaces.ringpepcert-local]
     source_type = "local"
     source = "/abs/path/ringpepcert-marketplace"   # 로컬은 절대 경로. 그 안에 .agents/plugins/marketplace.json
     ```
   - 개인 marketplace: 플러그인 폴더를 `~/.codex/plugins/ringpepcert` 로 복사하고 `~/.agents/plugins/marketplace.json` 의 `plugins[]` 에 항목 추가(`source.path` 는 marketplace 루트 기준).
3. 설치:
   - 데스크톱 앱: 앱 재시작 → **Plugins** → marketplace 선택 → 플러그인 열기 → 설치(+). 새 Codex(로컬) 스레드에서 `@RingpepCert` 또는 작업을 그대로 요청.
   - CLI: `codex plugin add ringpepcert@ringpepcert-local` 또는 TUI에서 `/plugins`. **새 세션을 시작해야** 번들 스킬·도구가 보인다.
4. 프로젝트별 on/off(선택): 그 저장소의 `.codex/config.toml` 에
   ```toml
   [plugins."ringpepcert@ringpepcert-local"]
   enabled = true

   [plugins."ringpepcert@ringpepcert-local".mcp_servers.ringpepcert]
   enabled = true
   default_tools_approval_mode = "writes"
   ```
   키는 `plugin-name@marketplace-name` 이다.

출처: https://developers.openai.com/plugins/build/plugins ("Add a marketplace from the CLI", "Install a local plugin manually", "Enable or disable a plugin for a repo"), https://learn.chatgpt.com/docs/developer-commands?surface=cli (`codex plugin`, `codex plugin marketplace`), https://learn.chatgpt.com/docs/config-file/config-reference.md (`marketplaces.<name>.*`, `plugins.<plugin>.*`), https://learn.chatgpt.com/docs/plugins.md

- Git 저장소를 그대로 marketplace로 쓰는 방법: `codex plugin marketplace add owner/repo [--ref main]`. marketplace 항목은 `source: "url"`(저장소 루트), `"git-subdir"`(하위 폴더), `"npm"` 도 지원한다. (build/plugins)
- 문서는 marketplace CLI 명령이 작성·카탈로그 설정용이고 로컬 플러그인 설치·시험은 데스크톱 앱으로 하라고 적는다. 동시에 CLI 레퍼런스에는 `codex plugin add` 가 있다. → 릴리스 전 두 경로를 각각 시험한다.
- `[검증 필요]` Windows에서 `~/.agents/plugins/marketplace.json` 과 `~/.codex/plugins/` 의 `~` 가 `%USERPROFILE%` 인지(Codex 홈이 `%USERPROFILE%\.codex` 인 것으로 미루어 그럴 가능성이 높으나 문서에 직접 서술 없음).

### 2.7 스킬·AGENTS.md 위치 (플러그인 밖)

- 독립 스킬 탐색 위치: `$CWD/.agents/skills` 부터 저장소 루트까지 각 디렉터리의 `.agents/skills`, 사용자 `$HOME/.agents/skills`, 관리자 `/etc/codex/skills`, 그리고 Codex 내장 시스템 스킬. 독립 스킬은 데스크톱 앱·CLI·IDE 확장에서 쓰인다. 호출: ChatGPT는 `@`, Codex는 `$` 또는 `/skills`. (https://learn.chatgpt.com/docs/build-skills.md)
- `AGENTS.md`: Codex가 작업 전에 읽는 지침 파일. 전역 `~/.codex/AGENTS.md`(또는 `AGENTS.override.md`), 프로젝트 루트부터 현재 디렉터리까지 각 디렉터리의 `AGENTS.override.md` → `AGENTS.md` 순. 합계 크기 제한 `project_doc_max_bytes`(기본 32 KiB). (https://learn.chatgpt.com/docs/agent-configuration/agents-md.md)
- AGENTS.md 는 플러그인 구성 요소가 아니다. 저장소 개발 지침용으로만 쓰고, 최종 사용자용 사용법은 스킬과 서버 `instructions` 에 둔다.
- IDE 확장만 쓰는 사용자: 플러그인이 안 되므로 "config.toml 의 `[mcp_servers.ringpepcert]` + `~/.agents/skills/ringpepcert-certify/` 복사" 조합을 안내한다.

### 2.8 공개·워크스페이스 배포의 제약

- 공개 디렉터리: 원격 MCP는 안정적인 공개 HTTPS 엔드포인트로 "With MCP" 제출. 로컬(stdio) MCP는 "Desktop only" 플러그인으로, **승인된 파트너 조직만 제출 가능**(조직 ID를 OpenAI 담당자에게 보내 허용 목록 등록 후 "Skills only" + ZIP 업로드). (https://developers.openai.com/plugins/deploy/desktop-only.md)
- `apps`/`.app.json` 참조나 lifecycle hook이 있는 ZIP은 현재 제출 불가. hook 플러그인은 Codex 데스크톱 수동 설치로만 배포. (submission.md)
- Claude 쪽 자산 재사용: 포털은 `.mcpb` 를 받지 않는다. Claude Code 플러그인의 `userConfig`/`${user_config.*}` 는 OpenAI에서 실행·치환되지 않는다. `.claude-plugin/plugin.json` 을 가진 스킬 전용 아카이브는 포털이 `.codex-plugin/plugin.json` 으로 변환한다. 스킬 본문의 Claude 지칭은 "the model" 같은 중립 표현으로 바꾸라고 한다. (https://developers.openai.com/plugins/guides/submit-claude-plugin.md)
- 워크스페이스 GitHub 가져오기: 지원 형식은 `.agents/plugins/marketplace.json`, `.claude-plugin/marketplace.json`, 단독 `.claude-plugin/plugin.json`. MCP 서버를 선언한 가져온 플러그인은 Desktop only 라벨이 붙을 수 있다. (https://learn.chatgpt.com/docs/enterprise/plugin-management.md) 로컬 stdio 플러그인은 가져오기 검증에서 HTTPS url 요구로 거부된다는 미해결 이슈가 있다. (https://github.com/openai/codex/issues/34800)
- 결론: RingpepCert의 OpenAI 쪽 배포는 **"GitHub 저장소(또는 ZIP) = 로컬 marketplace" 수동 설치**가 현재 열려 있는 유일한 일반 경로다.

---

## 3. ChatGPT 커스텀 MCP(웹)와 "디스크의 파일을 읽어야 하는 도구"

출처: https://help.openai.com/en/articles/12584461 , https://developers.openai.com/api/docs/guides/custom-mcp-server.md , https://developers.openai.com/plugins/deploy/connect-chatgpt , https://developers.openai.com/api/docs/guides/secure-mcp-tunnels.md

- 추가 방법: chatgpt.com/plugins → + → **Add custom MCP server** → 이름·설명 → Connection에 서버 URL(공개 HTTPS, 보통 `/mcp`) 또는 **Tunnel** 선택 → 인증 설정 → 위험 고지 동의 → **Create as a plugin** → 설치 후 `@` 로 사용. 현재 Plugins 화면에서는 **Developer Mode를 먼저 켤 필요가 없다**(서버마다 위험 고지 확인으로 대체).
- 지원 프로토콜: SSE와 streaming HTTP. 인증: OAuth / 무인증 / 혼합.
- 로컬 MCP 서버에 직접 연결할 수 없다. ChatGPT는 원격 MCP 서버에 연결한다. 개발자 PC·사설망의 서버는 Secure MCP Tunnel로 연결하라고 FAQ가 안내한다.
- 가용 범위: 커스텀 MCP 연결과 full MCP는 ChatGPT 웹의 **Business, Enterprise/Edu** 대상. Business는 관리자·소유자만 생성. Pro는 read/fetch 권한의 커스텀 MCP 연결 가능이라고 적혀 있다. 모바일에서는 연결 불가(웹 전용).
- `[검증 필요]` Plus(개인) 요금제에서 "Add custom MCP server" 가 보이는지. 문서는 Business·Enterprise/Edu·Pro만 명시한다.
- 도구 승인: `readOnlyHint` 주석이 없는 도구는 쓰기 동작으로 취급되어 확인을 요구한다. → RingpepCert의 읽기 전용 도구에는 `readOnlyHint` 를 단다(Codex의 `writes` 승인 모드에도 같은 효과).

Secure MCP Tunnel:
- 사용자의 기기에서 `tunnel-client` 를 돌리면 OpenAI로 아웃바운드 HTTPS만 열고, 큐에 쌓인 MCP 요청을 **로컬 stdio 명령 또는 HTTP URL** 로 전달한다. stdio 프로필 예: `tunnel-client init --sample sample_mcp_stdio_local --profile local-stdio --tunnel-id tunnel_… --mcp-command "python /path/to/server.py"` → `tunnel-client doctor --profile local-stdio --explain` → `tunnel-client run --profile local-stdio`.
- 필요 조건: Platform 조직의 `tunnel_id`, `tunnel-client` 용 런타임 API 키, Tunnels 권한(Read+Use, 생성은 Read+Manage), 터널을 대상 ChatGPT 워크스페이스에 연결.
- 한도: 요청 전체 기한 120초(진행 알림으로 연장 안 됨), 직렬화된 요청/응답 10 MiB, 분당 600 요청.
- 사설 연결·테스트용이고 공개 플러그인 배포에는 쓸 수 없다.

"디스크 파일을 읽는 도구"에 대한 의미:
- **원격 HTTPS 서버**는 사용자의 디스크를 볼 수 없다. 채팅에 `<드라이브>:\...` 경로를 적어도 파일이 서버로 가지 않는다. 원격 경로를 택하면 파일 업로드·사전 등록 같은 별도 전달 방식을 설계해야 한다(프로젝트 내부 설계 문서(인터페이스 계약, 공개하지 않음) 26행의 기존 판단과 일치).
- **터널 + 로컬 stdio**는 서버 프로세스가 사용자 기기에서 돌기 때문에 로컬 경로를 읽을 수 있다. 다만 요금제·권한 조건, API 키, 120초 기한, 상시 실행 클라이언트가 필요해 일반 사용자 배포 경로로는 무겁다.
- 따라서 OpenAI 표면의 1차 지원 대상은 **로컬에서 도는 Codex 스레드(CLI / IDE / 데스크톱 앱)** 로 잡고, ChatGPT 웹은 "지원 안 함(원격 서비스 없음)"으로 릴리스 표에 적는 것이 문서 근거와 맞는다.

---

## 4. Gemini CLI / Antigravity (간단)

- **Gemini CLI**: 사용자 설정 `~/.gemini/settings.json`, 프로젝트 설정 `.gemini/settings.json` 의 `mcpServers` 에 서버를 둔다. stdio 항목 필드는 `command`, `args`, `env`(값에 `$VAR`/`${VAR}` 참조 가능), `cwd`, `timeout`(요청 제한 ms, 기본 600,000), `trust`, `includeTools`/`excludeTools`. 명령으로 추가: `gemini mcp add [options] <name> <commandOrUrl> [args...]` (`-s/--scope` 기본 project, `-t/--transport` 기본 stdio, `-e KEY=value`, `--timeout`). 연결 확인은 `/mcp`. (https://geminicli.com/docs/tools/mcp-server/ , https://geminicli.com/docs/reference/configuration/)
  ```json
  {
    "mcpServers": {
      "ringpepcert": {
        "command": "uvx",
        "args": ["--from", "ringpepcert==0.1.0", "ringpepcert", "mcp", "--transport", "stdio"],
        "timeout": 300000
      }
    }
  }
  ```
- **Antigravity (App / IDE / CLI)**: 전역 `~/.gemini/config/mcp_config.json`, 워크스페이스 `<workspace>/.agents/mcp_config.json`. 루트 `mcpServers` 맵, stdio는 `command`(+`args`, `env`, `cwd`), 원격은 `serverUrl`. `timeoutSeconds` 기본은 도구 호출 180초·연결 300초. CLI: `agy mcp add [flags] <name> <commandOrUrl> [args...]` (서버 인자가 `-` 로 시작하면 앞에 `--`). 플러그인은 `<plugin-root>/mcp_config.json` 으로 MCP를 싣는다. Antigravity는 Agent Plugins 호환 클라이언트 목록에도 있다(stdio, Streamable HTTP). (https://antigravity.google/docs/mcp , https://agent-plugins.org/compatible-clients)
  ```json
  {
    "mcpServers": {
      "ringpepcert": {
        "command": "uvx",
        "args": ["--from", "ringpepcert==0.1.0", "ringpepcert", "mcp", "--transport", "stdio"],
        "timeoutSeconds": 300
      }
    }
  }
  ```
- `[검증 필요]` 개인 계정용 Gemini CLI의 현재 지위(Antigravity CLI로의 이전 안내 여부)와 Antigravity가 포터블 `plugin.json`+`mcp.json` 을 그대로 읽는지(자체 문서는 `mcp_config.json` 을 말한다)는 이번에 확인하지 않았다.

---

## 5. 이 조사가 뒷받침하는 결정

1. OpenAI 쪽 1차 지원 = 로컬 Codex 호스트(Codex CLI, IDE 확장, ChatGPT 데스크톱 앱의 Codex 스레드). 설치물 = README의 `config.toml` 스니펫 + `codex mcp add` 한 줄.
2. 2차 = 같은 저장소를 로컬 marketplace로 쓰는 플러그인(`.agents/plugins/marketplace.json` + `plugins/ringpepcert/`), 포터블 형식(`plugin.json` + `mcp.json` + `skills/`)을 기본으로 하고 필요하면 `.codex-plugin/plugin.json` + `.mcp.json` 을 같이 싣는다.
3. ChatGPT 웹·모바일은 이번 릴리스에서 "지원 안 함"으로 표기. 원격 HTTPS 서비스나 터널은 범위 밖.
4. 서버 설계 제약: stdout은 프로토콜 전용, 시작 10초·도구 60초 기본 제한 안에 들도록 설계(직접 설정 경로에서는 `startup_timeout_sec=120`, `tool_timeout_sec=300` 로 늘림), 읽기 전용 도구에 `readOnlyHint`, `instructions` 앞 512자 자립, 입력 경로는 절대 경로로 받고 Windows/WSL 경로 형식을 모두 처리.
5. 플러그인 MCP 명령은 PATH의 `uv`/`uvx` 에 의존(포터블 형식에서는 `command` 에 placeholder·절대 경로 불가). 설치 안내에 uv 설치와 "첫 실행 사전 워밍업"을 넣는다.
6. Claude용 `.mcpb`·Claude Code 플러그인은 OpenAI 쪽에서 그대로 쓰이지 않는다. 스킬 폴더(`skills/<name>/SKILL.md`)만 공유하고 매니페스트·MCP 선언은 표면별로 따로 둔다. 스킬 본문은 제품 중립 표현으로 쓴다.
7. Gemini CLI·Antigravity는 README에 JSON 스니펫 한 개씩만 제공.

## 6. `[검증 필요]` 전체 목록

1. 데스크톱 앱 에이전트를 WSL 모드로 돌릴 때 읽는 config.toml 위치.
2. stdio 자식 프로세스에 기본 상속되는 환경변수의 정확한 목록.
3. `uv run --project <dir> ringpepcert …` 가 프로젝트 콘솔 스크립트를 실행하는지(아니면 `--directory`).
4. `uvx --from` 에 로컬 wheel 경로·Git URL을 주는 형태.
5. Windows 네이티브 에이전트에서 `wsl.exe` 로 WSL 서버를 띄우는 구성과 경로 변환.
6. gemmi·numpy·scipy·pydantic·mcp 의 Windows 네이티브(및 Python 3.15) wheel 가용성.
7. 로컬 stdio MCP 서버가 Codex 샌드박스 밖에서 도는지(프로젝트 폴더 밖 파일 읽기 가능 여부).
8. 개인 요금제에서 데스크톱 앱 Work(로컬) 스레드가 로컬 stdio MCP·플러그인을 쓰는지. 데스크톱 앱의 일반 Chat 모드에서 config.toml MCP 서버가 쓰이는지.
9. 플러그인 번들 MCP 서버의 타임아웃을 바꾸는 방법(호환 `.mcp.json` 에 `startup_timeout_sec`/`tool_timeout_sec` 가 먹는지).
10. 변형 2에서 `${PLUGIN_ROOT}` 캐시 폴더에 `.venv` 생성 가능 여부, `UV_PROJECT_ENVIRONMENT` 로 `${PLUGIN_DATA}` 사용.
11. 데스크톱 앱(GUI)에서 띄운 서버 프로세스의 PATH에 `uv`/`uvx` 가 잡히는지(Windows, Linux 각각).
12. 포터블 루트 `plugin.json` 을 지원하는 Codex/데스크톱 앱 최소 버전.
13. marketplace `category` 와 `interface.category` 의 허용 값 목록, `policy.products` 필드의 공식 여부.
14. Windows에서 `~/.agents/plugins/marketplace.json`, `~/.codex/plugins/` 의 실제 경로.
15. `codex plugin add` 로 로컬 marketplace의 stdio 플러그인을 CLI에서 설치·실행하는 경로(문서는 데스크톱 앱 설치를 권함).
16. 스킬 `name` 문자 제약(agentskills.io 명세), `agents/openai.yaml` 의 stdio MCP 의존성 표기.
17. Plus 요금제에서 ChatGPT 웹의 "Add custom MCP server" 가용 여부.
18. Codex 클라이언트가 협상하는 MCP 프로토콜 리비전(프로젝트 문서 05 §325행의 미확인 항목과 같음).
19. 프로젝트 범위 `.codex/config.toml` 에서 `cwd` 를 생략했을 때 서버의 기본 작업 디렉터리.
20. Gemini CLI의 현재 지위와 Antigravity의 포터블 플러그인 형식 직접 지원 여부.

## 7. 연 문서 목록

- https://learn.chatgpt.com/docs/extend/mcp (developers.openai.com/codex/mcp 리다이렉트)
- https://learn.chatgpt.com/llms.txt
- https://learn.chatgpt.com/docs/config-file/config-basic.md
- https://learn.chatgpt.com/docs/config-file/config-reference.md
- https://learn.chatgpt.com/docs/developer-commands?surface=cli
- https://learn.chatgpt.com/docs/codex/cli.md
- https://learn.chatgpt.com/docs/windows/windows-app.md
- https://learn.chatgpt.com/docs/windows/wsl.md
- https://learn.chatgpt.com/docs/sandboxing.md
- https://learn.chatgpt.com/docs/plugins.md
- https://learn.chatgpt.com/docs/build-plugins.md
- https://learn.chatgpt.com/docs/build-skills.md
- https://learn.chatgpt.com/docs/skills-and-plugins.md
- https://learn.chatgpt.com/docs/agent-configuration/agents-md.md
- https://learn.chatgpt.com/docs/enterprise/chatgpt-work-overview.md
- https://learn.chatgpt.com/docs/enterprise/plugin-management.md
- https://developers.openai.com/plugins/build/plugins
- https://developers.openai.com/plugins/build/skills.md
- https://developers.openai.com/plugins/deploy/connect-chatgpt
- https://developers.openai.com/plugins/deploy/desktop-only.md
- https://developers.openai.com/plugins/deploy/submission.md
- https://developers.openai.com/plugins/guides/submit-claude-plugin.md
- https://developers.openai.com/api/docs/guides/custom-mcp-server.md
- https://developers.openai.com/api/docs/guides/secure-mcp-tunnels.md
- https://help.openai.com/en/articles/20001256 (Plugins in ChatGPT)
- https://help.openai.com/en/articles/12584461 (Connecting custom MCP servers in ChatGPT)
- https://help.openai.com/en/articles/20001275 (ChatGPT Work and Codex)
- https://help.openai.com/en/articles/11369540 (Using Codex with your ChatGPT plan)
- https://agent-plugins.org , /plugin-authors/manifest , /plugin-authors/mcp-servers , /compatible-clients , /schemas/1.0.0/mcp.schema.json
- https://raw.githubusercontent.com/openai/plugins/main/plugins/build-web-apps/.codex-plugin/plugin.json
- https://github.com/openai/codex/issues/34800
- Context7 `/openai/codex` (agent_plugin_config.rs, plugin_config.rs, mcp_types.rs, rmcp-client utils.rs / program_resolver.rs / stdio_server_launcher.rs, cli mcp_cmd.rs)
- Context7 `/websites/astral_sh_uv` (docs.astral.sh/uv reference/cli, guides/tools, concepts/tools)
- https://geminicli.com/docs/tools/mcp-server/ , https://geminicli.com/docs/reference/configuration/ (검색 발췌)
- https://antigravity.google/docs/mcp
- 로컬: 프로젝트 내부 설계 문서(인터페이스 계약, 공개하지 않음) (25–28, 277, 325행 대조)
