# RingpepCert

고리형 펩타이드–수용체 복합체의 예측 구조 다섯 개(포즈)를 받아, 펩타이드 잔기와 수용체 잔기의 쌍마다 **"이 접촉이 실험 구조에서도 관찰될 확률"**을 표로 내는 도구다. 예측 엔진은 Protenix-v2, 수용체 실험 구조를 템플릿으로 준 조건을 대상으로 설계했다.

계산은 Python 코어 패키지 하나가 맡는다. 명령줄(CLI)과 MCP 서버는 그 코어를 부르는 얇은 껍질이라서, 어느 쪽으로 실행해도 같은 숫자가 나온다.

> **현재 상태 (main 브랜치 0.2.0.dev0, 2026-12-12).** 모델 번들이 두 개 들어 있다. 실제 자료로 적합한 RingpepCert 모델은 아직 없다.
>
> - **합성 예제 번들** `synthetic-fixture-v1`(`synthetic_fixture`). 함께 들어 있는 합성 예제 입력에만 쓰인다. 확률은 손으로 적은 예시 숫자이며 어떤 실제 복합체에 대한 근거도 아니다.
> - **B2 기준선 번들** `b2-dev-protenix-v2-v1`(`baseline_b2_dev`). 수용체의 실험 구조를 주형(template)으로 주고 만든 Protenix-v2 예측에 쓰인다. 다섯 포즈 가운데 4.5 Å 안에 든 포즈 수를 프로젝트 벤치마크의 **DEV 자료로만 보정**한 확률이다. **TEST로 평가하지 않았고**, 라벨 근거는 **잠정(`provisional`)**이다. 자세한 내용은 [모델 카드](docs/model-cards/b2-dev-protenix-v2-v1.md)에 있다.
>
> 실제 Protenix 출력 폴더를 분석하면 도구가 먼저 **예측 엔진에 무엇을 주었는지** 묻는다(`declare_condition`). Protenix 파일에는 이 정보가 없고 도구는 추측하지 않는다. 수용체의 실험 구조(holo 형태)를 주형으로 주었다고 답하면(`holo_receptor_template_given`) B2 번들의 확률이 나온다. 아니라고 하거나 모른다고 답하면(`unknown`) **확률 없이** 포즈 지지수와 거리만 나온다(근거 전용 실행). 다른 엔진의 출력도 근거 전용 실행이다. 화면, 로그, 보고서 맨 위에 번들 종류, 라벨 근거, 번들 안내문이 표시된다.
>
> 릴리스 v0.1.0에는 합성 예제 번들만 들어 있다. 그 버전에서는 실제 예측 폴더에 확률이 나오지 않는다.

## 시연 경로

1. 릴리스에서 `ringpepcert-<버전>-uv.mcpb` 파일 하나를 받는다.
2. Claude Desktop의 Settings > Extensions에서 그 파일을 설치한다.
3. 채팅에 폴더의 절대 경로를 넣어 요청한다. 예: "`C:\Users\me\Downloads\cyc8_demo` 폴더의 입력 파일을 분석해 줘". 이 `cyc8_demo` 폴더는 같은 릴리스의 `ringpepcert-<버전>-example-cyc8_demo.zip`을 Downloads에 풀면 생기는 합성 예제다.
4. Claude가 도구 세 개(`validate_case` → `analyze_case` → `get_report`)를 차례로 부르고, 결과 파일의 위치와 상위 접촉, 보류 사유, 해석과 한계를 보고한다.
5. (0.2.0.dev0부터) 실제 Protenix 출력 폴더를 주면 Claude가 중간에 "예측할 때 수용체의 실험 구조를 주형으로 주었는가"를 묻는다. 사용자가 답한 대로 도구에 넘기고(`holo_receptor_template_given` 또는 `unknown`), 답에 따라 B2 기준선 번들의 확률 또는 근거 전용 결과가 나온다. 명령줄에서는 `--condition holo_receptor_template_given` 또는 `--condition unknown`으로 답한다.

릴리스 파일은 다섯 개다. `-uv.mcpb`(Claude Desktop 채팅, 첫 시작 때 Python과 패키지를 내려받는다), `-binary-win32.mcpb`(네트워크 없이 쓰는 Windows용 실행 파일 형식), `-claude-plugin.zip`(Cowork와 Code 탭, Claude Code), `-codex.zip`(Codex, ChatGPT 데스크톱 앱), `-example-cyc8_demo.zip`(합성 예제 입력)이다.

설치 절차와 다른 실행 환경(Claude의 Cowork와 Code 탭, Claude Code CLI, Codex, ChatGPT 데스크톱 앱), 그리고 무엇이 실제 기기에서 확인됐고 무엇이 아직인지는 [설치 안내](docs/INSTALL.md)에 있다. 소유자가 실제 기기에 설치해 시험했고 통과했다(2026-12-11, 소유자의 보고. [로드맵](docs/ROADMAP.md)의 HC-04).

## 입력

폴더 하나다. 두 가지 형태를 받는다.

| 형태 | 내용 |
|---|---|
| Protenix 출력 폴더 | `<이름>/seed_<n>/predictions/<이름>_sample_0.cif` … `_sample_4.cif`와 같은 폴더의 `<이름>_summary_confidence_sample_<k>.json`. 폴더를 그대로 가리키면 도구가 파일을 찾는다 |
| 입력 목록 파일 | 폴더에 `case.json`을 두고 포즈 다섯 개, 예측 엔진, 조건, 사슬 역할, 고리 폐환을 직접 적는다. 형식은 [예제](examples/synthetic/cyc8_demo/case.json)를 본다 |

지키는 규칙:

- 포즈는 정확히 다섯 개여야 한다. 모자라거나 넘치면 멈추고 이유를 알린다.
- 어느 사슬이 펩타이드이고 어느 사슬이 수용체인지는 입력에 적힌 대로 쓴다. 적혀 있지 않으면 파일에 선언된 공유 결합과 사슬 길이로 추정하고, 추정했다는 사실을 결과에 남긴다. 모호하면 추정하지 않고 되묻는다.
- 공유 결합은 파일(`_struct_conn`)이 선언한 것만 쓴다. 원자가 가깝다는 이유로 결합을 만들어 내지 않는다.
- 입력 파일은 읽기만 한다. MCP 서버는 허용 폴더 안의 경로만 받는다. 기본 허용 폴더는 사용자의 Downloads, Documents, Desktop 가운데 실제로 있는 폴더다.

## 출력

기본 위치는 `<입력 폴더>/ringpepcert_out/<run_id>/`다. 입력 폴더에 쓸 수 없으면 `<사용자 홈>/RingpepCert/runs/<run_id>/`에 쓴다.

| 파일 | 내용 |
|---|---|
| `report.html` | 사람이 읽는 보고서. 맨 위에 번들 종류와 안내문 |
| `contacts_scored.csv` | 확률이 있는 잔기쌍. `p_contact`, 포즈 지지수, 거리 |
| `contacts_withheld.csv` | 확률을 내지 않은 잔기쌍과 사유 코드 |
| `pair_features.csv` | 모든 후보 잔기쌍의 포즈별 거리와 특징 |
| `result.json`, `summary.json`, `run.json` | 기계가 읽는 전체 결과, 머리말, 실행 기록 |

용어:

- **후보 잔기쌍**: 다섯 포즈 가운데 하나에서라도 두 잔기의 가장 가까운 중원자 거리가 8.0 Å 이하인 쌍. 후보 밖의 쌍은 채점하지 않는다.
- **`k_label`**: 다섯 포즈 가운데 그 거리가 4.5 Å 이하인 포즈의 수. 4.5 Å은 실험 구조에서 접촉을 정의하는 문턱($c^*$)이며 이 도구의 고정값이다.
- **`p_contact`**: 모델 번들이 준 확률. 실험 구조에서 그 쌍의 거리가 4.5 Å 이하일 확률을 뜻한다. 값의 근거는 번들 종류(`bundle_kind`)와 라벨 근거(`label_basis`)가 말해 준다. B2 기준선 번들의 값은 "그 쌍이 실험 구조에서 관측되고 라벨을 정할 수 있다면"이라는 조건이 붙은 확률이다([모델 카드](docs/model-cards/b2-dev-protenix-v2-v1.md) 2절).
- **보류(`withheld`)**: 확률을 내지 않은 쌍. 포즈 사이에 원자 구성이 달라 대응시킬 수 없는 경우, 맞는 번들이 없는 경우, 번들의 정책이 막은 경우가 있다. 보류된 쌍에는 `p_contact` 칸이 아예 없다.

## 결과를 읽을 때의 한계

- 다섯 포즈가 한 접촉에 모두 동의해도 그것만으로 접촉이 실험에서 관찰된다는 뜻은 아니다. 포즈들은 같은 모델에서 나왔으므로 같은 방향으로 틀릴 수 있다. 확률로 바꾸는 일은 실험 구조와 비교해 적합한 모델 번들이 한다.
- 확률은 번들을 적합한 조건 안에서만 의미가 있다. 예측 엔진이나 조건(수용체 템플릿을 주었는지)이 다르면 도구는 확률을 내지 않는다. Protenix 출력 폴더만으로는 조건을 알 수 없으므로, 조건을 제한한 번들이 설치돼 있으면 도구가 조건을 묻는다. 답은 `validate_case`의 `condition` 인자(명령줄에서는 `--condition`)나 `case.json`의 `condition`으로 준다. 도구가 조건을 추측하는 일은 없다.
- 후보 밖의 쌍에 대해서는 아무 말도 하지 않는다. 표에 없다는 것은 "접촉이 없다"는 판정이 아니다.
- 합성 예제 번들의 확률은 예제 자료에 맞춰 만든 값이다. 성능 근거로 인용할 수 없다.
- B2 기준선 번들의 확률은 DEV 자료로만 보정했고 TEST로 평가하지 않았다. 라벨 근거가 잠정이다. 검증된 값이나 최종 모델의 값으로 인용하지 않는다. DEV 성능, 학습 모집단, 외삽되는 쌍의 비율, 공개 의무는 [모델 카드](docs/model-cards/b2-dev-protenix-v2-v1.md)에 있다.

## 명령줄에서 쓰기

개발 환경에서는 저장소 루트에서 [uv](https://docs.astral.sh/uv/)로 실행한다. Python은 3.12 이상 3.15 미만이다.

```
uv sync
uv run ringpepcert analyze examples/synthetic/cyc8_demo
uv run ringpepcert report <run_id>
```

| 명령 | 하는 일 |
|---|---|
| `ringpepcert validate <폴더>` | 입력을 검사하고 사슬 표, 역할, 쓸 수 있는 번들, 사례 핸들을 낸다. `--peptide-chain`, `--receptor-chain`, `--case`, `--condition`으로 되물음에 답한다 |
| `ringpepcert analyze <폴더 또는 핸들>` | 분석을 실행하고 결과 폴더를 만든다. `--out`으로 위치를, `--bundle`로 번들을 정한다 |
| `ringpepcert report <run_id>` | 끝난 실행의 요약(상위 접촉, 보류 사유, 해석)을 낸다 |
| `ringpepcert bundles` | 설치된 모델 번들을 종류와 함께 나열한다. 검사에 걸려 읽지 않은 번들 파일도 이유와 함께 나온다 |
| `ringpepcert mcp [폴더]...` | MCP 서버를 표준 입출력으로 띄운다. 폴더는 허용 폴더다 |

표준 출력에는 JSON 문서 하나만 나온다. 이 JSON은 ASCII 문자만 쓴다. 한글 경로는 문서 안에서 `\uXXXX`로 적히고, JSON을 읽으면 원래 경로가 된다. Windows의 코드 페이지가 무엇이든 파이프와 리디렉션에서 깨지지 않게 하려는 것이다. 사람이 읽을 안내(번들 종류와 결과 폴더 포함)는 표준 오류로 나온다. 종료 코드는 0(성공), 2(입력 문제), 1(내부 오류)이다.

## 개발

```
uv sync --extra research          # 연구 경로 패키지까지 설치
uv run pytest -q                  # 전체 시험
uv run pytest -q -m smoke         # 시연 경로 시험(60초 이내)
uv run ruff check . && uv run ruff format --check .
python scripts/build_dist.py --out dist    # 배포 묶음 만들기
```

구조와 규칙:

- `src/ringpepcert/`가 코어다. `io/`(입력), `geometry/`(포즈 간 대응, 거리, 특징), `predict/`(모델 번들, 점수, 보류 정책), `report/`(CSV·JSON·HTML), `core.py`(순서 조립), `cli.py`와 `mcp_server.py`(껍질).
- 배포 경로는 연구 경로(`src/ringpepcert/research/`, `scripts/research/`)와 scikit-learn·scipy·pandas를 import하지 않는다. 시험이 이를 검사한다.
- 모델 번들은 JSON 파일이다. 피클을 쓰지 않는다. 번들의 SHA-256은 같은 폴더의 `SHA256SUMS`와 대조한다.
- `data/raw`는 읽기 전용이다. TEST의 예측·라벨·점수는 열지 않는다. 연구 경로의 적재 함수는 DEV가 아닌 행을 만나면 멈춘다.

## 문서

| 문서 | 내용 |
|---|---|
| [설치 안내](docs/INSTALL.md) | 실행 환경별 설치, 허용 폴더, 문제 해결, 확인된 범위 |
| [구조 명세](docs/ARCHITECTURE.md) | 모듈별 책임과 함수 계약 |
| [모델 카드](docs/model-cards/README.md) | 내장 모델 번들의 설명: B2 기준선 번들의 범위, DEV 성능, 라벨 근거 |
| [로드맵과 결정 기록](docs/ROADMAP.md) | 사용자 결정, 작업 상태, 실제 모델 적합(P3) 계획, 정지 지점 |
| [조사 기록](docs/research-notes/) | 입력 형식, 패키징, 클라이언트별 설치에 대한 출처 있는 조사 |
| [합성 예제](examples/synthetic/README.md) | 예제 입력의 구성과 다시 만드는 방법 |

## 라이선스

MIT 라이선스다. 전문은 [LICENSE](LICENSE)에 있다. 인용 정보는 [CITATION.cff](CITATION.cff)에 있다.

## 아직 정해지지 않은 것

라이선스(MIT, HC-02), 실제 기기 설치 확인(HC-04), 공개 저장소(https://github.com/dhkwnr97/RingpepCert, HC-05)는 정해졌다. DEV로 보정한 B2 기준선 번들이 0.2.0.dev0에 들어갔다. 남은 것은 실제 자료로 적합한 RingpepCert 모델과 그 모델의 TEST 평가다. 자세한 내용은 [로드맵](docs/ROADMAP.md)에 있다.
