# RingpepCert {{VERSION}} — Codex용 묶음

이 묶음은 RingpepCert 로컬 MCP 서버를 Codex(CLI, IDE 확장, ChatGPT 데스크톱 앱의 Codex 스레드)에
연결하는 데 필요한 파일을 담는다. ChatGPT 웹과 모바일은 로컬 서버에 연결할 수 없으므로 대상이 아니다.

{{BUNDLE_NOTE}}

실제 Codex에서 설치와 실행을 확인한 기록은 아직 없다. 아래 절차는 Codex 문서에서 가져온 것이다.
전체 설치 안내와 확인 상태는 저장소의 `docs/INSTALL.md`에 있다.

## 내용물

| 경로 | 내용 |
|---|---|
| `codex-config.toml` | `config.toml`에 붙여 넣을 `[mcp_servers.ringpepcert]` 블록 |
| `server/` | 서버 실행 파일 묶음: `server.py`, `pyproject.toml`, `.python-version`, `ringpepcert/` |
| `skills/ringpepcert-contact-report/SKILL.md` | 도구 호출 순서와 보고 형식을 적은 스킬 |

## 준비

`uv`가 설치되어 있고 PATH에 있어야 한다. Python은 따로 설치하지 않아도 된다(`uv`가 내려받는다).
첫 실행에는 네트워크가 필요하다. 패키지 버전은 `server/uv.lock`에 적힌 것으로 설치된다.

## 설치

1. 이 압축 파일을 지우지 않을 폴더에 푼다. 새 버전으로 바꿀 때는 옛 폴더를 지우고 같은 자리에 새로
   푼다(덮어써도 새 코드가 돌지만, 새 버전에서 없어진 파일이 남는다).
2. `codex-config.toml`의 `[mcp_servers.ringpepcert]` 블록을 Codex 사용자 설정 파일에 붙여 넣는다.
   Linux·macOS·WSL은 `~/.codex/config.toml`, Windows는 `%USERPROFILE%\.codex\config.toml`이다.
3. 붙여 넣은 블록의 `REPLACE_WITH_ABSOLUTE_PATH`를 압축을 푼 폴더의 절대 경로로 바꾼다.
   Codex는 `~`와 환경변수를 풀어 주지 않는다. 경로를 감싼 작은따옴표(`'...'`)는 그대로 둔다.
   작은따옴표 안에서는 Windows 경로를 탐색기에서 복사한 그대로(`C:\Users\me\ringpepcert-codex`)
   적어도 되고 `/`로 적어도 된다. 큰따옴표로 바꾸면 `\U`, `\t` 같은 글자가 다르게 읽혀서 설정 파일
   전체를 읽지 못하게 된다. 경로에 작은따옴표(`'`)가 들어 있을 때만 큰따옴표를 쓰고 `/`로 적는다.
4. 서버를 터미널에서 한 번 띄워 본다. Python과 패키지를 이때 내려받으므로 Codex의 시작 제한 시간에
   걸리지 않는다. 시작 안내가 나오면 Ctrl+C로 끝낸다.

   ```
   uv run --directory <압축을 푼 폴더의 절대 경로>/server server.py
   ```
5. (선택) `skills/ringpepcert-contact-report` 폴더를 `~/.agents/skills/` 아래로 복사한다.
6. Codex를 다시 시작하고 `/mcp`로 서버가 보이는지 확인한다.

시작 제한 시간(`startup_timeout_sec`)의 기본값은 10초다. 첫 실행은 내려받기 때문에 더 걸릴 수 있어서
블록에서 120초로 늘려 두었다. 도구 호출 제한(`tool_timeout_sec`)은 기본 60초를 300초로 늘려 두었다.

## 허용 폴더

채팅에서 준 경로(입력 폴더와 `output_dir`)는 허용 폴더 안에 있어야 한다. 설정하지 않으면 Downloads,
Documents, Desktop 가운데 실제로 있는 폴더가 허용된다. Windows에서는 세 폴더의 위치를 시스템에서
읽으므로 OneDrive로 옮겨진 바탕 화면과 문서 폴더도 들어간다. 세 폴더가 하나도 없으면(Linux와 WSL에서
흔하다) 어떤 경로도 받지 않으므로 허용 폴더를 직접 정해야 한다.

결과는 입력 폴더 아래 `ringpepcert_out/`에 쓴다. 입력 폴더에 쓸 수 없으면 사용자 홈의
`RingpepCert/runs/`에 쓰고 그 사실을 경고로 알린다. 이 위치는 허용 폴더 밖일 수 있다.

허용 폴더를 정하려면 `codex-config.toml` 아래쪽의 `[mcp_servers.ringpepcert.env]` 예시처럼
`RINGPEPCERT_ALLOWED_DIRS`를 지정한다.

## 쓰는 법

Codex에 입력 폴더의 절대 경로를 주고 분석을 요청한다. 예: "`/home/me/Downloads/case1` 폴더의 입력
파일을 분석해 줘". 결과 폴더의 위치는 도구가 돌려준다. 이 경로가 허용 폴더 안에 있어야 한다.

시험해 볼 입력이 없으면 같은 배포에 있는 `ringpepcert-{{VERSION}}-example-cyc8_demo.zip`(합성 예제)을
허용 폴더에 풀어서 쓴다.
