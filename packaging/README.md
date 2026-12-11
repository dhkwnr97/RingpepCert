# packaging

배포 묶음의 원본 틀이 있는 폴더다. 묶음은 `scripts/build_dist.py`가 이 틀과 `src/ringpepcert`,
루트 `pyproject.toml`에서 만든다. 여기의 파일을 그대로 설치하지 않는다. 설치 방법과 확인 상태는
`docs/INSTALL.md`에 있다.

```
python scripts/build_dist.py --out <출력 폴더>
python scripts/build_dist.py --update-lock      # server-uv.lock 다시 쓰기
```

| 경로 | 쓰임 |
|---|---|
| `mcpb-uv/manifest.template.json` | Claude Desktop 확장(`.mcpb`, uv 형식)의 manifest 틀 |
| `mcpb-binary/manifest.template.json` | 실행 파일 형식 `.mcpb`의 manifest 틀. Windows 기준이며 빌드 때 플랫폼에 맞게 바뀐다 |
| `claude-plugin/plugin.template.json` | 플러그인의 `.claude-plugin/plugin.json` 틀 |
| `claude-plugin/mcp.template.json` | 플러그인의 `.mcp.json` 틀 |
| `claude-plugin/README.template.md` | 플러그인 zip에 넣는 README 틀 |
| `codex/config.template.toml` | Codex `config.toml`에 붙여 넣을 블록 |
| `codex/README.template.md` | Codex zip에 넣는 README 틀 |
| `skill/ringpepcert-contact-report/SKILL.md` | 스킬의 유일한 원본. 플러그인 zip과 Codex zip에 같은 파일이 들어간다 |
| `example/README.template.md` | 합성 예제 압축 파일(`-example-cyc8_demo.zip`)에 넣는 README 틀. 예제 파일 자체는 `examples/synthetic/cyc8_demo`에서 가져온다 |
| `server-uv.lock` | 서버 폴더에 `uv.lock`으로 들어가는 잠금 파일. 손으로 고치지 않는다. `python scripts/build_dist.py --update-lock`이 다시 쓴다(`uv`와 네트워크 필요) |
| `pyinstaller/ringpepcert-mcp.spec`, `pyinstaller/entry_mcp.py` | 실행 파일 빌드 설정. Windows에서 한 번 빌드해 시작을 확인했다(spec 머리말과 `docs/INSTALL.md` 10절) |

틀을 고칠 때 지킬 것:

- JSON 틀의 `"version": "0.0.0"`과 스킬의 `version: "0.0.0"`은 자리표시자다. 빌드가 `pyproject.toml`의
  버전으로 바꾼다. README 틀에서는 `{{VERSION}}`을 쓴다.
- 빌드는 내장 번들 종류의 집합에 맞는 영어 문장을 manifest, 플러그인, 스킬의 설명 끝에 붙이고, README 틀
  세 개(플러그인, Codex, 예제)의 `{{BUNDLE_NOTE}}`를 같은 뜻의 한국어 문장으로 바꾼다. 문장은
  `scripts/build_dist.py`의 `BUNDLE_STATE_TEXTS`에 있다. 합성 예제만 있으면 "합성 예제 번들만 들어 있다",
  합성 예제와 B2 기준선 번들(`baseline_b2_dev`)이 있으면 "실제 예측의 확률은 B2 기준선 번들에서만 나온다"와
  그 범위다(0.2.0.dev0). 틀에 이 문장을 직접 적지 않는다. 문장이 없는 종류 집합이면 빌드가 멈춘다.
- 스킬의 `description`과 `compatibility`는 따옴표 없는 YAML 값이다. 값 안에 `: `(쌍점과 빈칸)이나 ` #`을 쓰지
  않는다. 빌드가 검사한다.
- Codex 틀의 경로는 작은따옴표 문자열로 둔다. 큰따옴표 안에서는 Windows 경로의 `\`가 다른 글자로 읽힌다.
  빌드가 Windows 경로를 넣어 보고 검사한다.
- 의존성이나 버전을 바꾸면 `server-uv.lock`을 다시 만든다. 맞지 않으면 빌드가 멈추고 방법을 알려 준다.
- 모든 파일은 BOM 없는 UTF-8, 줄바꿈 `\n`이다. 빌드가 검사하고 어기면 멈춘다.
- 라이선스는 MIT다. 두 manifest와 `plugin.json`의 `license` 값은 빌드가 루트 `pyproject.toml`의 `license`에서
  가져와 넣는다. 틀에는 `license`를 적지 않는다. 적으면 빌드가 멈춘다. 스킬 머리말의 `license:` 줄은
  `pyproject.toml`의 값과 같아야 한다. 빌드가 검사한다.
- 루트 `LICENSE` 파일은 서버가 든 묶음(`.mcpb` 두 종류, 플러그인 zip, Codex zip)의 최상위에 그대로 복사된다.
  예제 zip에는 넣지 않는다. `pyproject.toml`에 `license`가 없거나 `LICENSE` 파일이 없으면 빌드가 멈춘다.
- 스킬 머리말에는 `name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools`만 쓸 수 있다.
  본문에 `$` 뒤에 숫자가 오는 표기를 쓰지 않는다.
- manifest의 도구 이름은 `validate_case`, `analyze_case`, `get_report` 순서로 둔다.
