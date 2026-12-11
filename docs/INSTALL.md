# RingpepCert 설치 안내

2026-12-08 작성, 2026-12-12 고침. 대상 버전은 main 브랜치의 0.2.0.dev0이다. 공개 릴리스 v0.1.0과 다른 점은 바로 아래에 적는다.

이 문서는 RingpepCert를 쓰는 곳(표면)마다 설치 방법을 적는다. 명령에는 근거를 붙였다.

**들어 있는 모델 번들.**

| 버전 | 번들 | 실제 Protenix 예측 폴더를 넣으면 |
|---|---|---|
| 0.2.0.dev0 (main) | 합성 예제 번들 `synthetic-fixture-v1`, B2 기준선 번들 `b2-dev-protenix-v2-v1` | 도구가 조건을 묻는다(4.2절). 수용체의 실험 구조를 주형으로 주었다고 답하면 B2 번들의 확률이 나온다. 그 밖의 답이면 포즈 지지수와 거리만 나온다 |
| 0.1.0 (릴리스) | 합성 예제 번들 `synthetic-fixture-v1`만 | 확률 없이 포즈 지지수와 거리만 나온다. 조건 질문은 나오지 않는다 |

합성 예제 번들의 확률은 손으로 적은 예시 숫자이고 같이 배포하는 합성 예제(4.1절)에만 쓰인다. B2 기준선 번들의 확률은 프로젝트 벤치마크의 DEV 자료로만 보정했고, TEST로 평가하지 않았으며, 라벨 근거가 잠정(`provisional`)이다. 범위와 수치는 [모델 카드](model-cards/b2-dev-protenix-v2-v1.md)에 있다.

- **실행함**: 이 저장소의 개발 환경에서 직접 실행한 명령이다. 환경은 Windows 11의 Python 3.13.5와 Node v24.3.0, WSL2의 Python 3.13.5와 uv 0.6.17이다.
- **조사 기록**: `docs/research-notes/`에 출처와 함께 적힌 명령이다. 이 환경에서 실행하지는 않았다.
- **[검증 필요]**: 문서로도 실행으로도 확인하지 못한 내용이다.

소유자가 실제 기기에 설치해 시험했고 통과했다(2026-12-11, 소유자의 보고. `docs/ROADMAP.md` HC-04). 어느 앱에서 어느 묶음으로 시험했는지는 보고에 없다. 아래 절의 "근거"는 이 저장소의 개발 환경에서 확인한 것이고, 확인된 범위는 12절의 표에 있다. 라이선스는 MIT다(HC-02). 서버가 든 묶음(`.mcpb`, 플러그인 zip, Codex zip)마다 최상위에 루트의 `LICENSE` 파일이 그대로 들어 있고, 두 manifest와 `plugin.json`의 `license` 항목은 `MIT`다.

## 1. 무엇을 설치하는가

| 쓰는 곳 | 파일 | 미리 필요한 것 |
|---|---|---|
| Claude Desktop 채팅 | `ringpepcert-<버전>-uv.mcpb` | Claude Desktop. 첫 시작 때 네트워크 |
| Claude Desktop의 Cowork와 Code 탭, Claude Code CLI | `ringpepcert-<버전>-claude-plugin.zip` | `uv`. 첫 시작 때 네트워크 |
| Codex CLI, Codex IDE 확장, ChatGPT 데스크톱 앱의 Codex 스레드 | `ringpepcert-<버전>-codex.zip` | `uv`. 첫 시작 때 네트워크 |
| 네트워크가 없는 PC의 Claude Desktop 채팅 | `ringpepcert-<버전>-binary-<플랫폼>.mcpb` | 없음. Windows용을 빌드해 세 도구의 호출까지 확인했다. Claude Desktop에 설치해 보지는 않았다(10절) |
| 설치 확인용 입력(어디서나) | `ringpepcert-<버전>-example-cyc8_demo.zip` | 위 가운데 하나가 설치되어 있을 것(4.1절) |

앞의 세 묶음에는 같은 서버 폴더가 들어 있다. 서버는 사용자 컴퓨터에서 돌고 표준 입출력(stdio)으로 말한다. 도구는 `validate_case`, `analyze_case`, `get_report` 세 개다.

서버 폴더에는 `pyproject.toml`과 잠금 파일 `uv.lock`이 같이 들어 있다. `uv`는 잠금 파일에 적힌 패키지 버전을 설치한다. 그래서 어느 날 설치하든 시험에 쓴 것과 같은 버전이 깔린다(2절).

ChatGPT 웹과 모바일은 로컬 서버에 연결하지 못한다. 이 표의 대상이 아니다(조사 기록 `2026-12-07_codex_chatgpt_gemini.md` 0절).

## 2. 배포 파일 만들기

저장소 루트에서 실행한다. 표준 라이브러리만 쓴다. `tomllib`이 있는 Python 3.11 이상이 필요하고, 실행은 Python 3.13.5로 했다.

```
python scripts/build_dist.py --out <출력 폴더>
```

근거: 실행함. Windows와 WSL에서 각각 실행했고 네 파일의 SHA-256이 두 환경에서 같았다(2026-12-09에 0.1.0.dev0, 2026-12-11에 0.1.0, 2026-12-12에 0.2.0.dev0).

- 네 파일이 생긴다: `-uv.mcpb`, `-claude-plugin.zip`, `-codex.zip`, `-example-cyc8_demo.zip`.
- 일부만 만들려면 `--only uv-mcpb`처럼 적는다. 여러 번 적을 수 있다. 값은 `uv-mcpb`, `claude-plugin`, `codex`, `example`, `binary-mcpb`다.
- 출력 폴더에 묶음 파일이 생긴다. 압축 전 폴더는 `<출력 폴더>/staging/<대상>/`에 남는다.
- 스크립트는 파일 이름, 크기, SHA-256을 출력한다.
- 같은 원본이면 언제 어디서 만들어도 파일이 바이트까지 같다. 묶음 속 파일의 날짜는 만든 시각이 아니라 파일 내용에서 계산한 값이다. 그래서 푼 파일의 수정 날짜가 1980~2019년으로 보인다. 정상이다(11.2절에 이유가 있다).

### 2.1 잠금 파일

서버 폴더의 `uv.lock`은 저장소의 `packaging/server-uv.lock`을 그대로 복사한 것이다. 빌드는 다음 두 경우에 멈춘다.

- 잠금 파일이 배포용 `pyproject.toml`과 맞지 않을 때. 프로젝트 버전, 요구 패키지, `requires-python` 가운데 하나라도 다르면 `uv`가 사용자 PC에서 버전을 새로 고른다. 그러면 잠금 파일을 싣는 뜻이 없어진다.
- 잠금 파일에 루트 `uv.lock`(시험을 돌린 환경)에 없는 패키지 버전이 있을 때.

버전을 올렸거나 의존성을 바꿨으면 잠금 파일을 다시 만든다. `uv`와 네트워크가 필요하다.

```
python scripts/build_dist.py --update-lock
```

근거: 실행함(WSL, uv 0.6.17). 이 명령은 임시 폴더에 배포용 `pyproject.toml`을 쓰고 루트 `uv.lock`을 출발점으로 `uv lock`을 돌린다. 결과의 패키지 43개가 모두 루트 `uv.lock`과 같은 버전이었다(2026-12-09의 0.1.0.dev0, 2026-12-11의 0.1.0, 2026-12-12의 0.2.0.dev0에서 모두. 0.2.0.dev0에서는 두 잠금 파일 모두 `ringpepcert`의 버전 줄 하나만 바뀌었다). 2026-12-09(0.1.0.dev0)에 다음도 확인했다. 출발점 없이 새로 풀었을 때는 uvicorn이 0.56.0으로 잡혔다(루트는 0.55.0). 풀어 둔 세 서버 폴더에서 `uv lock --check`가 종료 코드 0을 냈고, `uv run --locked`로 서버가 떴다(12절). 버전, 요구 패키지, `requires-python`을 하나씩 바꾼 폴더에서는 `uv lock --check`가 실패했다.

CI가 쓰는 uv 0.13.13도 uv 0.6.17이 쓴 잠금 파일을 그대로 받아들였다. 2026-12-11(0.1.0)과 2026-12-12(0.2.0.dev0)에 WSL에서 `uvx --from uv==0.13.13 uv lock --check`를 루트와 `staging/` 아래 세 서버 폴더(`uv-mcpb`, `claude-plugin/server`, `codex/server`)에서 돌렸고 모두 종료 코드 0이었다. uv 0.13.13의 `uv run --locked`로 서버를 띄우는 것은 확인하지 못했다. [검증 필요] CI의 `uv run --locked` 시험이 이것을 본다.

`.mcpb`의 선언 파일(manifest)은 아래 명령으로 검사한다.

```
npx -y @anthropic-ai/mcpb@2.1.2 validate <출력 폴더>/staging/uv-mcpb/manifest.json
npx -y @anthropic-ai/mcpb@2.1.2 info <출력 폴더>/ringpepcert-<버전>-uv.mcpb
```

근거: 실행함. `validate`는 `Manifest schema validation passes!`를 출력했다. `info`는 파일 이름과 크기, 그리고 `WARNING: Not signed`를 출력했다. 이 묶음은 서명하지 않는다.

플러그인 폴더는 아래 명령으로 검사한다.

```
claude plugin validate <출력 폴더>/staging/claude-plugin
```

근거: 조사 기록 `2026-12-07_claude_plugin_and_mcpb.md` A10(출처 code.claude.com/docs/en/plugins/cli-reference.md). 이 PC에는 `claude` 명령이 없어서 실행하지 못했다. [검증 필요]

## 3. uv 설치 (플러그인과 Codex에 필요)

플러그인과 Codex 설정은 `uv run`으로 서버를 띄운다. `uv`가 PATH에 있어야 한다. Python은 따로 설치하지 않아도 된다. `uv`가 내려받는다.

Windows:

```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

또는

```
winget install --id=astral-sh.uv  -e
```

Linux와 WSL:

```
curl -LsSf https://astral.sh/uv/install.sh | sh
```

근거: 조사 기록 `2026-12-07_packaging_toolchain.md` 2.2절(출처 uv 문서 `docs/getting-started/installation.md`). 이 환경에서 설치 명령을 실행하지는 않았다.

`.mcpb`(uv 형식)는 Claude Desktop이 Python과 패키지를 관리한다고 문서에 적혀 있다. Desktop이 `uv` 자체를 내장하는지는 문서에서 확인하지 못했다. [검증 필요]

## 4. Claude Desktop 채팅: `.mcpb`

1. Claude Desktop에서 Settings > Extensions > Advanced settings > Install Extension… 을 열고 `ringpepcert-<버전>-uv.mcpb`를 고른다. 파일을 더블클릭하거나 창에 끌어다 놓아도 된다.
2. 메뉴 모양이 다르면 Settings > Desktop app에서 Extensions 옆의 Manage를 누른다. Settings에 Extensions 줄이 있으면 그 줄을 누른다.
3. 설치 화면의 "Allowed folders (optional)"은 비워 두어도 된다. 비우면 Downloads, Documents, Desktop 가운데 실제로 있는 폴더가 허용된다(8절).
4. 첫 시작에는 네트워크가 필요하다. Desktop이 Python과 패키지를 내려받는다. 첫 시작이 제한 시간을 넘겨 실패하면 Claude Desktop을 한 번 다시 시작한다. Desktop의 시작 제한 시간이 얼마인지, 다시 시작하면 내려받기를 이어 가는지는 확인하지 못했다. [검증 필요] 안 되면 11.1절을 본다.
5. 채팅에서 폴더의 절대 경로를 주고 요청한다. 예: "`C:\Users\me\Downloads\case1` 폴더의 입력 파일을 분석해 줘". 처음에는 4.1절의 합성 예제로 확인한다.

근거: 1·2번은 조사 기록 `2026-12-07_claude_plugin_and_mcpb.md` B6(출처 claude.com/docs/connectors/building/mcpb.md, claude.com/docs/connectors/custom/add-unlisted.md). 4번의 내려받기는 같은 기록 B5다. 실제 Desktop에서 이 절차를 실행하지는 않았다.

알아 둘 점:

- 파일 확장자는 `.mcpb`로 둔다. `.zip`으로 바꾼 파일의 설치는 문서에 없다.
- 채팅은 플러그인의 로컬 서버를 쓰지 않는다. 채팅에서 도구를 쓰려면 이 `.mcpb`가 필요하다.
- 조직이 관리하는 배포판에서는 로컬 `.mcpb` 설치가 막혀 있을 수 있다.
- 채팅에서 도구 이름이 어떤 접두사와 함께 보이는지는 문서에 없다. [검증 필요]

### 4.1 설치 확인 (합성 예제)

설치가 되었는지는 같이 배포하는 `ringpepcert-<버전>-example-cyc8_demo.zip`으로 확인한다. 이 예제는 조건을 `case.json`에 적어 두었으므로 질문 없이 끝까지 돈다. `.mcpb`, 플러그인, Codex 어느 쪽으로 설치했든 방법은 같다.

1. 압축 파일을 허용 폴더 안에 푼다. 따로 정하지 않았으면 Downloads에 푼다. `cyc8_demo` 폴더가 생긴다. Windows 탐색기의 "압축 풀기"는 압축 파일 이름과 같은 폴더를 하나 더 만들고 그 안에 `cyc8_demo`를 둔다.
2. 채팅에서 그 폴더의 절대 경로를 주고 요청한다. 예: "`C:\Users\me\Downloads\cyc8_demo` 폴더의 입력 파일을 분석해 줘". 바깥 폴더(압축 파일 이름과 같은 폴더)의 경로를 주어도 된다.
3. 답에서 다음을 확인한다.
   - 맨 앞에 모델 번들이 합성 예제(`synthetic_fixture`)이고 그 확률이 실제 복합체에 대한 근거가 아니라는 안내가 나온다.
   - 후보 잔기쌍 133개가 모두 채점되고 보류된 쌍은 0개다.
   - `p_contact`는 0.02, 0.1, 0.25, 0.45, 0.65, 0.8 가운데 하나다.
   - `cyc8_demo/ringpepcert_out/<run_id>/report.html`의 경로가 나오고 그 파일이 있다.

근거: 실행함. 시험 `tests/e2e/test_bundle_tree.py::test_unzipped_bundle_serves_the_three_tools`가 `.mcpb`와 예제 압축 파일을 풀고, 푼 서버를 MCP stdio 클라이언트로 불러 바깥 폴더 경로로 세 도구를 끝까지 호출한다. 위 숫자(133, 0, 여섯 값)는 그 시험이 도구의 출력과 맞춰 본다. 실제 Claude Desktop의 채팅에서 이 절차를 해 보지는 않았다. [검증 필요]

예제 대신 실제 예측 폴더(예: Protenix 출력)를 주면 0.2.0.dev0에서는 4.2절의 조건 질문이 먼저 나온다. 0.1.0에서는 도구가 `unsupported`를 돌려주고, 이어서 분석하면 확률 없이 포즈 지지수와 거리만 담은 결과(근거 전용 실행)가 나온다. 어느 쪽도 설치가 잘못된 것이 아니다.

### 4.2 조건 질문에 답하기 (0.2.0.dev0)

Protenix 출력 파일에는 예측할 때 엔진에 무엇을 주었는지가 적혀 있지 않다. B2 기준선 번들은 한 조건(`holo_receptor_template_given`)의 예측에만 맞춘 것이므로, 도구는 Protenix 폴더를 받으면 분석 전에 조건을 묻는다(`validate_case`의 `needs_input`, 질문 id `declare_condition`). 도구는 조건을 추측하지 않고, 답이 오기 전에는 사례 핸들을 내지 않는다.

| 답 | 뜻 | 결과 |
|---|---|---|
| `holo_receptor_template_given` | 수용체의 실험 구조(펩타이드가 결합한 holo 형태)를 예측 엔진에 주형(template)으로 주었다 | B2 기준선 번들의 확률이 나온다. 보고서 맨 위에 번들 종류 `baseline_b2_dev`, 라벨 근거 `provisional`, 번들 안내문이 나온다 |
| `unknown` | 주형을 주지 않았거나, 다른 것을 주었거나, 모른다 | 확률 없이 포즈 지지수와 거리만 나온다(근거 전용 실행) |

- 채팅에서는 Claude가 사용자에게 이 질문을 하고 사용자의 답을 도구에 넘긴다. Claude가 스스로 고르면 안 된다. 서버 지침과 스킬이 그렇게 적고 있다.
- 명령줄에서는 `ringpepcert analyze <폴더> --condition holo_receptor_template_given`처럼 `--condition`으로 답한다. 답 없이 부르면 질문을 표준 오류에 적고 종료 코드 2로 끝난다.
- `case.json`을 쓰면 `condition` 칸에 적어 두어 질문을 피할 수 있다.

근거: 실행함. `tests/e2e/test_b2_builtin.py`가 합성 Protenix 배치 예제(`examples/synthetic/protenix_layout_demo`)로 MCP 서버의 질문, 답, 분석, 보고를 끝까지 돌리고, 모든 `p_contact`가 번들의 보정 매듭과 같은지 본다. `tests/e2e/test_cli.py`가 명령줄의 같은 흐름을 본다. 실제 Claude 앱의 채팅에서 이 질문을 받아 보지는 않았다. [검증 필요]

## 5. Claude Desktop의 Cowork와 Code 탭: 플러그인 zip

1. `uv`를 설치한다(3절).
2. Claude Desktop에서 Customize > Plugins를 연다. 사이드바에 Plugins가 보이면 그것을 누른다.
3. Add > Upload plugin을 누르고 `ringpepcert-<버전>-claude-plugin.zip`을 고른다. zip을 풀거나 다시 압축하지 않는다.
4. Cowork에서는 세션이 사용자 컴퓨터에서 돌 때 서버가 로드된다. Code 탭에는 업로드한 플러그인이 `@synced`로 들어온다.
5. 입력 폴더의 절대 경로를 주고 요청한다.

근거: 조사 기록 `2026-12-07_claude_plugin_and_mcpb.md` A6, A9(출처 claude.com/docs/plugins/build, claude.com/docs/plugins/overview.md, claude.com/docs/plugins/platform-support.md). 실제 앱에서 실행하지는 않았다.

알아 둘 점:

- 플러그인에는 스킬 `ringpepcert-contact-report`가 들어 있다. 스킬은 도구 호출 순서와 보고 형식을 정한다.
- WSL 세션에서는 플러그인을 쓸 수 없다(출처 code.claude.com/docs/en/desktop.md).
- `uv`는 첫 시작 때 플러그인 폴더의 `server/` 안에 `.venv`를 만든다. `uv.lock`은 묶음에 들어 있고 바뀌지 않는다(WSL의 `uv run --locked`에서 관찰함). 앱이 설치한 플러그인 폴더에 쓸 수 있는지는 확인하지 못했다. [검증 필요]
- 첫 시작이 느리거나 실패하면 11.1절을 본다.
- Cowork가 서버를 사용자 Windows에서 띄우는지 가상 머신에서 띄우는지는 문서에 없다. [검증 필요]

## 6. Claude Code CLI

한 세션만 쓸 때:

```
claude --plugin-dir ./ringpepcert-<버전>-claude-plugin.zip
```

근거: 조사 기록 `2026-12-07_claude_plugin_and_mcpb.md` A6(출처 code.claude.com/docs/en/plugins/cli-reference.md, "Load a plugin from a directory or .zip archive"). 세션 안에서 `/mcp`로 서버 상태를 본다.

서버만 등록할 때는 zip을 지우지 않을 폴더에 풀고 아래 형태로 등록한다.

```
claude mcp add ringpepcert -- uv run --directory <푼 폴더의 절대 경로>/server server.py
```

근거: `claude mcp add <name> -- <실행 명령>` 구문은 조사 기록 `2026-12-07_mcp_dev_tools.md` 8절(출처 MCP Python SDK v2.3.0 `docs/get-started/real-host.md`)이다. `--` 뒤의 `uv run --directory <폴더> server.py`는 실행함(WSL, 압축을 푼 `.mcpb` 폴더). 두 부분을 합친 전체 명령은 실행하지 못했다. [검증 필요]

허용 폴더를 정하려면 `server.py` 뒤에 폴더 경로를 덧붙인다(8절). Linux와 WSL의 홈에는 Downloads, Documents, Desktop이 없는 일이 흔하다. 그때는 폴더를 꼭 덧붙여야 한다. 덧붙이지 않으면 어떤 경로도 받지 않는다.

등록하기 전에 서버를 터미널에서 한 번 띄워 본다(11.1절). 새 버전으로 바꾸는 방법은 11.2절에 있다.

## 7. Codex CLI, Codex IDE 확장, ChatGPT 데스크톱 앱

1. `uv`를 설치한다(3절).
2. `ringpepcert-<버전>-codex.zip`을 지우지 않을 폴더에 푼다.
3. 묶음의 `codex-config.toml`에 있는 아래 블록을 Codex 사용자 설정 파일에 붙여 넣는다. 설정 파일은 Linux·macOS·WSL에서 `~/.codex/config.toml`, Windows에서 `%USERPROFILE%\.codex\config.toml`이다.

```toml
[mcp_servers.ringpepcert]
command = "uv"
args = ["run", "--directory", 'REPLACE_WITH_ABSOLUTE_PATH/server', "server.py"]
startup_timeout_sec = 120
tool_timeout_sec = 300
enabled = true
```

4. `REPLACE_WITH_ABSOLUTE_PATH`를 압축을 푼 폴더의 절대 경로로 바꾼다. Codex는 `~`와 환경변수를 풀어 주지 않는다. 경로를 감싼 작은따옴표는 그대로 둔다. 작은따옴표 안에서는 Windows 경로를 탐색기에서 복사한 그대로(`C:\Users\me\ringpepcert-codex`) 적어도 되고 `/`로 적어도 된다. 큰따옴표로 바꾸면 안 된다. 큰따옴표 안에서 `\U`는 잘못된 표기라서 설정 파일 전체를 읽지 못하게 되고, `\t`와 `\n`은 오류 없이 다른 글자로 바뀐다. 경로에 작은따옴표(`'`)가 들어 있을 때만 큰따옴표를 쓰고 `/`로 적는다.
5. 서버를 터미널에서 한 번 띄워 본다(11.1절). Python과 패키지를 이때 내려받는다.
6. (선택) `skills/ringpepcert-contact-report` 폴더를 `~/.agents/skills/` 아래로 복사한다.
7. Codex를 다시 시작하고 `/mcp`로 서버를 확인한다.

근거: 조사 기록 `2026-12-07_codex_chatgpt_gemini.md` 1.1–1.3절, 2.7절(출처 learn.chatgpt.com/docs/extend/mcp, learn.chatgpt.com/docs/config-file/config-reference.md, learn.chatgpt.com/docs/build-skills.md). 4번의 따옴표 규칙은 실행함: 자리표시자를 `C:\Users\me\ringpepcert-codex`, `D:\tools\new\ringpepcert`, `C:/Users/...`, 공백이 든 POSIX 경로로 바꾼 블록을 Python `tomllib`으로 읽어 `args`의 경로가 그대로인지 본다(빌드 스크립트의 검사와 시험 `test_codex_config_accepts_a_windows_path`). Codex 자체의 TOML 해석기로는 확인하지 않았다. 실제 Codex에서 실행하지는 않았다.

알아 둘 점:

- Codex의 시작 제한 시간은 기본 10초, 도구 호출 제한은 기본 60초다. 개발 환경에서 `uv run`의 첫 시작은 첫 응답까지 24.2초가 걸렸다(패키지가 이미 캐시에 있던 WSL). 그래서 블록에서 두 값을 늘렸다.
- 설정 파일 대신 명령으로 추가할 수도 있다. 구문은 `codex mcp add <이름> -- <실행 명령>`이다(같은 기록 1.5절). 이 명령에는 제한 시간 옵션이 없다. 추가한 뒤 `config.toml`에 `startup_timeout_sec`와 `tool_timeout_sec`를 직접 적는다.
- ChatGPT 데스크톱 앱에서는 Settings > MCP servers > Add server > STDIO로도 추가한다(같은 기록 1.6절).
- Codex 플러그인 형식의 묶음은 만들지 않았다. 플러그인이 싣는 서버는 시작 제한 시간을 바꾸는 방법이 문서에 없다(같은 기록 2.3절).

## 8. 허용 폴더와 바꾸는 방법

허용 폴더는 채팅에서 준 경로가 있어야 하는 곳이다. 도구에 넘어오는 입력 경로와 `analyze_case`의 `output_dir`이 허용 폴더 안에 있어야 한다. 서버는 채팅 문장에서 온 경로를 그대로 받으므로 이 범위를 둔다.

허용 폴더는 서버가 쓰는 곳 전부를 뜻하지 않는다. 경로를 채팅에서 받지 않고 서버가 스스로 정하는 곳이 따로 있다(9절): 상태 폴더, 입력 폴더에 쓸 수 없을 때의 `<사용자 홈>/RingpepCert/runs`, 환경변수 `RINGPEPCERT_OUTPUT_DIR`로 정한 폴더다. 이 셋은 허용 폴더 밖일 수 있다.

- 아무것도 정하지 않으면 Downloads, Documents, Desktop 가운데 실제로 있는 폴더가 허용된다. 사용자 홈 바로 아래의 세 이름을 보고, Windows에서는 시스템에 등록된 세 폴더의 위치도 읽는다. 그래서 OneDrive 백업으로 `OneDrive\바탕 화면`, `OneDrive\문서`로 옮겨진 폴더도 들어간다.
- 세 폴더가 하나도 없으면 허용 폴더가 비고, 어떤 경로도 받지 않는다. Linux와 WSL의 홈에서 흔하다. 이때는 아래 표의 방법으로 폴더를 정해야 한다.
- 서버는 시작할 때 허용 폴더와 상태 폴더를 표준 오류(로그)에 적는다.
- 허용 폴더 밖의 경로를 주면 도구가 `path_not_allowed` 오류를 돌려준다. 오류의 `hint`에 현재 허용 폴더 목록과 바꿀 설정 이름이 있다.

근거: Windows에서 세 폴더의 위치를 시스템에서 읽는 부분은 `src/ringpepcert/settings.py`의 `default_allowed_roots`에 있고 `tests/unit/test_settings.py`가 본다. 이 PC의 세 폴더는 OneDrive로 옮겨져 있지 않다. 실제로 옮겨진 PC에서는 확인하지 못했다. [검증 필요]

| 설치 형태 | 바꾸는 방법 |
|---|---|
| `.mcpb` (Claude Desktop 채팅) | 확장 설정의 "Allowed folders (optional)"에서 폴더를 고른다. 바꾼 뒤 재시작이 필요하다는 보고가 있다(조사 기록 `2026-12-07_claude_plugin_and_mcpb.md` B6). 설정 화면의 위치와 재시작이 필요한지는 확인하지 못했다. [검증 필요] |
| 플러그인 (Cowork, Code 탭, `--plugin-dir`) | 환경변수 `RINGPEPCERT_ALLOWED_DIRS`에 폴더를 적는다. 여러 개면 Windows는 `;`, 그 밖은 `:`로 나눈다. 앱이 이 환경변수를 서버에 넘기는지는 확인하지 못했다. [검증 필요] |
| `claude mcp add`, Codex | 실행 명령의 `server.py` 뒤에 폴더 경로를 덧붙인다. `--allow-dir <폴더>` 형태도 된다. Codex는 `[mcp_servers.ringpepcert.env]` 표에 `RINGPEPCERT_ALLOWED_DIRS`를 적어도 된다 |

`server.py` 뒤에 폴더를 붙이는 형태는 실행함(WSL의 `uv run`, 그리고 시험 `tests/e2e/test_bundle_tree.py`의 `--allow-dir`). Claude Desktop이 폴더를 고르지 않았을 때 넘기는 글자 `${user_config.allowed_directories}`를 서버가 무시하는 것도 같은 실행에서 확인했다.

## 9. 결과가 쓰이는 곳

| 무엇 | 위치 |
|---|---|
| 실행 폴더(기본) | `<입력 폴더>/ringpepcert_out/<run_id>/` |
| 입력 폴더에 쓸 수 없을 때 | `<사용자 홈>/RingpepCert/runs/<run_id>/`. 허용 폴더 밖일 수 있다. 이때 도구는 결과에 "입력 폴더에 쓸 수 없어 … 에 썼다"는 경고를 넣고 실제 위치를 `run_dir`로 돌려준다 |
| 위치를 정하고 싶을 때 | `analyze_case`의 `output_dir` 인자(채팅에서 온 경로이므로 허용 폴더 안이어야 한다) 또는 환경변수 `RINGPEPCERT_OUTPUT_DIR`(서버를 띄우는 사람이 정하는 값이라 허용 폴더와 무관하다) |
| 상태 폴더(handle과 실행 색인) | Windows `%LOCALAPPDATA%\RingpepCert`, 그 밖은 `$XDG_STATE_HOME/ringpepcert` 또는 `~/.local/state/ringpepcert`. 환경변수 `RINGPEPCERT_STATE_DIR`로 바꾼다 |

실행 폴더에는 `report.html`, `contacts_scored.csv`, `contacts_withheld.csv`, `pair_features.csv`, `result.json`, `summary.json`, `run.json`이 생긴다. 입력 파일은 바뀌지 않는다. 보고서 언어는 한국어가 기본이고 환경변수 `RINGPEPCERT_LANG=en`으로 바꾼다.

## 10. 실행 파일 형식(`binary-mcpb`)

네트워크가 없는 PC를 위한 형식이다. Python과 패키지가 실행 파일 폴더 안에 들어 있어서 첫 시작 때 아무것도 내려받지 않는다. Windows용만 만들어 보았다.

확인한 것(2026-12-09, 버전 0.1.0.dev0의 코드, Windows 11, Python 3.13.5, PyInstaller 6.22.3, pyinstaller-hooks-contrib 2026.11):

- `packaging/pyinstaller/ringpepcert-mcp.spec`이 오류 없이 빌드되었다. 경고는 하나였다: `Hidden import "tzdata" not found`.
- 출력 폴더는 77.7 MB이고 그 안의 `ringpepcert-mcp.exe`는 12.4 MB다.
- 실행 파일을 `C:\Windows\System32`를 작업 폴더로 하고 `--allow-dir <폴더>`를 주어 띄웠다. 서버가 `initialize`(프로토콜 2025-11-25)와 `tools/list`(`validate_case`, `analyze_case`, `get_report`)에 답했다.
- 이름에 공백과 한글이 든 폴더에 복사한 `cyc8_demo`로 세 도구를 차례로 불렀다. `validate_case`는 `supported`, `analyze_case`는 `completed`(번들 `synthetic-fixture-v1`, 종류 `synthetic_fixture`, 후보 133쌍 전부 채점), `get_report`는 상위 접촉과 번들 안내문을 돌려주었다. 실행 폴더에 파일 일곱 개가 생겼다. 서버 로그(표준 오류)에 번들 종류가 남았다.
- 그 출력 폴더를 `scripts/build_dist.py`로 묶어 `ringpepcert-<버전>-binary-win32.mcpb`(36.3 MB)를 만들었고, manifest는 `mcpb validate`를 통과했다.

확인하지 못한 것: 서명 없는 실행 파일을 SmartScreen이나 Smart App Control이 막는지, Windows 밖의 운영체제, 그리고 이 `.mcpb`를 Claude Desktop이 설치하고 띄우는지. [검증 필요]

빌드 순서는 spec 파일의 머리말에 있다. PyInstaller로 폴더형(one-folder) 빌드를 만든 뒤 아래 명령으로 묶는다.

```
python scripts/build_dist.py --only binary-mcpb --binary-dir <PyInstaller 출력 폴더>
```

근거: 실행함(2026-12-09, 0.1.0.dev0, Windows).

## 11. 문제 해결

| 증상 | 할 일 |
|---|---|
| 첫 시작이 시간 초과로 실패한다 | 11.1절의 순서를 따른다. 첫 시작에 Python과 패키지를 내려받는다. 앱을 다시 시작하는 것만으로 풀리는지는 확인하지 못했다 [검증 필요] |
| 도구가 보이지 않는다(Claude Desktop 채팅) | `.mcpb` 확장이 설치되어 켜져 있는지 본다. 플러그인만으로는 채팅에서 도구가 나오지 않는다. 로그에 `uv`를 실행하지 못했다는 줄이 있으면 `uv`를 설치하고(3절) Desktop을 완전히 끝냈다가 다시 시작한다 [검증 필요] |
| 도구가 보이지 않는다(Cowork, Code 탭, Claude Code) | `uv`가 PATH에 있는지 확인한다. `uv`를 방금 설치했으면 앱을 완전히 끝냈다가 다시 시작한다. 이미 떠 있던 앱은 새 PATH를 모른다. Claude Code에서는 `/mcp`로 서버 상태를 보고, 고친 뒤 `/reload-plugins`를 실행한다 |
| `path_not_allowed` | 오류의 `hint`를 따른다. 입력을 허용 폴더로 옮기거나 허용 폴더를 추가한다(8절). 허용 폴더가 하나도 없다고 나오면 폴더를 정해야 한다. Linux와 WSL에서 흔하다 |
| 실제 예측 폴더에서 확률이 나오지 않는다(`unsupported`, 근거 전용 실행) | 0.1.0에서는 정상이다(합성 예제 번들만 들어 있다). 0.2.0.dev0에서는 Protenix-v2 출력이고 조건 질문에 `holo_receptor_template_given`이라고 답했을 때만 확률이 나온다(4.2절). 다른 엔진, 다른 조건, `unknown`은 근거 전용 실행이 정상이다 |
| 새 버전을 풀었는데 옛 버전 번호가 보인다 | 11.2절을 본다 |
| `needs_input` | 도구가 돌려준 질문에 답한다. 사슬 역할이나 사례 이름을 묻는다. 조건을 제한한 모델 번들이 설치돼 있으면 예측 엔진에 무엇을 주었는지(조건)도 묻는다. 0.2.0.dev0에서는 내장 B2 번들 때문에 Protenix 폴더마다 조건 질문이 나온다(4.2절). 0.1.0에서는 나오지 않는다 |
| 결과 폴더를 만들지 못한다(`output_not_writable`) | `output_dir`에 쓸 수 있는 허용 폴더를 준다 |
| 플러그인 업로드가 거부된다 | 받은 zip을 그대로 올린다. 다시 압축하면 `.claude-plugin/plugin.json`이 zip 최상위에서 벗어날 수 있다 |
| 설정 파일을 고친 뒤 서버가 로드되지 않는다 | 파일이 BOM 없는 UTF-8인지 확인한다. Windows PowerShell 5.1의 `>`와 `Out-File`은 BOM을 붙일 수 있다 |
| Codex에서 서버 시작이 실패한다 | `startup_timeout_sec`가 120인지, `args`의 경로가 절대 경로인지 확인한다 |

로그 위치(조사 기록 `2026-12-07_claude_plugin_and_mcpb.md` B6, A6. 이 PC에서 확인하지는 않았다):

- Claude Desktop(Windows): `%LOCALAPPDATA%\Claude\logs`, `%APPDATA%\Claude\logs\main.log`
- Claude Desktop(Windows, MSIX 설치): `%LOCALAPPDATA%\Packages\Claude_pzs8sxrjxfjjc\LocalCache\Roaming\Claude\logs`
- Claude Code: `claude --debug`로 시작하면 `~/.claude/debug/<id>.txt`

서버는 표준 출력에 프로토콜 메시지만 쓴다. 서버의 안내와 오류는 표준 오류로 나가고 위 로그에 남는다. `uv`가 내려받기나 설치에 실패했을 때의 오류 문장도 표준 오류로 나간다.

### 11.1 첫 시작

첫 시작에는 `uv`가 Python 3.13과 패키지 약 40개를 내려받는다. 앱이 서버 시작을 기다리는 시간보다 오래 걸리면 앱은 실패로 본다. 아래 순서로 푼다.

1. 서버를 터미널에서 한 번 띄운다. 플러그인 zip, `claude mcp add`, Codex처럼 `uv run`으로 서버를 띄우는 설치에 쓴다. 내려받기가 앱의 제한 시간 밖에서 끝난다.

   ```
   uv run --directory <푼 폴더의 절대 경로>/server server.py
   ```

   `RingpepCert MCP server … on stdio`, `allowed folders: …`, `state folder: …` 세 줄이 나오면 Ctrl+C로 끝낸다. 그 뒤로는 앱이 띄울 때 내려받을 것이 없다. 근거: 실행함(WSL, uv 0.6.17, 패키지가 캐시에 있는 상태). `.venv`를 새로 만들고 패키지 39개를 설치한 뒤 서버가 떴다. 캐시가 빈 PC에서 걸리는 시간은 재지 못했다. [검증 필요]

   앱이 설치한 플러그인(Upload plugin)은 폴더 위치를 앱이 정하므로 이 명령을 그대로 쓸 수 없다. 같은 zip을 아무 폴더에나 한 벌 풀어 이 명령을 한 번 돌려 두면 `uv`의 캐시에 Python과 패키지가 들어간다. 앱이 띄울 때 그 캐시가 쓰이는지는 확인하지 못했다. [검증 필요]
2. `uv`를 방금 설치했으면 앱을 완전히 끝냈다가 다시 시작한다. 이미 떠 있던 앱은 새 PATH를 보지 못한다.
3. Claude Code: 서버 시작 제한은 환경변수 `MCP_TIMEOUT`으로 늘린다. 시작에 실패한 플러그인 stdio 서버는 15분 동안 다시 띄우지 않는다고 조사 기록에 있다(`2026-12-07_claude_plugin_and_mcpb.md` A8의 6번). 그러면 바로 다시 시작해도 서버가 뜨지 않는다. 1번을 먼저 하고 기다렸다가 다시 시작한다. 이 PC에 Claude Code가 없어서 둘 다 확인하지 못했다. [검증 필요]
4. Codex: 블록의 `startup_timeout_sec = 120`이 들어갔는지 본다. 기본값은 10초다(7절).
5. Claude Desktop의 `.mcpb`: Desktop이 `uv`를 내장하는지 문서에서 확인하지 못했다. 로그에 `uv`를 찾지 못했다는 줄이 있으면 `uv`를 설치하고(3절) Desktop을 다시 시작한다. [검증 필요]
6. 네트워크: `uv`가 닿아야 하는 곳은 패키지 색인 `pypi.org`, 패키지 파일 `files.pythonhosted.org`, 그리고 Python을 내려받는 `github.com`(astral-sh/python-build-standalone의 릴리스)과 그 파일 서버다. 프록시 뒤에서는 환경변수 `HTTPS_PROXY`를 정한다. 앱이 띄운 서버에 이 환경변수가 넘어가는지는 앱마다 다르다. 터미널에서 1번을 먼저 해 두면 앱은 내려받을 것이 없다. 호스트 이름과 프록시 변수는 `uv` 문서를 다시 확인하지 않고 적었다. [검증 필요]
7. Windows on ARM: 잠금 파일의 gemmi 0.7.5에는 `win_amd64` 휠만 있고 `win_arm64` 휠이 없다. ARM용 Python에서는 `uv`가 원본 묶음(sdist)을 빌드하려 하고, C++ 컴파일러가 없으면 실패한다. 해 보지 않았다. [검증 필요]

### 11.2 새 버전으로 바꾸기

- `.mcpb`와 앱에 올린 플러그인: 앱에서 새 파일을 설치한다. 앱이 옛 폴더를 어떻게 다루는지는 확인하지 못했다. [검증 필요]
- 손으로 푼 폴더(`claude mcp add`, Codex): 옛 폴더를 지우고 같은 경로에 새로 푼다. 설정 파일의 경로는 그대로 둔다. `server/.venv`는 `uv`가 다시 만든다.
- 옛 폴더 위에 덮어 풀어도 새 코드가 돈다. Python은 `.py` 파일의 수정 시각과 크기가 캐시(`__pycache__`)에 적힌 값과 같으면 캐시를 쓴다. 묶음 속 파일의 시각이 모두 같은 날짜면 크기가 같은 새 파일(버전 번호의 끝자리만 바뀐 `__init__.py` 등)이 옛 캐시로 돌게 된다. 그래서 묶음은 파일마다 내용에서 계산한 시각을 싣는다. 내용이 바뀐 파일은 시각도 바뀐다. 다만 덮어 풀면 새 버전에서 없어진 파일이 남으므로 지우고 푸는 쪽을 권한다.

근거: 실행함. 시험 `test_regression_update_in_place_runs_new_code`가 한 글자만 다른(크기가 같은) 두 버전을 묶고, 압축에 적힌 시각을 파일에 준 채 덮어 푼 뒤 새 값이 나오는지 본다. 같은 시험이 모든 파일에 같은 시각을 주는 옛 방식에서는 옛 값이 나온다는 것도 보인다. `unzip`, PowerShell `Expand-Archive`, 탐색기로 직접 풀어 보는 확인은 검토 때 옛 방식에 대해서만 했다(옛 값이 나왔다). 새 방식으로 그 도구들을 써 본 것은 아니다. [검증 필요]

## 12. 확인된 것 / 실기기 확인이 필요한 것

확인은 이 저장소의 개발 환경에서 했다. 2026-12-08과 2026-12-09에는 버전 0.1.0.dev0으로 했고, 2026-12-11에 0.1.0으로, 2026-12-12에 0.2.0.dev0으로 묶음 만들기, 시험 전체(WSL과 Windows), uv manifest의 `mcpb validate`, 잠금 파일 검사를 다시 했다. 0.2.0.dev0에서는 DEV 사례 하나의 Protenix 출력 폴더로 조건 질문 → `holo_receptor_template_given` → 분석 → 보고를 MCP 클라이언트로 끝까지 돌렸고, 후보 237쌍이 모두 B2 번들로 채점되었으며 모든 `p_contact`가 번들의 보정 매듭과 같았다(로컬 확인. 원자료는 공개하지 않는다). 실행 파일 형식(10절)과 `uv run` 시작은 0.1.0.dev0에서만 확인했다. 실기기는 실제 Claude Desktop, Claude Code, Codex가 설치된 사용자 PC를 말한다. 첫 줄(HC-04)만 개발 환경의 확인이 아니라 소유자의 보고다.

| 항목 | 확인된 것 | 실기기 확인이 필요한 것 |
|---|---|---|
| 실기기 설치 시험(HC-04) | 소유자가 실제 기기에 설치해 시험했고 통과했다(2026-12-11, 소유자의 보고) | 보고에 없는 것: 어느 앱(Claude Desktop, Cowork, Claude Code, Codex)에서 어느 묶음으로 시험했는지. 아래 줄의 오른쪽 칸은 개발 환경에서 확인하지 못한 항목이다 |
| 묶음 만들기 | `scripts/build_dist.py`가 Windows와 WSL에서 네 파일을 만들었고 SHA-256이 같았다(0.1.0과 0.2.0.dev0에서도 같았다). 두 번 만들어도 같았다(시험이 본다). 서버가 든 묶음의 최상위 `LICENSE`가 루트 파일과 바이트까지 같다(시험이 본다. 실행 파일 형식은 실행 파일 자리에 대용 파일을 둔 묶음으로 본다) | 없음 |
| 잠금 파일 | `packaging/server-uv.lock`의 패키지 43개가 루트 `uv.lock`과 같은 버전이다(빌드와 시험이 본다). 풀어 둔 세 서버 폴더에서 `uv lock --check`가 통과했다(WSL, uv 0.6.17). uv 0.13.13의 `uv lock --check`도 루트와 `staging/`의 세 서버 폴더에서 통과했다(WSL, 2026-12-11의 0.1.0과 2026-12-12의 0.2.0.dev0) | Windows의 `uv` |
| `.mcpb` 선언 파일 | `mcpb validate` 2.1.2가 uv manifest와 binary manifest를 통과시켰다(0.1.0에서도 같았다. 이때 binary manifest는 실행 파일 자리에 대용 파일을 두고 만들었다). 0.2.0.dev0에서는 uv manifest만 다시 확인했다. `mcpb info`가 만든 파일을 읽었다(0.1.0.dev0) | Claude Desktop이 manifest 0.4의 uv 형식을 설치하고 실행하는지, 필요한 최소 Desktop 버전. Desktop이 버전 `0.1.0`을 어떻게 비교하는지 |
| 묶음 안의 서버 | 압축을 푼 `.mcpb` 폴더에서 `python server.py --allow-dir <폴더>`를 다른 작업 폴더에서 띄웠다. MCP stdio 클라이언트로 도구 세 개를 확인했고, 풀어 둔 예제 압축 파일로 `validate_case` → `analyze_case` → `get_report`를 끝까지 호출했다(`tests/e2e/test_bundle_tree.py`, WSL과 Windows) | CI의 windows-latest 작업(CI는 아직 돌지 않았다) |
| 설치 확인용 예제 | 예제 압축 파일의 내용이 `examples/synthetic/cyc8_demo`와 바이트까지 같다. 위 시험에서 후보 133쌍이 모두 채점되었다 | 실제 앱의 채팅에서 4.1절을 따라 해 보기 |
| `uv run` 시작 | WSL의 uv 0.6.17로 `uv run --locked --directory <푼 폴더> server.py "${user_config.allowed_directories}" <폴더>`를 실행했다. `.venv`가 생기고 패키지 39개가 설치되었고 서버가 도구 세 개를 내놓았다. `uv.lock`은 바뀌지 않았다(시험 `test_uv_run_starts_the_locked_server`, 환경변수 `RINGPEPCERT_TEST_UV_RUN=1`일 때만 돈다) | Windows에서의 `uv run`(이 PC의 Windows에는 uv가 없다. CI가 맡는다). Desktop이 uv와 Python을 내려받는 과정. 패키지 캐시가 없는 PC의 첫 시작 시간 |
| 허용 폴더 | 인자로 준 폴더가 허용 폴더가 되는 것, 치환되지 않은 `${user_config.allowed_directories}`가 무시되는 것 | Desktop 설정 화면에서 폴더를 여러 개 골랐을 때 인자로 넘어오는 모양. 설정 변경 뒤 재시작이 필요한지. OneDrive로 옮겨진 바탕 화면과 문서 폴더가 실제로 허용되는지 |
| Claude 플러그인 | zip 배치 규칙(최상위 `bin/` 없음, BOM 없음, 스킬 머리말 필드와 YAML로 읽히는 설명)을 빌드 스크립트와 시험이 검사한다 | `claude plugin validate`(이 PC에 `claude` 명령 없음). Upload plugin 통과 여부. Cowork와 Code 탭에서 서버가 뜨는지. 플러그인 폴더에 `.venv`를 만들 수 있는지 |
| Claude Code CLI | 없음 | `claude --plugin-dir`, `claude mcp add` 전체 명령. `MCP_TIMEOUT`과 15분 건너뛰기 |
| Codex | 설정 블록이 TOML로 읽히고, Windows 경로를 붙여 넣어도 읽힌다(Python `tomllib`) | Codex CLI, IDE 확장, ChatGPT 데스크톱 앱에서의 등록과 실행 전부 |
| 덮어 풀어 새 버전으로 바꾸기 | 압축에 적힌 시각을 파일에 준 채 덮어 풀면 새 코드가 돈다(시험, WSL과 Windows) | `unzip`, `Expand-Archive`, 탐색기로 직접 풀었을 때 |
| 실행 파일 형식 | PyInstaller 빌드(Windows), 실행 파일에서 `initialize`, `tools/list`, `validate_case` → `analyze_case` → `get_report`(10절). 실제 실행 파일을 담은 `.mcpb`의 생성과 manifest 검사 | 서명 없는 실행 파일의 차단 여부, 다른 운영체제, 실행 파일을 담은 `.mcpb`의 설치 |
| Windows on ARM | 없음. 잠금 파일에 gemmi의 `win_arm64` 휠이 없다 | 전부 |
| macOS | 없음 | 전부 |
| CI | `.github/workflows/ci.yml`이 YAML로 읽힌다(PyYAML 6.0.2). 풀어 둔 서버 폴더가 저장소 폴더 아래에 있어도 `uv lock --check`가 그 폴더의 프로젝트를 본다(uv 0.6.17) | GitHub에서의 실행(공개 저장소 https://github.com/dhkwnr97/RingpepCert 를 만든 뒤. HC-05). CI가 쓰는 uv 0.13.13에서의 `uv run --locked` |
