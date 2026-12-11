# RingpepCert {{VERSION}} — Claude 플러그인

고리형 펩타이드-수용체 복합체의 예측 포즈 다섯 개를 읽고, 펩타이드 잔기와 수용체 잔기 쌍마다 그 접촉이
실험 구조에서도 보일 확률을 보고한다. 계산은 전부 사용자 컴퓨터에서 한다.

{{BUNDLE_NOTE}}

실제 Claude 앱에서 설치와 실행을 확인한 기록은 아직 없다. 전체 설치 안내와 확인 상태는 저장소의
`docs/INSTALL.md`에 있다.

## 내용물

| 경로 | 내용 |
|---|---|
| `.claude-plugin/plugin.json` | 플러그인 정보 |
| `.mcp.json` | 로컬 MCP 서버 실행 설정 (`uv run`) |
| `skills/ringpepcert-contact-report/SKILL.md` | 도구 호출 순서와 보고 형식을 적은 스킬 |
| `server/` | 서버 실행 파일 묶음: `server.py`, `pyproject.toml`, `.python-version`, `ringpepcert/` |

## 준비

`uv`가 설치되어 있고 PATH에 있어야 한다. Python은 따로 설치하지 않아도 된다(`uv`가 내려받는다).
첫 실행에는 네트워크가 필요하다. 패키지 버전은 `server/uv.lock`에 적힌 것으로 설치된다.

## 어디서 동작하는가

- Claude Code와 Claude Desktop의 Code 탭: 스킬과 서버가 함께 로드된다.
- Cowork: 세션이 사용자 컴퓨터에서 돌 때 서버가 로드된다.
- Claude Desktop의 일반 채팅: 플러그인의 로컬 서버는 로드되지 않는다. 채팅에서는 `.mcpb` 확장을 설치한다.

## 허용 폴더

채팅에서 준 경로(입력 폴더와 `output_dir`)는 허용 폴더 안에 있어야 한다. 설정하지 않으면 Downloads,
Documents, Desktop 가운데 실제로 있는 폴더가 허용된다. Windows에서는 세 폴더의 위치를 시스템에서
읽으므로 OneDrive로 옮겨진 바탕 화면과 문서 폴더도 들어간다. 세 폴더가 하나도 없으면(Linux와 WSL에서
흔하다) 어떤 경로도 받지 않으므로 허용 폴더를 직접 정해야 한다.

결과는 입력 폴더 아래 `ringpepcert_out/`에 쓴다. 입력 폴더에 쓸 수 없으면 사용자 홈의
`RingpepCert/runs/`에 쓰고 그 사실을 경고로 알린다. 이 위치는 허용 폴더 밖일 수 있다.

허용 폴더를 정하려면 환경변수 `RINGPEPCERT_ALLOWED_DIRS`에 폴더 목록을 적는다(구분자는 Windows `;`,
그 밖은 `:`).

## 쓰는 법

입력 폴더의 절대 경로를 주고 분석을 요청한다. 예: "`C:\Users\me\Downloads\case1` 폴더의 입력 파일을
분석해 줘". 결과 폴더의 위치는 도구가 돌려준다.

시험해 볼 입력이 없으면 같은 배포에 있는 `ringpepcert-{{VERSION}}-example-cyc8_demo.zip`(합성 예제)을
허용 폴더에 풀어서 쓴다.
