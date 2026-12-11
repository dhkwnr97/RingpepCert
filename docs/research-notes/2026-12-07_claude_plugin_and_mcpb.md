# P1 — Claude 배포 패키지 템플릿 (plugin zip + MCPB) : 출처 검증 보고서

작성일 2026-12-07. 대상: 로컬 Python stdio MCP 서버 1개 + 스킬 1개를 Claude 표면(Desktop Chat / Cowork / Code 탭, Claude Code CLI)에 배포.

## 0. 방법과 표기

- 모든 형식/API 주장은 **이번 실행에서 실제로 연 문서**에서만 가져왔다. 각 주장 옆 `[S#]` 는 맨 아래 "출처 목록"의 번호다.
- 확인하지 못한 것은 `[검증 필요]` 로 표시했고, §E 에 전부 모아 **실기기 테스트 필요 여부**를 표시했다.
- 템플릿의 이름 규칙(이 보고서의 제안, 문서 사실 아님): plugin 이름 `ringpepcert`, 표시 이름 `RingpepCert`, MCP 서버 키 `ringpepcert`, 스킬 `ringpepcert-contact-report`, Python import 패키지 `ringpepcert`. 도구 3개(`validate_case`, `analyze_case`, `get_report`)는 프로젝트 내부 설계 문서(인터페이스 계약, 공개하지 않음) §4–§10 의 계약에서 가져왔다.
- 템플릿 안의 버전 숫자·라이선스·설명 문구는 **자리표시자**다(문서로 확정할 수 없는 프로젝트 결정 사항).
- Context7: `uv` 문서만 Context7(`/websites/astral_sh_uv`)로 조회했다 [S24]. 플러그인/MCPB/스킬 형식은 Context7 대신 공식 원문(code.claude.com, claude.com/docs, modelcontextprotocol/mcpb raw, agentskills.io)을 직접 열었다.

---

## 1. 이 보고서가 뒷받침하는 결정 (요약)

1. **산출물은 2개**: (a) plugin `.zip` (스킬 + `.mcp.json`) — Cowork(내 컴퓨터 세션)·Claude Code·Desktop Code 탭용, (b) `.mcpb` (uv 타입, manifest 0.4) — Desktop **Chat** 용. 근거: Chat 은 plugin 의 로컬 MCP 서버를 무시하고 [S10][S11], MCPB 에는 스킬을 담는 필드가 없다(스키마 `additionalProperties:false`) [S15].
2. plugin 은 **userConfig 없이** 동작해야 한다(Cowork 는 값을 묻지 않고, default 없는 `${user_config.*}` 서버는 무시) [S11]. 허용 폴더는 도구 인자의 절대경로 + 선택적 환경변수로 처리.
3. `.mcp.json` 의 모든 경로는 `${CLAUDE_PLUGIN_ROOT}` 기반 절대경로 [S1][S7]; 서버 코드도 상대경로/CWD 에 의존 금지(Desktop 이 띄우는 로컬 서버의 CWD 는 Windows 에서 `System32` 또는 Claude 프로그램 폴더로 고정) [S20].
4. 최상위 `bin/` 디렉터리 금지(claude.ai·Cowork 가 설치 거부) [S1][S10]. 모든 JSON/MD 는 **BOM 없는 UTF-8** [S20][S9].
5. 스킬 frontmatter 는 Agent Skills 6개 필드(`name, description, license, compatibility, metadata, allowed-tools`)만 사용 [S9][S23].
6. 런타임: 문서가 보장하는 "사전 설치 불필요" 경로는 **MCPB uv 타입(Desktop 이 Python/패키지 다운로드, 네트워크 필요)** 과 **binary(자체 완결 exe)** 뿐이다 [S14][S17][S20]. plugin 이 띄우는 서버에 uv/Python 을 제공한다는 문서는 없다 → plugin 기본값은 `uv run`(uv 가 PATH 에 있어야 함), 대안으로 동봉 exe.
7. Python 범위: `pyproject.toml` 에서 `>=3.12,<3.15` 권장(선행 조사 `r1.txt`, 로컬 작업 메모(공개하지 않음): gemmi 0.7.5 에 cp315 wheel 없음 — 빌드 시 재확인 필요).

---

## A. Claude plugin 아카이브

### A1. 디렉터리 구조

문서 근거: manifest 는 `.claude-plugin/plugin.json`, 스킬은 `skills/<name>/SKILL.md`, MCP 설정은 루트의 `.mcp.json` [S1][S2]. zip 은 "폴더 하나를 최상위 엔트리로" 담거나 "내용물을 바로" 담아도 된다. 위치가 틀리면 오류 `plugin.json must be at .claude-plugin/plugin.json at the zip root (or inside a single top-level directory)` [S10].

```
ringpepcert/                         (zip 최상위에 이 폴더 1개, 또는 내용물 직접)
├── .claude-plugin/
│   └── plugin.json
├── .mcp.json
├── skills/
│   └── ringpepcert-contact-report/
│       ├── SKILL.md
│       └── references/              (선택)
├── server/                          (이 보고서의 제안 레이아웃: uv 프로젝트)
│   ├── pyproject.toml
│   ├── uv.lock
│   └── src/
│       ├── server.py                (stdio 엔트리 스크립트)
│       └── ringpepcert/             (패키지 + 모델 번들 JSON)
├── README.md
└── LICENSE
```

- 최상위 `bin/` 를 만들지 말 것: "claude.ai and Cowork don't install a plugin that has this directory" [S1], 동일 취지 [S10].
- 플러그인 루트의 `CLAUDE.md` 는 로드되지 않는다 [S2].
- `.DS_Store, Thumbs.db, desktop.ini, __MACOSX` 는 제거(디렉터리 제출 체크리스트 기준이지만 zip 위생으로 그대로 적용) [S19].

### A2. `plugin.json` 필드

- 필수 키는 `name` 하나(kebab-case). `claude-`/`anthropic-` 등으로 시작하는 예약 이름은 오류 [S1].
- 선택: `displayName, version, description, author{name,email,url}, homepage, repository, license, keywords, engines{"claude-code"}, userConfig, skills, mcpServers …` [S1]. 알 수 없는 최상위 키는 경고와 함께 제거된다 [S1].
- `engines` 는 v2.1.323+ 에서만 인식되고 v2.0.15–2.1.75 에서는 플러그인을 깨뜨린다고 문서에 명시 → **넣지 않는다** [S1].
- 경로 값은 `./` 로 시작해야 한다 [S1]. `.mcp.json` 이 먼저 로드되고, `mcpServers` 는 `.json` 경로 / `.mcpb`·`.dxt` 번들 경로 / https URL / 인라인 맵을 받는다 [S1].
- 최소 예시(문서)는 `name, displayName, version, description, author, license` 를 쓴다 [S10].

**템플릿 — `.claude-plugin/plugin.json` (전체 파일)**

```json
{
  "name": "ringpepcert",
  "displayName": "RingpepCert",
  "version": "0.1.0",
  "description": "Cyclic-peptide/receptor complex contact certification: validates a structure case, runs the bundled contact model locally, and returns a per-residue contact report.",
  "author": { "name": "RingpepCert authors" },
  "license": "MIT",
  "keywords": ["structural-biology", "cyclic-peptide", "mmcif", "contact-map", "mcp"]
}
```

(`license`, `description`, `author` 값은 자리표시자. `mcpServers` 는 루트 `.mcp.json` 을 쓰므로 여기엔 넣지 않는다.)

### A3. `.mcp.json` — 형식과 변수

- 형태: `{"mcpServers":{"<key>":{"command":…,"args":[…],"env":{…}}}}` (래퍼 `mcpServers` 는 선택) [S2].
- stdio 서버에서 `${...}` 는 `command`, `args`, `env` 에서 치환되고, `CLAUDE_PLUGIN_ROOT`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PROJECT_DIR` 는 프로세스 환경변수로도 export 된다 [S1].
- "No quoting is needed in args, because each element is passed as one argument" — 공백/한글 경로도 인자 하나로 전달 [S2].
- "On Windows, most substituted paths use forward slashes, as in C:/Users/you/..." [S1] → 서버는 `/` 와 `\` 를 모두 받아야 한다.
- `${CLAUDE_PLUGIN_DATA}` = `~/.claude/plugins/data/<id>/`, venv/캐시 용도 [S2].
- "`--plugin-dir` 로는 되는데 설치 후 실패" → `${CLAUDE_PLUGIN_ROOT}` 를 쓰라는 것이 공식 트러블슈팅 [S7].
- 문서 예: `"mcpServers": { "deploy-api": { "command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/server.js"] } }` [S1].

**템플릿 U (권장 기본) — `.mcp.json`, uv 로 실행 (전체 파일)**

```json
{
  "mcpServers": {
    "ringpepcert": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "${CLAUDE_PLUGIN_ROOT}/server",
        "src/server.py"
      ],
      "env": {
        "UV_PROJECT_ENVIRONMENT": "${CLAUDE_PLUGIN_DATA}/venv",
        "PYTHONUTF8": "1"
      }
    }
  }
}
```

- `uv run --directory <dir> <script>` 형태는 공식 MCPB uv 예제의 `mcp_config` 와 동일한 형태다 [S16].
- `UV_PROJECT_ENVIRONMENT`: 프로젝트 venv 위치를 바꾸는 uv 환경변수(절대경로면 그대로 사용, 없으면 uv 가 생성) [S24].
- uv 의 `python-downloads` 기본값은 `"automatic"`(필요 시 managed Python 자동 다운로드) [S24] → **uv 만 있으면** Python 사전 설치는 필요 없다. 단 첫 실행에 네트워크 필요.
- `--frozen` 을 넣으면 `uv.lock` 을 진실의 원천으로 쓰고 lock 이 없으면 오류로 종료 [S24]. lock 을 반드시 동봉한다면 `"run","--frozen","--directory",…` 로 바꿀 수 있다(옵션 위치/조합은 실제 실행으로 확인 [검증 필요-11]).
- `PYTHONUTF8` 는 Python 자체 동작(이 실행에서 문서를 열지 않음) → 서버 코드에서 stdout/stderr 인코딩을 직접 설정하는 편이 안전 [검증 필요-11].
- Cowork 에서 `${CLAUDE_PLUGIN_DATA}` 가 치환되는지는 문서에 없다(스킬의 `${CLAUDE_PLUGIN_ROOT}`/`${CLAUDE_SKILL_DIR}` 빈 값 버그가 v2.2553.0 에서 고쳐졌다는 기록만 있음 [S20]) → [검증 필요-5]. 불안하면 `env` 블록을 빼고 uv 기본값(프로젝트 옆 `.venv`)에 맡기는 변형도 테스트.

**템플릿 P — `.mcp.json`, 사용자 PC 에 Python+의존성이 이미 있을 때 (전체 파일)**

```json
{
  "mcpServers": {
    "ringpepcert": {
      "command": "python",
      "args": ["${CLAUDE_PLUGIN_ROOT}/server/src/server.py"]
    }
  }
}
```

(사전 설치가 필요하므로 "쉽게 설치" 요구에는 부적합. 개발/디버그용.)

**템플릿 X — `.mcp.json`, 동봉 Windows exe (전체 파일)**

```json
{
  "mcpServers": {
    "ringpepcert": {
      "command": "${CLAUDE_PLUGIN_ROOT}/server/ringpepcert-mcp.exe",
      "args": []
    }
  }
}
```

- `command` 에서도 `${...}` 치환됨 [S1]. exe 는 `bin/` 이 아닌 `server/` 등에 둔다 [S1][S10].
- 디렉터리(공개 마켓) 제출 시에는 컴파일된 실행파일·`uvx/uv run` 같은 "package launcher"·plugin 안의 `.mcpb` 모두 리뷰 보류 대상 [S19]. **개인 업로드(Upload plugin)에서 exe 가 차단되는지는 문서에 없음** → [검증 필요-4].

**템플릿 M — plugin 이 `.mcpb` 를 내장 (plugin.json 변형, 전체 파일)**

```json
{
  "name": "ringpepcert",
  "displayName": "RingpepCert",
  "version": "0.1.0",
  "description": "Cyclic-peptide/receptor complex contact certification (bundled MCPB server).",
  "author": { "name": "RingpepCert authors" },
  "license": "MIT",
  "mcpServers": "./servers/ringpepcert.mcpb"
}
```

- 문서 예: `{"name":"my-plugin","mcpServers":"./servers/db.mcpb"}`; 서버 이름은 번들 manifest 의 `name`; 필수 user_config 가 비면 `Bundled MCP server "<name>" was not started: it needs configuration`; 설정은 `/plugin` > Installed > Configure 또는 `claude plugin install --config <server>.<key>=<value>` (v2.1.285+) [S2].
- 플랫폼 표: "Local MCP server (incl. `.mcpb` bundles)" — Chat: Ignored / Cowork: 세션이 내 컴퓨터에서 돌 때 로드 / Claude Code: 로드 [S11].
- **uv 타입 번들을 Claude Code/Cowork 가 실행할 때 uv 를 누가 제공하는지는 문서에 없음** → [검증 필요-2]. 따라서 기본안은 템플릿 U.

### A4. `userConfig`

- 옵션 스키마(엄격): `type`(string|number|boolean|directory|file), `title`, `description` 필수; `required`, `default`(string/number/boolean/문자열 배열), `options`(v2.1.271+), `multiple`("For string, allows an array of strings"), `sensitive`, `min/max` [S1]. `${user_config.KEY}` 는 MCP 서버 설정에서 치환 [S1].
- 프롬프트는 대화형 `/plugin` 에서만 뜬다. `claude plugin install` 은 묻지 않으므로 `--config KEY=VALUE` 또는 `claude plugin configure <id> --values-stdin` [S2][S5].
- **Cowork: "Ignored when a referenced option has no default; Cowork doesn't prompt for values"** [S11].
- 결론: 기본 plugin 에는 `userConfig` 를 넣지 않는다. 폴더 제한이 필요하면 서버가 환경변수(예: `RINGPEPCERT_ALLOWED_ROOTS`, 이름은 제안)를 선택적으로 읽게 한다.
- `multiple` 이 `directory` 타입에도 되는지: Claude Code 문서는 string 에 대해서만 기술 [S1], MCPB 는 directory/file 에 대해 기술 [S14] → [검증 필요-6].

(선택) Claude Code 전용으로 굳이 넣는다면 — plugin.json 에 추가할 조각:

```json
"userConfig": {
  "allowed_root": {
    "type": "directory",
    "title": "Allowed folder",
    "description": "Optional. Folder that RingpepCert may read structure files from.",
    "required": false
  }
}
```

이 경우 `.mcp.json` 에서 `${user_config.allowed_root}` 를 참조하면 Cowork 에서 서버가 **무시**될 수 있으므로(default 없음) [S11], 참조하지 말고 서버가 환경에서 직접 읽는 방식은 불가(치환 경로가 유일) → 기본안에서 제외하는 이유.

### A5. MCP 서버/도구 이름

- plugin 서버 이름: `plugin:<plugin>:<server>`; 도구 이름: `mcp__plugin_<plugin>_<server>__<tool>` (예: `mcp__plugin_my-plugin_db__query`), `A-Z a-z 0-9 _ -` 밖의 문자는 `_` 로 치환 [S2][S3].
- 이 템플릿에서는 `mcp__plugin_ringpepcert_ringpepcert__validate_case` 등(위 규칙의 적용 결과).
- "Use this full name when referencing the tool in permission rules, a skill's allowed-tools list, a subagent's tools field, or a hook matcher" [S3].

### A6. 설치 방법 (표면별)

| 표면 | 방법 | 출처 |
|---|---|---|
| claude.ai / Claude Desktop (Chat·Cowork 공통 계정 플러그인) | **Customize > Plugins** → "go to your plugins, select **Add > Upload plugin**, and select the zip" (`https://claude.ai/customize/plugins/yours`). 데스크톱: "if the sidebar shows Plugins, select it. If it shows Customize, select Customize, then Plugins." 업로드 형식 "as a .zip or .plugin file". | [S10][S12] |
| Cowork | 계정(claude.ai)에서 플러그인을 로드하며 `~/.claude` 는 읽지 않는다 → 위 업로드 경로가 유일. | [S13] |
| Desktop Code 탭 | 업로드한 플러그인이 `@synced` 로 도착. 또는 "Click the + button next to the prompt box and select Add plugins …"(마켓플레이스 경유). 터미널·데스크톱 로컬 세션·VS Code 는 설정 파일을 공유 → CLI 로 설치한 것도 보인다. "In a local session, you can also click Customize or Plugins in the sidebar". | [S4][S8][S12] |
| Claude Code CLI — 1회성 | `claude --plugin-dir ./ringpepcert` 또는 `claude --plugin-dir ./ringpepcert.zip` ("Load a plugin from a directory or .zip archive", 세션 한정, `@inline`). | [S5][S6] |
| Claude Code CLI — 상시(마켓 없이) | zip 을 풀어 `~/.claude/skills/ringpepcert/` 에 둔다(`.claude-plugin/plugin.json` 이 있는 폴더는 매 세션 `<name>@skills-dir` 로 로드). | [S6] |
| Claude Code CLI — 상시(로컬 마켓) | `claude plugin marketplace add ./ringpepcert-marketplace` → `claude plugin install ringpepcert@ringpepcert-local` → `claude plugin list`. | [S5][S18] |
| WSL 세션 | **"Plugins aren't available in WSL sessions."** (Desktop 문서) → Windows 네이티브 세션에서 사용. | [S8] |

- 업로드한 플러그인은 Anthropic 이 검토하지 않으며 [S12], 비조직 플러그인 설치 시 Desktop 이 "기기에서 코드를 실행할 수 있다"는 확인을 요구한다(3P 문서) [S21].
- raw `.zip` 을 CLI 에서 **영구 설치**하는 직접 명령은 문서에 없다(`--plugin-dir`/`--plugin-url`/마켓만) → [검증 필요-12].
- 설치 후 확인: `/mcp` 로 서버 상태, `claude --debug` 로그는 `~/.claude/debug/<id>.txt`, 변경 후 `/reload-plugins` [S5][S7].

**(선택) 로컬 마켓 템플릿 — `ringpepcert-marketplace/.claude-plugin/marketplace.json` (전체 파일)**

```json
{
  "name": "ringpepcert-local",
  "owner": { "name": "RingpepCert authors" },
  "plugins": [
    { "name": "ringpepcert", "source": "./plugins/ringpepcert" }
  ]
}
```

(`name, owner, plugins[]` 필수, 엔트리 `name` 은 manifest `name` 과 같아야 함 [S18]. 단일 저장소형은 `"source": "./"` [S6].)

### A7. 크기·개수 한도

- "Each plugin can contain up to 5,000 files and 200 MB, and 200 MB is also the largest file that Upload plugin accepts"; 마켓 최대 25개 [S11].
- Cowork 가이드: 200 MB(압축 해제 기준), 5,000 파일, 마켓 아카이브 512 MB, 마켓당 500 플러그인 [S13].
- → JSON 배열 모델 번들은 200 MB / 5,000 파일 안에 들어가야 한다. `.venv` 를 zip 에 넣지 말 것(파일 수 초과 위험).

### A8. 함정 목록

1. **BOM**: Desktop v18.35363.2(2026-12-04): BOM 으로 시작하는 `.mcp.json` 등 커넥터 파일에서는 커넥터를 로드하지 않는다(플러그인 페이지가 파일명과 고치는 법을 표시) [S20]. `SKILL.md` 는 "opening `---` is the file's first line" 일 때만 frontmatter 를 읽는다 [S9] → BOM 이 있으면 깨질 가능성(추론) [검증 필요-7]. PowerShell 5.1 의 `Out-File`/`>` 는 BOM 을 붙일 수 있으므로 빌드 스크립트는 Python 으로 `encoding="utf-8"`(BOM 없음) 로 쓰고 첫 3바이트 `EF BB BF` 를 검사.
2. **`bin/`**: 최상위에 있으면 claude.ai·Cowork 설치 거부 [S1][S10].
3. **작업 디렉터리 고정**: Desktop v18.19841.1(2026-12-01): 앱이 띄우는 로컬 MCP 서버와 대부분의 데스크톱 확장은 고정 폴더에서 시작 — Windows 는 MSIX 설치면 `System32`, 아니면 Claude 프로그램 폴더. "Use full paths for files that a server's configuration names." [S20] → 서버는 `__file__` 기준으로 모델 번들을 찾고, 출력은 사용자 지정 절대경로나 사용자 홈 아래에 쓴다.
4. **Windows 경로**: 치환 경로는 대개 `/` 구분 [S1]; args 인용 불필요 [S2]; 공백·한글 경로 테스트는 프로젝트 인터페이스 문서의 수용 기준에도 있음(`05_interfaces_v3.md`).
5. **stdout 오염 금지**: stdio 전송에서 stdout 은 프로토콜 전용, 로그는 stderr(프로젝트 문서 `05_interfaces_v3.md`). uv 의 진행 출력이 stdout 을 오염시키지 않는지는 실행으로 확인 [검증 필요-11].
6. **시작 시간**: Claude Code 는 `MCP_TIMEOUT`(시작), 서버별 `"timeout"`(ms) 설정이 있고, 15분 내 실패한 plugin stdio 서버는 건너뛴다 [S3]. 첫 `uv run` 은 Python+wheel 다운로드로 느릴 수 있음 → [검증 필요-14].
7. **Windows 종료**: stdin 을 닫고 300 ms 후 프로세스 트리를 kill [S3] → 종료 시 긴 정리 작업 금지, 결과 파일은 원자적으로 기록.
8. **유휴**: stdio 유휴 창 30분 [S3].
9. **WSL 세션에서는 플러그인 불가** [S8]. Desktop 의 `claude_desktop_config.json` MCP 서버는 로컬 Code 탭 세션에는 로드되지만 독립 CLI 는 그 파일을 읽지 않는다 [S8].
10. **스킬 본문의 `$숫자`**: `$5` 같은 표기는 인자 자리표시자로 해석될 수 있다 [S22].

### A9. 로컬 MCP 서버가 실제로 도는 곳

- "A local stdio server ... runs in Claude Code and in a Cowork session that runs on your machine in the Claude Desktop app, but not on claude.ai" [S2].
- "A local MCP server, one the app starts as a command, loads in Claude Code and in Cowork sessions that run on the person's computer; chat ignores it" [S10]. 표: Chat Ignored / Cowork 조건부 / Claude Code Loads [S11]. 로컬 커넥터는 "Runs in each session" 으로 표시 [S12].
- Chat+Cowork 통합(“one Claude”) 롤아웃 문서는 로컬 파일/앱에 Desktop 이 열려 있어야 한다고만 하고, plugin 로컬 서버 동작은 말하지 않는다 [S25] → [검증 필요-3].
- Cowork 세션에서 서버 프로세스가 **호스트 Windows 인지 VM 인지**: 3P 문서는 hooks 가 "on the device itself and not in Cowork's virtual machine" 에서 돈다고만 한다 [S21]. MCP 서버에 대해서는 명시 없음(GitHub 이슈 #26259/#20377/#27492 는 검색 발췌만 봤고 열지 않음) → [검증 필요-2].

### A10. 검증 명령

```
claude plugin validate ./ringpepcert
claude plugin validate ./ringpepcert --strict
claude plugin validate ./ringpepcert-marketplace
claude --plugin-dir ./ringpepcert          # 세션 안에서 /mcp, /reload-plugins
claude --debug --plugin-dir ./ringpepcert.zip
```

(`claude plugin validate <path> [--strict] [--json]`; MCP 설정 검사는 v2.1.281+ [S1][S5].)

---

## B. MCPB (`.mcpb`) — Desktop Chat 용

### B0. 형식 사실

- `.mcpb` 는 로컬 MCP 서버 + `manifest.json` 을 담은 zip. "A `manifest.json` is the only required file." [S17]
- 서버 타입 4종: `node`, `python`, `binary`, `uv`(v0.4+) [S14]. 0.4 스키마: 최상위 `additionalProperties:false`; 필수 `name, version, description, author, server`; `server` 는 `type`, `entry_point`, `mcp_config`(→ `command` 필수; `args`, `env`, `platform_overrides`) 필수; `compatibility` 는 `claude_desktop`, `platforms`(darwin|win32|linux), `runtimes{python,node}`; `user_config` 항목은 `type,title,description` 필수 + `required, default, multiple, sensitive, min, max`; `tools[]` 는 `name`(필수), `description` [S15].
- MANIFEST.md 는 uv 타입에서 "`mcp_config` is optional (host manages execution)" 라고 하지만 [S14], 0.4 JSON 스키마는 `mcp_config` 를 필수로 요구한다 [S15]. 공식 uv 예제는 `mcp_config` 를 명시한다 [S16] → **명시한다**.
- 변수: `${__dirname}`(확장 디렉터리 절대경로), `${HOME}`, `${DESKTOP}`, `${DOCUMENTS}`, `${DOWNLOADS}`, `${pathSeparator}`/`${/}`, `${user_config.KEY}` [S14].
- "Arrays (from multiple selections) are expanded as separate arguments"; 예: `["${user_config.allowed_directories}"]` → `["/home/user/docs", "/home/user/projects"]` [S14].
- "Desktop extension listings in the directory are deprecated, and the directory no longer accepts MCPB submissions. To distribute a local MCP server through the directory, include it in a plugin." [S26] — 파일로 직접 설치하는 것은 계속 문서화되어 있다 [S26][S27]. (3P 배포판에서는 로컬 `.mcpb` 설치가 제거/정책 제어됨 [S20] — 일반 유료 요금제와 무관.)

### B1. `manifest.json` — uv 타입, manifest_version 0.4 (전체 파일)

```json
{
  "manifest_version": "0.4",
  "name": "ringpepcert",
  "display_name": "RingpepCert",
  "version": "0.1.0",
  "description": "Cyclic-peptide/receptor contact certification that runs locally on your computer.",
  "author": { "name": "RingpepCert authors" },
  "server": {
    "type": "uv",
    "entry_point": "src/server.py",
    "mcp_config": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "${__dirname}",
        "src/server.py",
        "${user_config.allowed_directories}"
      ]
    }
  },
  "tools": [
    {
      "name": "validate_case",
      "description": "Validate a structure case (mmCIF/PDB manifest, peptide chain, receptor chains) and return a case handle."
    },
    {
      "name": "analyze_case",
      "description": "Run the bundled contact model on a validated case and return a run id with summary metrics."
    },
    {
      "name": "get_report",
      "description": "Return the contact report for a finished run (top-N residue contacts)."
    }
  ],
  "user_config": {
    "allowed_directories": {
      "type": "directory",
      "title": "Allowed folders (optional)",
      "description": "Folders RingpepCert may read structure files from and write reports to. Leave empty to allow any absolute path you give in chat.",
      "multiple": true,
      "required": false
    }
  },
  "compatibility": {
    "platforms": ["win32", "darwin", "linux"],
    "runtimes": { "python": ">=3.12" }
  },
  "keywords": ["structural-biology", "cyclic-peptide", "mmcif", "contact-map"],
  "license": "MIT"
}
```

설계 메모:
- `server`/`mcp_config` 는 공식 uv 예제와 동일한 형태에 인자 1개만 추가 [S16]. `display_name`, `keywords`, `license`, `tools`, `user_config`, `compatibility` 는 명세의 선택 필드 [S14][S15].
- 허용 폴더는 **env 가 아니라 args** 로: 선행 조사(`r1.txt`, 로컬 작업 메모(공개하지 않음); mcpb 이슈 #297 "mcp_config.env 미전달")에 근거. 위치 인자로 받는 이유: 사용자가 아무것도 고르지 않았을 때 확장 결과가 "0개 인자"인지 "치환 안 된 문자열"인지 문서에 없음 → 서버는 `nargs="*"` 위치 인자로 받고 `${` 로 시작하는 토큰과 빈 문자열을 무시하도록 구현 [검증 필요-11].
- `default` 를 넣지 않았다: `${HOME}` 기본값 미확장(#251), 필수 검사에서 manifest default 무시 보고(r1) 때문.
- `compatibility.claude_desktop` 는 생략: 0.4/uv 를 지원하는 최소 Desktop 버전이 문서에 없다 → [검증 필요-1].
- `runtimes.python` 은 공식 예제와 같은 단순 형식(`">=3.10"` 형태)만 사용 [S16]; 상한은 `pyproject.toml` 의 `requires-python` 으로 강제. 복합 범위 문자열을 `runtimes.python` 에 쓸 수 있는지는 미확인 [검증 필요-9].
- CPU 아키텍처 필드는 없다(r1: 이슈 #10).

### B2. uv 타입 번들에 들어가야 하는 것

명세: "Must include `pyproject.toml` with dependencies", "Must NOT include `server/lib/` or `server/venv/`" [S14]. 공식 예제 구조: `manifest.json, pyproject.toml, .mcpbignore, src/server.py` [S14][S16].

```
ringpepcert-mcpb/        (mcpb pack 대상 디렉터리)
├── manifest.json
├── pyproject.toml
├── uv.lock              (권장; 아래 참고)
├── .mcpbignore
├── icon.png             (선택; 명세의 icon 필드)
└── src/
    ├── server.py
    └── ringpepcert/     (패키지 + 모델 번들 JSON)
```

**`pyproject.toml` (전체 파일)** — 공식 예제 형태(`[project]` 표만, `[build-system]` 없음) [S16] 를 그대로 따른다.

```toml
[project]
name = "ringpepcert"
version = "0.1.0"
description = "RingpepCert local MCP server"
requires-python = ">=3.12,<3.15"
dependencies = [
    "mcp>=2,<3",
    "gemmi>=0.7,<0.8",
    "numpy>=2",
    "scipy>=1.14",
    "pydantic>=2,<3",
]
```

- 의존성 5종은 사용자 요구(gemmi, numpy, scipy, pydantic, mcp). **버전 하한/상한 숫자는 자리표시자** — `uv lock` 결과로 확정할 것. 공식 예제는 `mcp>=1.0.0` 인데 [S16], r1 에 따르면 mcp 는 2.x 이고 프로젝트 문서는 SDK v2 API(`from mcp.server import MCPServer`)를 쓰므로 메이저 고정이 필요.
- `[build-system]` 이 없으면 프로젝트 자체는 설치되지 않으므로, 엔트리 스크립트 `src/server.py` 와 같은 폴더에 `ringpepcert/` 패키지를 둔다(스크립트 디렉터리가 import 경로에 들어가는 Python 기본 동작에 의존). `python -m ringpepcert…` 방식으로 바꾸려면 build-system 이 필요한지 실행으로 확인 [검증 필요-9].

**`.mcpbignore` (전체 파일)** — 공식 uv 예제 원문 [S28] + 2줄 추가.

```
.venv/
__pycache__/
*.pyc
.pytest_cache/
.mypy_cache/
*.egg-info/
server/lib/
server/venv/
tests/
*.mcpb
```

- `.mcpbignore` 지원 문법: 정확 일치, 단순 glob(`*.log`, `temp/*`), 디렉터리 경로(`docs/`), `#` 주석, 빈 줄 [S18b].
- 기본 제외 목록: `.DS_Store, Thumbs.db, .gitignore, .git/, *.log, …, node_modules/.cache/, *.map, .env.local, package-lock.json, yarn.lock` [S18b]. **`uv.lock` 은 기본 제외에 없다** → 두면 번들에 포함된다. 단 `*.log`, `*.map` 이 기본 제외이므로 모델/데이터 파일 확장자로 `.log`/`.map` 을 쓰지 말 것.
- `uv.lock` 이 호스트 실행에서 존중되는지: uv 는 기본적으로 lockfile 이 최신인지 확인하며(`--frozen`/`--locked` 설명에서 확인) [S24], 공식 예제에는 uv.lock 이 없다 [S16] → [검증 필요-9].

### B3. `manifest.json` — binary 타입, Windows exe (전체 파일)

```json
{
  "manifest_version": "0.4",
  "name": "ringpepcert",
  "display_name": "RingpepCert (offline build)",
  "version": "0.1.0",
  "description": "Cyclic-peptide/receptor contact certification that runs locally. Self-contained Windows build; no Python or network needed.",
  "author": { "name": "RingpepCert authors" },
  "server": {
    "type": "binary",
    "entry_point": "server/ringpepcert-mcp.exe",
    "mcp_config": {
      "command": "${__dirname}/server/ringpepcert-mcp",
      "args": ["${user_config.allowed_directories}"],
      "platform_overrides": {
        "win32": {
          "command": "${__dirname}/server/ringpepcert-mcp.exe"
        }
      }
    }
  },
  "tools": [
    {
      "name": "validate_case",
      "description": "Validate a structure case (mmCIF/PDB manifest, peptide chain, receptor chains) and return a case handle."
    },
    {
      "name": "analyze_case",
      "description": "Run the bundled contact model on a validated case and return a run id with summary metrics."
    },
    {
      "name": "get_report",
      "description": "Return the contact report for a finished run (top-N residue contacts)."
    }
  ],
  "user_config": {
    "allowed_directories": {
      "type": "directory",
      "title": "Allowed folders (optional)",
      "description": "Folders RingpepCert may read structure files from and write reports to. Leave empty to allow any absolute path you give in chat.",
      "multiple": true,
      "required": false
    }
  },
  "compatibility": {
    "platforms": ["win32"]
  },
  "keywords": ["structural-biology", "cyclic-peptide", "mmcif", "contact-map"],
  "license": "MIT"
}
```

- 명세의 binary 예는 `"command": "server/my-server"` + `platform_overrides.win32.command: "server/my-server.exe"` 이고 "For binaries, apps will automatically append `.exe` on Windows" [S14]. 여기서는 고정 CWD 변경 [S20] 때문에 `${__dirname}/…` 절대경로를 쓰고, 자동 `.exe` 추가에 기대지 않도록 `platform_overrides.win32` 로 명시했다. 두 메커니즘의 실제 상호작용(이중 `.exe` 여부)은 [검증 필요-10].
- "Binary extensions don't need runtime specifications" [S14] → `runtimes` 생략. "Static linking preferred … Test on clean systems without development tools" [S17].
- 번들 구조(README 예): `manifest.json`, `server/my-server.exe`, `icon.png` [S17].
- 두 manifest 의 `name` 이 같으므로 한 PC 에는 둘 중 하나만 설치(같은 이름 공존 동작은 미확인).
- 서명되지 않은 exe 의 SmartScreen/Smart App Control 차단, MSIX 설치에서의 `${__dirname}` 실제 경로 → [검증 필요-10].
- exe 를 만드는 도구(PyInstaller/Nuitka 등)는 이 보고서 범위에서 문서를 열지 않았다 → 별도 조사 필요.

### B4. mcpb CLI — 정확한 명령 [S18b]

```
npm install -g @anthropic-ai/mcpb

mcpb validate manifest.json
mcpb validate ./ringpepcert-mcpb

mcpb pack ./ringpepcert-mcpb ringpepcert-0.1.0.mcpb
mcpb info ringpepcert-0.1.0.mcpb
```

- 사용법: `validate <manifest>`, `pack <directory> [output]`, `info <mcpb-file>`, `sign`, `verify`, `unsign`, `init [directory]` [S18b]. `pack` 은 manifest 를 검증하고 개발 파일을 제외하고 최대 압축 zip 을 만든다 [S18b].
- 로컬 사전 테스트(공식 예제 README): `uv sync` → `uv run src/server.py` [S16].
- 서명은 하지 않는다(r1: CLI 2.1.2 서명 관련 이슈 #278/#277/#305).
- `mcpb init` 의 서버 타입 프롬프트에는 "Node.js, Python, or Binary" 만 나온다 [S18b] → uv manifest 는 손으로 작성.

### B5. uv 타입에서 uv/Python 은 누가 제공하나 (Windows)

- 명세: 의존성은 "installed by the host application using UV"; "No user Python installation required"; "Handles compiled dependencies (pydantic, numpy, etc.)" [S14]. README: "Host application manages Python and dependencies automatically" [S17]. 예제 README: "UV runtime lets Claude Desktop automatically manage Python and dependencies … Downloads the correct Python version … Creates an isolated virtual environment … Installs dependencies from pyproject.toml" [S16].
- Desktop v7.37095.0(2026-11-24): Python 데스크톱 확장은 패키지와 다운로드한 Python 을 Claude 데이터 폴더에 보관; "A computer that can't reach a package index or Python downloads can fail to install, reinstall or start such an extension until it reaches them." [S20] → **첫 설치/시작에 네트워크 필수**, 오프라인 PC 는 binary 타입.
- Node.js 는 "Included with Claude Desktop on macOS and Windows" [S27][S17]; uv 바이너리 자체를 Desktop 이 내장하는지 문구로 명시한 문서는 찾지 못했다(위 인용들이 "host 가 uv 로 설치"한다고만 함) → 깨끗한 Windows x64 에서 실측 [검증 필요-1].
- r1 에 기록된 현장 보고(MSIX/PATH, uv 첫 실행 경합, os error 4551) 는 재현 테스트 대상.

### B6. 설치 방법 (Desktop)

- 더블클릭, 드래그 앤 드롭, 또는 "Settings > Extensions > Advanced settings > Install Extension…" [S27].
- 또는 "Settings > Desktop app and select Manage next to Extensions. If your Settings menu has an Extensions row, select that row instead" → `.mcpb` 를 페이지에 끌어놓고 Install, 확인 [S26].
- `.zip` 으로 이름만 바꾼 MCPB 설치는 문서에 없다 → `.mcpb` 확장자로 배포 [검증 필요-13].
- 설정 변경 후 재시작 필요 보고(#304), `$` 포함 값 손상(#258) 은 r1 참조 [검증 필요-11].
- 로그 위치(r1): `%LOCALAPPDATA%\Claude\logs`, `%APPDATA%\Claude\logs\main.log`, MSIX 는 `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude\logs`.
- Chat 에 설치된 데스크톱 확장의 도구가 모델에 어떤 이름으로 보이는지는 문서에 없다 → 스킬/안내문은 접두사 없는 도구 이름으로 서술 [검증 필요-8].

---

## C. Windows 에서 "아무것도 미리 설치하지 않고" 서버 띄우기

| 방식 | 사용자 PC 전제 | 문서가 말하는 것 | 평가 |
|---|---|---|---|
| MCPB uv 타입 (Desktop Chat) | Claude Desktop + 네트워크 | 호스트가 Python/의존성 관리, 사용자 Python 불필요 [S14][S16][S17]; 다운로드 실패 시 시작 불가 [S20] | Chat 용 1순위 |
| MCPB binary (Desktop Chat) | Claude Desktop | "Completely self-contained (no runtime requirements)" [S14] | 오프라인 대안. 서명/차단 실측 필요 |
| plugin + `uv run` (Cowork/Code) | **uv 가 PATH 에 있어야 함** | plugin 서버에 uv/Python 을 제공한다는 문서 없음. uv 는 Python 을 자동 다운로드(`python-downloads` 기본 automatic) [S24] | Code/Cowork 용 1순위(전제: uv 설치 1회) |
| plugin + `uvx` | uv | `uvx`/`uv run`/`npx` 는 디렉터리 심사에서 "package launcher" 로 분류되어 보류 [S19]; 개인 업로드 제한 문구는 없음 | PyPI 게시가 필요해 부적합 |
| plugin + `python -m` / `python script` | Python 3.12–3.14 + 5개 패키지 | 문서상 제공 주체 없음 | 개발용 |
| plugin + 동봉 exe | 없음 | `command` 에 `${CLAUDE_PLUGIN_ROOT}` 사용 가능 [S1]; `bin/` 금지 [S1][S10]; 디렉터리 심사에선 실행파일 보류 [S19] | 업로드 허용 여부·Cowork 실행 위치 실측 필요 |
| plugin 이 `.mcpb` 내장 | (미상) | plugin 의 `mcpServers` 가 `.mcpb` 경로를 받음 [S1][S2]; Cowork/Code 에서 로드 [S11] | uv 타입 번들의 런타임 제공 주체 미상 |

런타임 가용성에 대해 문서가 말하는 것 정리:
- Desktop: Node.js 내장 [S27][S17]; uv 타입은 Desktop 이 Python·패키지를 내려받아 데이터 폴더에 둔다 [S20].
- Claude Code / Cowork 의 plugin 서버: 런타임 제공 언급 없음. 서버는 "command 로 시작"될 뿐이다 [S2][S10]. Claude Code 문서의 예시는 모두 `node` 를 직접 호출한다 [S1][S2].
- MCP 스킬(서버가 스킬을 제공하는 기능, Claude Code v2.1.331+)은 커넥터·Desktop extensions·`claude_desktop_config.json` 서버·클라우드 세션·`claude -p`·Agent SDK 에서 미지원, Team/Enterprise 기본 꺼짐 [S3] → **스킬은 plugin 파일로 배포**하고 이 기능에 의존하지 않는다.
- (참고) 조직 관리형 로컬 stdio 서버의 시작 타임아웃 10→120 s 는 3P 배포판 한정 기록 [S20].

---

## D. Skills

### D1. frontmatter 필드와 한도

Agent Skills 명세 [S23]:

| 필드 | 필수 | 제약 |
|---|---|---|
| `name` | 예 | 1–64자, 소문자 `a-z`·숫자·하이픈만, 하이픈으로 시작/끝 금지, `--` 금지, **부모 디렉터리 이름과 일치** |
| `description` | 예 | 1–1024자, 무엇을/언제 쓰는지 |
| `license` | 아니오 | 라이선스 이름 또는 동봉 파일 참조 |
| `compatibility` | 아니오 | 1–500자 |
| `metadata` | 아니오 | 문자열→문자열 맵 |
| `allowed-tools` | 아니오 | 공백으로 구분한 문자열(실험적) |

- 본문: 형식 제한 없음, `SKILL.md` 는 500줄 미만 권장, 본문 < 5000 토큰 권장, 참조 파일은 스킬 루트 기준 상대경로·1단계 깊이, `scripts/ references/ assets/` 관례 [S23][S22].
- Claude Code 는 추가 필드(`when_to_use, argument-hint, arguments, disable-model-invocation, user-invocable, disallowed-tools, model, effort, context, agent, background, hooks, paths, shell` 등)를 지원하고, 목록에서 `description`+`when_to_use` 는 1,536자에서 잘린다 [S9].
- **Claude Code 밖(claude.ai 스킬 업로드, Skills API)에서는 6개 필드만 허용, 그 외는 하드 오류 `Unexpected key(s) in SKILL.md frontmatter: ...`** [S9]. plugin 업로드 경로에서도 같은 검사가 적용되는지는 문서에 없음 → 6개 필드만 사용 [검증 필요-4].
- "Claude Code reads the frontmatter only when the opening `---` is the file's first line" [S9].
- plugin 스킬 호출 이름: `skills/review/SKILL.md` → `/my-plugin:review` [S2]; 채팅에서는 `/` 입력 후 `plugin-name:skill-name` [S12]. 여기서는 `/ringpepcert:ringpepcert-contact-report`.
- plugin 스킬 본문에서 `${CLAUDE_PLUGIN_ROOT}` 치환 [S9].
- 스킬은 모든 표면에서 로드된다(플랫폼 표) [S11] → Chat 에서는 스킬(plugin) + 도구(MCPB) 조합이 된다.

### D2. 같은 plugin 의 MCP 도구를 스킬에서 가리키는 법

- 권한 규칙·스킬 `allowed-tools`·서브에이전트 `tools`·hook matcher 에서는 **전체 이름** `mcp__plugin_<plugin>_<server>__<tool>` 을 쓴다 [S3].
- 본문에서는 도구의 **짧은 이름**(`validate_case` 등)과 서버 이름을 서술하는 것이 표면 간에 안전하다(Chat 의 데스크톱 확장 도구 이름 규칙이 문서에 없음 [검증 필요-8]; Cowork 의 접두사 규칙도 Claude Code 문서로만 확인됨).
- `allowed-tools` 는 기본 템플릿에서 생략(실험적 필드 [S23], 표면별 이름 상이). Claude Code 전용 빌드에 넣는다면 한 줄:
  `allowed-tools: mcp__plugin_ringpepcert_ringpepcert__validate_case mcp__plugin_ringpepcert_ringpepcert__analyze_case mcp__plugin_ringpepcert_ringpepcert__get_report`

### D3. 템플릿 — `skills/ringpepcert-contact-report/SKILL.md` (전체 파일, BOM 없음, 첫 줄이 `---`)

```markdown
---
name: ringpepcert-contact-report
description: Certify and report peptide-receptor contacts for a cyclic-peptide complex structure with the RingpepCert local tools. Use when the user gives an mmCIF or PDB file (or a folder of predicted models) and asks which peptide residues contact the receptor, asks for a contact probability report, a contact certificate, or says RingpepCert, 고리형 펩타이드 접촉 분석, 접촉 인증, or 접촉 리포트.
license: MIT
compatibility: Needs the RingpepCert local MCP server (installed by this plugin in Claude Code and Cowork on your computer, or as the RingpepCert desktop extension in Claude Desktop chat). Reads structure files from the local disk.
metadata:
  author: ringpepcert
  version: "0.1.0"
---

# RingpepCert contact report

Use the three RingpepCert MCP tools in this order. In Claude Code the full
tool names are `mcp__plugin_ringpepcert_ringpepcert__validate_case`,
`mcp__plugin_ringpepcert_ringpepcert__analyze_case` and
`mcp__plugin_ringpepcert_ringpepcert__get_report`. On other surfaces the same
tools may appear under a different prefix; match on the short names.

## Steps

1. Ask for (or infer from the message) the absolute path of the structure
   file or case manifest. Never guess a path. Paths with spaces or Korean
   characters are fine; pass them unchanged.
2. Call `validate_case` with the manifest path. If the user named the peptide
   chain or receptor chains, pass them; otherwise let the tool detect them and
   repeat back what it detected.
3. If validation fails, show the tool's error code and message and stop. Do
   not try to repair the structure file yourself.
4. Call `analyze_case` with the returned case handle. Keep the returned run id.
5. Call `get_report` with the run id. Use `top_n` between 1 and 25
   (default 10 unless the user asks for more).
6. Present the result as a table: peptide residue, receptor residue, contact
   probability, and any flag the tool returned. State the model version and
   the run id under the table.

## Rules

- Report only numbers that the tools returned. Do not estimate contacts from
  the structure yourself.
- If the RingpepCert tools are not available in this conversation, say so and
  explain how to enable them: in Claude Code or Cowork, check that the
  RingpepCert plugin is enabled and that `uv` is installed; in Claude Desktop
  chat, install the RingpepCert desktop extension.
- Do not write or delete files unless the user asks for an exported report.
```

(도구 인자 이름·반환 필드는 프로젝트 내부 설계 문서(인터페이스 계약, 공개하지 않음)의 계약에 맞춰 최종 조정. 본문에 `$숫자` 표기를 쓰지 않았다 [S22].)

---

## E. [검증 필요] 전체 목록

| # | 항목 | 실기기 테스트 |
|---|---|---|
| 1 | manifest 0.4/uv 타입을 지원하는 최소 Claude Desktop 버전; 깨끗한 Windows x64 에서 Desktop 이 uv·Python 을 실제로 내려받아 실행하는지(uv 내장 여부 포함) | **필요** |
| 2 | Windows Cowork 세션에서 plugin stdio 서버가 호스트에서 도는지 VM 에서 도는지; 거기서 uv/Python/Windows exe 가 쓸 수 있는지; plugin 이 내장한 uv 타입 `.mcpb` 의 런타임 제공 주체 | **필요** |
| 3 | 통합 Chat(“one Claude”)에서 plugin 로컬 서버가 실행되는지 | **필요** |
| 4 | "Upload plugin" 이 스킬 frontmatter 6필드 검사를 하는지, exe 등 바이너리 포함 zip 을 막는지 | **필요** |
| 5 | Cowork 가 `.mcp.json` 의 `${CLAUDE_PLUGIN_DATA}` 를 치환하는지; `userConfig` default 가 있을 때의 Cowork 동작 | **필요** |
| 6 | plugin `userConfig` 에서 `type: directory` + `multiple: true` 가 허용되는지 | `claude plugin validate` 로 확인 가능 |
| 7 | `SKILL.md`·`plugin.json` 의 BOM 영향(문서화된 것은 커넥터 파일 BOM 규칙뿐) | **필요**(간단) |
| 8 | Chat 에 설치된 데스크톱 확장 도구가 모델에 보이는 이름; Cowork 의 plugin 도구 접두사 | **필요** |
| 9 | uv 타입 번들에서 `uv.lock` 이 포함·존중되는지; `[build-system]` 없는 pyproject 로 `src/server.py` 가 패키지를 import 하는지; `compatibility.runtimes.python` 에 복합 범위 허용 여부; 의존성 버전 핀(자리표시자) | 로컬 `uv run` + `mcpb validate` + 기기 |
| 10 | binary 타입: `${__dirname}`(MSIX 포함) 실제 경로, `.exe` 자동 추가와 `platform_overrides` 의 상호작용, 서명 없는 exe 의 SmartScreen/Smart App Control 차단 | **필요** |
| 11 | MCPB `mcp_config.env` 전달(#297) vs args; 빈 `multiple` 값의 확장 결과; `${HOME}` 기본값(#251); `$` 포함 값(#258); 설정 변경 후 재시작(#304); uv 출력의 stdout 오염 여부; `--frozen` 옵션 위치; `PYTHONUTF8` | **필요** |
| 12 | Claude Code CLI 에서 raw `.zip` 영구 설치 명령 부재(문서상 `--plugin-dir`/`--plugin-url`/마켓/skills-dir 만) | 문서 재확인 수준 |
| 13 | `.zip` 이름의 MCPB 설치 가능 여부 | 필요(낮은 우선순위) |
| 14 | 첫 `uv run`(Python+wheel 다운로드) 동안의 시작 타임아웃: Claude Code `MCP_TIMEOUT`, Cowork/Desktop 기본값 | **필요** |
| 15 | Context7 은 uv 문서에만 사용; 플러그인/MCPB/스킬은 공식 원문으로 검증(Context7 미사용) | 해당 없음(고지) |
| 16 | exe 빌드 도구(PyInstaller/Nuitka)와 gemmi/scipy 동봉 가능성 — 이번 실행에서 문서 미확인 | 별도 조사 + 빌드 테스트 |

권장 실기기 테스트 순서(최소 세트): ① plugin zip 을 Desktop 에 업로드 → Cowork(내 컴퓨터) 세션에서 `/mcp` 또는 도구 호출 확인(#2, #4, #5, #14) → ② 같은 zip 을 `claude --plugin-dir` 로 로드(#6, #7) → ③ uv 타입 `.mcpb` 를 깨끗한 Windows 계정의 Desktop Chat 에 설치(#1, #8, #9, #11) → ④ binary `.mcpb`(#10).

---

## F. 출처 목록

- [S1] https://code.claude.com/docs/en/plugins/manifest-reference
- [S2] https://code.claude.com/docs/en/plugins/components
- [S3] https://code.claude.com/docs/en/mcp.md
- [S4] https://code.claude.com/docs/en/plugins/install.md
- [S5] https://code.claude.com/docs/en/plugins/cli-reference.md
- [S6] https://code.claude.com/docs/en/plugins/create.md , https://code.claude.com/docs/en/plugins/publish.md
- [S7] https://code.claude.com/docs/en/plugins/troubleshooting.md
- [S8] https://code.claude.com/docs/en/desktop.md
- [S9] https://code.claude.com/docs/en/skills.md
- [S10] https://claude.com/docs/plugins/build
- [S11] https://claude.com/docs/plugins/platform-support.md
- [S12] https://claude.com/docs/plugins/overview.md
- [S13] https://claude.com/docs/cowork/guide/plugins.md , https://claude.com/docs/cowork/overview.md
- [S14] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/MANIFEST.md
- [S15] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/schemas/mcpb-manifest-v0.4.schema.json
- [S16] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/manifest.json , …/hello-world-uv/README.md , …/hello-world-uv/pyproject.toml
- [S17] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/README.md
- [S18] https://code.claude.com/docs/en/plugins/create-marketplace.md
- [S18b] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/CLI.md
- [S19] https://claude.com/docs/plugins/pre-submission-checklist.md
- [S20] https://claude.com/docs/cowork/changelog.md (Claude Desktop 릴리스 노트: v18.35363.2 2026-12-04, v18.19841.1 2026-12-01, v7.37095.0 2026-11-24, v4.23118.0, v2.2553.0, v1.40609.0, 3P 전용 v1.15200.0 / v1.19367.0)
- [S21] https://claude.com/docs/third-party/claude-desktop/extensions.md
- [S22] https://claude.com/docs/skills/how-to.md
- [S23] https://agentskills.io/specification.md
- [S24] Context7 `/websites/astral_sh_uv` → https://docs.astral.sh/uv/reference/cli/ (`--frozen`, `--locked`), https://docs.astral.sh/uv/reference/settings/ (`python-downloads`), https://docs.astral.sh/uv/concepts/projects/config/ , https://docs.astral.sh/uv/reference/environment/ (`UV_PROJECT_ENVIRONMENT`, `UV_CACHE_DIR`)
- [S25] https://support.claude.com/en/articles/16761823-claude-cowork-and-chat-are-one-claude
- [S26] https://claude.com/docs/connectors/custom/add-unlisted.md
- [S27] https://claude.com/docs/connectors/building/mcpb.md
- [S28] https://raw.githubusercontent.com/modelcontextprotocol/mcpb/main/examples/hello-world-uv/.mcpbignore
- 로컬(읽기 전용): 프로젝트 내부 설계 문서(인터페이스 계약, 공개하지 않음) (도구 계약, stdout/stderr 규칙, 경로 수용 기준), `r1.txt`, 로컬 작업 메모(공개하지 않음) (선행 MCPB 조사: 이슈 #297/#251/#258/#304/#263/#10/#278, gemmi wheel, 로그 경로)
- 열지 않고 검색 발췌만 본 것(사실 근거로 쓰지 않음): GitHub anthropics/claude-code 이슈 #26259, #20377, #27492
