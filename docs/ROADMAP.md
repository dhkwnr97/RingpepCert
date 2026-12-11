# RingpepCert 로드맵과 결정 기록

2026-12-07 작성, 2026-12-11 갱신(v0.1.0 공개), 2026-12-12 갱신(0.2.0.dev0: B2 기준선 번들 내장). 이 문서는 사용자가 내린 결정, 기본값으로 둔 항목, 작업 상태, 정지 지점, 알려진 한계를 적는다.

## 0. 이 문서와 공개 범위

이 저장소는 코드 중심으로 공개한다(2026-12-11 사용자 결정). 공개하는 것은 패키지(`src/ringpepcert`), 시험, 합성 예제, 배포 틀(`packaging/`), 배포·연구용 스크립트, 그리고 `README.md`, `docs/ARCHITECTURE.md`, `docs/INSTALL.md`, 이 문서, `docs/research-notes/`다.

연구 설계 문서(설계 v3 문서, 사전등록과 개정, 게이트 실행 기록), 설정 폴더 `configs/`, 게이트 스크립트, 원자료와 결과 폴더는 논문 전까지 개발자의 컴퓨터에만 둔다. 이 문서가 "로컬 문서"라고 부르는 것이 그것이다. 로컬 작업 사본에서는 `.git/info/exclude`가 이 파일들을 git에서 뺀다. 실제 모델 적합(P3)과 TEST 평가(P4)의 자세한 실행 계획도 로컬 문서 `docs/P3_PLAN.md`에 있고, 여기에는 단계 이름만 적는다.

## 1. 사용자 결정

| 날짜 | 주제 | 결정 |
|---|---|---|
| 2026-12-07 | 이름 | 프로젝트와 도구 모두 **RingpepCert**. 패키지·명령 이름은 `ringpepcert`. `ToolRP`는 옛 문서 속 임시 이름이다 |
| 2026-12-07 | 읽기 전용 | 원자료 폴더 `data/raw`는 읽기와 새 자료 추가만 하고 고치거나 지우지 않는다. 참고용 외부 저장소 사본 `refgitrepos/`는 읽기만 한다 |
| 2026-12-07 | 시연 형식 | `.mcpb`든 플러그인 zip이든 무방. 유료 요금제에서 쉽게 설치되고 Claude(Chat·Cowork·Code), ChatGPT, Codex에서 자연어로 끝까지 실행되면 된다 |
| 2026-12-07 | 런타임 | `uv` 형식과 실행 파일 형식을 둘 다 만든다. 크기 상한 없음 |
| 2026-12-07 | 배포 경로 의존성 | `gemmi`, `numpy`, `pydantic`, `mcp`와 CLI·보고서용 소형 패키지. `pandas`·`pyarrow`·`scikit-learn`은 연구 경로에만. 모델 번들은 JSON 배열 |
| 2026-12-07 | Python | 함께 설치되는 패키지의 wheel이 허용하는 범위(현재 3.12 이상 3.15 미만) |
| 2026-12-07 | 폴더 접근 | 허용 폴더 안의 경로만 받는다. 설정이 비어 있으면 Downloads·Documents·Desktop 가운데 있는 폴더를 허용한다 |
| 2026-12-07 | 시연용 모델 번들 | 1단계 합성 예제 번들(표지를 단 채 숫자 `p_contact` 출력 허용), 2단계 DEV 보정 B2 기준선 번들 |
| 2026-12-11 | 라이선스 | MIT. 저작권자 Gerard HAN (HC-02) |
| 2026-12-11 | 사전등록 개정 A5 | 초안 그대로 확정 승인(HC-03). 도구 출력의 `label_basis`는 A5에 따라 정한다: 실제 자료로 적합한 번들은 라벨 재현성 판정이 잠정인 동안 `provisional`이다 |
| 2026-12-11 | 실기기 시험 | 사용자가 실제 기기에 설치해 시험했고 통과했다(HC-04) |
| 2026-12-11 | 공개 저장소 | GitHub `dhkwnr97/RingpepCert`, 공개, v0.1.0부터. 코드 중심 공개(0절) |
| 2026-12-11 | 역할 추정 기준 | `src/ringpepcert/io/roles.py`의 `MAX_PEPTIDE_RESIDUES = 60`, `MIN_RECEPTOR_TO_PEPTIDE_RATIO = 2.0`, `INCLUDE_ATTACHED_COMPONENTS = False` 승인(HC-06) |
| 2026-12-11 | 도메인 기준값 | 도메인 판단이 필요한 기준값은 구현하는 쪽이 기본값을 정해 실행한 뒤, 파일 위치와 값을 사용자에게 알린다. 이상하면 사용자가 직접 고친다. 사전등록으로 고정된 값($c^*$, 8 Å, split, 지표)은 이 규칙의 대상이 아니다 |
| 2026-12-11 | B2 기준선 번들 | DEV로 보정한 B2 번들을 만든 뒤 내장 번들로 다음 버전(0.2.0.dev0)에 넣는다. v0.1.0은 합성 예제 번들만 싣는다 |

## 2. 기본값으로 둔 항목

아래 값은 사용자가 언제든 바꿀 수 있다. 도메인 기준값은 위치를 함께 적는다.

| 항목 | 기본값 | 위치 |
|---|---|---|
| 명령·인자 이름 | `ringpepcert validate / analyze / report / bundles / mcp`, 출력 필드 `bundle_id`·`bundle_kind`·`label_basis`·`c_star_A` | `src/ringpepcert/cli.py`, `contracts.py` |
| MCP 도구 | `validate_case`, `analyze_case`, `get_report` 세 개. 표준 입출력(stdio)만 | `src/ringpepcert/mcp_server.py` |
| 상태 보관 | 요청 간 상태는 디스크(상태 폴더와 실행 폴더)에만 둔다. 같은 입력·같은 번들·같은 도구 버전의 완료된 실행은 재사용한다 | `src/ringpepcert/runs.py`, `core.py` |
| 결과 위치 | `<입력 폴더>/ringpepcert_out/<run_id>/`. 쓸 수 없으면 `<사용자 홈>/RingpepCert/runs/<run_id>/` | `core.py` |
| 보고서 언어 | 한국어 기본, `--lang en` | `report/` |
| 역할 추정 | 선언된 공유 결합, 그다음 사슬 길이. 모호하면 되묻는다. 기준값은 `USER DECISION POINT` 구획 | `src/ringpepcert/io/roles.py` |
| 조건 선언 | 폴더에서 찾은 Protenix 출력의 조건은 `unknown`. 조건을 제한한 번들이 설치돼 있으면 도구가 묻는다(`declare_condition`). 0.2.0.dev0부터 Protenix 폴더는 이 질문을 받는다 | `core.py` |
| 조건 질문의 설명 문구 | `holo_receptor_template_given` = 실험으로 정한 수용체 구조(펩타이드 결합형)를 주형으로 준 예측, `unknown` = 그 밖의 경우나 모를 때(근거 전용) | `src/ringpepcert/core.py:97` `CONDITION_MEANINGS` (`USER DECISION POINT`) |
| B2 번들 빌드 절차 | 게이트와 같은 `GroupKFold(5)`(섞지 않음), 가중치 없는 isotonic, bootstrap 10,000회, seed 20261205 | `scripts/research/build_b2_bundle.py:183-185`(등록값), `:242-249`(`--weighting none`, `--folds gate-groupkfold`) || $c^*$ | 4.5 Å. 코드 상수이며 다른 값을 적은 번들은 읽지 않는다 | `src/ringpepcert/names.py` `C_STAR_A` |
| 파일 크기 상한 | 포즈 파일 하나 200 MiB | `src/ringpepcert/io/poses.py` `_MAX_POSE_BYTES` |
| 근접 탐색 | `numpy`만 사용 | `geometry/` |
| 범위 밖 | GNN, R, 원격 MCP 서버 | — |

## 3. 작업 상태

### 3.1 도구 갈래 — 완료 (v0.1.0)

| ID | 작업 | 산출물 | 상태 |
|---|---|---|---|
| T-01 | 공통 계약 | `contracts.py`(Pydantic 모델이 스키마의 정본), `names.py`, `types.py` | 완료 |
| T-02 | 입력 어댑터 | `io/`: 입력 목록 파일, Protenix 폴더 자동 탐색, 포즈 읽기, 경로 검사, 역할·폐환 추정 | 완료 |
| T-03 | 기하 | `geometry/`: 포즈 간 대응, 8 Å 후보, 거리·지지수·고리 특징 | 완료 |
| T-04 | 추론 | `predict/`: JSON 모델 번들 적재·검증, 점수, 보정, 보류 정책 | 완료 |
| T-05 | 보고 | `report/`: CSV·JSON·HTML | 완료 |
| T-06 | 실행 기록 | `runs.py` | 완료 |
| T-07 | CLI | `cli.py` | 완료 |
| T-08 | MCP 서버 | `mcp_server.py` | 완료 |
| T-09 | 합성 예제와 합성 예제 번들 | `examples/synthetic/`, `src/ringpepcert/data/bundles/` | 완료 |
| T-10 | 시험 | `tests/unit`, `tests/e2e`, `tests/smoke`, `tests/research`, import 경계 검사 | 완료 |
| T-11 | 배포 묶음 | `packaging/`, `scripts/build_dist.py`: `.mcpb`(uv·실행 파일), Claude 플러그인, Codex 설정, 예제 zip | 완료. 사용자 실기기 시험 통과 |
| T-12 | README, 설치 안내, CI | `README.md`, `docs/INSTALL.md`, `.github/workflows/ci.yml` | 완료 |

### 3.2 연구 갈래 — B2 기준선 번들까지

| ID | 작업 | 상태 |
|---|---|---|
| R-01 | DEV 강제 적재 함수(`split != "DEV"`이면 중단) | 완료 (`src/ringpepcert/research/splits.py`) |
| R-02 | 계층 Brier, 짝지은 그룹 bootstrap, 그룹 fold 밖(OOF) isotonic 보정 | 완료 (`research/metrics.py`, `research/calibration.py`) |
| R-03 | 쌍 단위 표에서 B2 기준선 번들을 만드는 빌더 | 완료 (`research/bundle_builder.py`, `scripts/research/build_b2_bundle.py`) |
| R-04 | DEV 쌍 단위 표 준비 | 완료 2026-12-11 (`scripts/research/make_dev_pairs.py`). DEV 143개 사례, 42,619쌍, 55그룹. split 파일에서 DEV로 적힌 사례 파일만 이름으로 연다 |
| R-05 | 참조 구조 라벨 규칙의 재구현 | B2에는 필요 없음을 확인했다. 도구의 `k_label`과 게이트 값이 DEV 143개 사례의 겹치는 40,763행에서 모두 같다. 라벨 규칙의 재구현은 P3 특징 표 단계에서 다룬다 |
| R-06 | B2 기준선 번들 생성·검증·동결과 내장 | 완료 2026-12-12. `b2-dev-protenix-v2-v1`(SHA-256 `be3f2eef…`), DEV fold 밖 계층 Brier 0.0681, 게이트 값과 소수 여섯째 자리까지 일치. 0.2.0.dev0에 내장. [모델 카드](model-cards/b2-dev-protenix-v2-v1.md) |

### 3.3 P3·P4 요약

자세한 내용은 로컬 문서 `docs/P3_PLAN.md`에 있다.

| 단계 | 한 줄 요약 |
|---|---|
| P3-0 | 사전등록 개정 A5 확정 파일과 새 동결 해시 파일 (완료 2026-12-12, 로컬) |
| P3-1 | 모델 분석 계획 문서 작성과 동결 |
| P3-2 | DEV fold 배정표 동결 |
| P3-3 | DEV 특징 표 생성 |
| P3-4 | 비교 팔의 교차 적합 |
| P3-5 | DEV 비교와 제거 실험 |
| P3-6 | 아직 하지 않은 등록 분석(모델 무관) |
| P3-7 | 모델 번들·보정기·보류 정책·모델 카드 동결 |
| P4 | TEST 1회 평가와 보고 |

P3와 P4에서 지킬 것: 개발 코드는 DEV 행만 읽는다. 결과를 본 뒤 임계·지표·split·$c^*$·후보 반경을 바꾸지 않는다. 배포 경로는 연구 경로를 import하지 않는다. 예상보다 훨씬 좋은 결과가 나오면 누출부터 의심한다. 유료 자원이 필요해지면 비용과 대안을 먼저 제시하고 승인을 받는다.

## 4. 정지 지점

| ID | 내용 | 상태 |
|---|---|---|
| HC-01 | 게이트 결과·게이트 스크립트·사전등록 문서 복구 | 해결 2026-12-11. 사용자가 복구했다. 함께 복구된 옛 파일은 사용자가 직접 정리한다 |
| HC-02 | 라이선스 | 해결 2026-12-11. MIT |
| HC-03 | A5 확정과 DEV 번들의 `label_basis` | 해결 2026-12-11. A5 승인, `label_basis`는 A5를 따른다 |
| HC-04 | 실기기 설치 시험 | 해결 2026-12-11. 사용자 시험 통과 |
| HC-05 | GitHub 저장소 | 해결 2026-12-11. 공개 저장소, v0.1.0 |
| HC-06 | 역할 추정 기준 | 해결 2026-12-11. 현재 값 승인 |
| HC-07 | 로그 폴더 정리 | 해결 2026-12-11. 사용자가 정리했다 |
| HC-08 | TEST 개봉 전 최종 확인 | P4 직전. 개봉 조건과 남은 거버넌스 질문은 로컬 문서 `docs/P3_PLAN.md`에 있다 |

## 5. 알려진 한계 (코드에 남아 있는 것)

| 한계 | 영향 | 다룰 시점 |
|---|---|---|
| `io/roles.py`의 "평범한 결합" 판정이 잔기 번호 차이 1을 쓴다. 번호에 빈 칸이 있는 사슬에서 선언된 펩타이드 결합이 폐환으로 잡힐 수 있다 | Protenix 출력은 1부터 이어진 번호를 써서 생기지 않는다. `case.json`으로 다른 엔진의 파일을 줄 때만 해당한다 | 다른 예측 엔진을 받을 때 |
| 고리 특징이 펩타이드의 사슬 분할에 따라 달라진다 | `pair_features.csv`의 고리 특징 세 열. 내장 번들은 이 열을 쓰지 않는다 | P3-1 |
| 바이트가 같은 포즈 파일이 둘 이상이면 경고만 하고 계속한다 | 지지수와 포즈 합의가 근거를 과장할 수 있다. 경고가 결과에 남는다 | 실제 모델 번들을 싣기 전에 "거부"로 바꿀지 결정 |
| 잘못된 `case_choice`의 오류 코드가 `manifest_missing`이다 | 메시지와 되물음은 맞게 나온다 | 계약 다음 판 |
| MCP SDK는 모르는 인자 이름을 조용히 받는다 | 오타 난 인자가 무시된다 | SDK 동작 |
| `ResultHeader`에 번들의 엔진·조건·학습 요약 칸이 없다 | 보고서가 "어느 조건에서 보정됐는가"를 번들 안내문으로만 전한다 | 결과 스키마 다음 판 |
| CSV 셀이 `=`, `+`, `-`, `@`로 시작할 때의 수식 주입 방어가 없다 | 잔기 id가 `사슬:번호:성분` 꼴이라 현재 입력으로는 해당 없음 | 다음 판 |
| B2의 `p_contact`는 "실험 구조에서 관측되고 라벨을 정할 수 있는 쌍"이라는 조건 아래의 값이다. DEV에서 도구 후보의 10.3%(사례별 최대 83%)는 그 모집단 밖이라 외삽이다 | 번들 안내문은 이 조건을 "observable in an experimental structure"로 줄여 적는다(번들은 동결됨). 완전한 조건은 [모델 카드](model-cards/b2-dev-protenix-v2-v1.md) 2절 | P3의 모집단 결정 |
| B2의 학습 예측은 같은 실험 entry의 수용체 구조를 주형으로 받았다 | 다른 구조를 주형으로 준 예측의 확률은 외삽이다. 서버 안내와 스킬이 사용자에게 이를 말하게 한다 | P3 이후 |
| HTML 보고서의 "읽는 법" 문단이 번들별 조건을 적지 않는다 | 조건은 번들 안내문(머리띠, 경고, 해석 줄)과 모델 카드로만 전해진다 | 결과 스키마 다음 판 |
| `CITATION.cff`는 마지막 릴리스 0.1.0을 적는다 | 0.2.0.dev0 개발판에서는 의도된 상태다. 시험이 `.devN` 판에 한해 허용한다 | 0.2.0 릴리스 때 갱신 |

## 6. 확인된 것과 확인되지 않은 것 (2026-12-11, 2026-12-12 보충)

2026-12-12 보충(0.2.0.dev0):

- B2 번들의 수치(fold 밖 계층 Brier 0.068094, pooled 0.054486, 매듭 여섯 개)를 만든 쪽과 다른 검증자가 각자의 코드로 다시 계산했고 모두 같았다. 번들을 만들 때 DEV 사례 파일만 열었다.
- 실제 DEV 사례 하나를 MCP 경로로 끝까지 돌려 조건 질문 → `holo_receptor_template_given` → 완료, 모든 `p_contact`가 매듭 값과 같음을 확인했다.

2026-12-11 기록:

확인된 것:

- 전체 시험이 WSL(Python 3.13, 연구 패키지 포함)과 Windows(배포 경로만)에서 통과한다. `ruff check`와 `ruff format --check`가 깨끗하다.
- 독립 검토 68건을 고쳤고 결함마다 회귀 시험을 두었다.
- Windows 실행 파일을 빌드해 표준 입출력으로 세 도구를 끝까지 호출했다.
- 배포 묶음 다섯 개를 만들었고 두 `.mcpb` 선언 파일이 `mcpb validate`를 통과했다. 묶음의 잠금 파일은 CI가 쓰는 uv 0.13.13의 `uv lock --check`를 통과했다.
- 사용자가 실제 기기에 설치해 시험했고 통과했다.

확인되지 않은 것:

- macOS와 Linux 데스크톱에서의 설치.
- 서명 없는 실행 파일을 Windows SmartScreen이 막는지.
- TEST에서의 성능. B2 기준선과 최종 모델의 TEST 비교는 P4에서 한 번 한다.
- 0.2.0.dev0의 실기기 설치 시험(사용자 시험은 v0.1.0에서 했다).

## 7. 하지 않는 일

TEST의 예측·후보·라벨·점수 열람, `data/raw` 수정·삭제, `refgitrepos/` 수정, 사전등록 문서 수정, 임계·지표·split·$c^*$·후보 반경 변경, 로컬 문서와 원자료·결과의 공개, GNN, 원격 MCP 서버, 유료 자원 사용, 사용자 지시 없는 commit·push.
