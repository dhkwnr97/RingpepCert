# RingpepCert 구조와 모듈 계약

2026-12-07 작성, 2026-12-09에 코드와 대조해 고쳤다. 2026-12-12에 내장 번들 두 개(0.2.0.dev0)를 반영했다. 코어 하나를 CLI와 MCP 서버가 함께 부른다. 이 문서는 모듈의 책임, 공개 함수의 서명, 의존 방향을 정한다. 공용 타입의 정본은 `src/ringpepcert/contracts.py`(밖으로 나가는 계약)와 `src/ringpepcert/types.py`(내부 자료 운반체)다. 이 문서와 두 파일이 다르면 두 파일이 우선한다.

## 1. 의존 방향

```mermaid
flowchart LR
    names --> contracts --> errors
    contracts --> types
    types --> io
    types --> geometry
    types --> predict
    io --> core
    geometry --> core
    predict --> core
    report --> core
    runs --> core
    core --> cli
    core --> mcp_server
    geometry --> research
    predict --> research
```

- 배포 경로(inference path): `names`, `contracts`, `errors`, `types`, `settings`, `io`, `geometry`, `predict`, `report`, `runs`, `core`, `cli`, `mcp_server`.
- 연구 경로(research path): `research/`. 배포 경로의 모듈을 import할 수 있다. 반대 방향은 금지다.
- 배포 경로가 import할 수 있는 외부 패키지는 `gemmi`, `numpy`, `pydantic`, `typer`, `jinja2`, `mcp`와 표준 라이브러리뿐이다. `scipy`, `sklearn`, `pandas`, `pyarrow`는 `research/`에서만 쓴다. `tests/unit/test_import_boundary.py`가 AST로 검사한다.
- 배포 경로에서 `gemmi`를 import하는 곳은 `io/poses.py`뿐이다. `mcp`를 import하는 곳은 `mcp_server.py`뿐이다. `typer`는 `cli.py`, `jinja2`는 `report/html.py`뿐이다.
- `io/paths.py`는 `settings`를 import하고, `settings`는 설정된 폴더의 표기를 바꿀 때만 함수 안에서 `io.paths.translate_path_text`를 import한다.
- 숫자는 코어만 계산한다. `cli.py`와 `mcp_server.py`에는 계산 코드가 없다.

## 2. 고정값

| 이름 | 값 | 위치 |
|---|---|---|
| 포즈 수 | 5 | `names.N_POSES` |
| 후보 반경 | 8.0 Å | `names.CANDIDATE_RADIUS_A` |
| 라벨 문턱 $c^*$ | 4.5 Å | `names.C_STAR_A`. 설정값이 아니라 도구의 상수다. 모델 번들 없이 도는 실행(근거 전용 실행, evidence-only run: 확률 없이 포즈 지지 수와 거리만 낸다)은 값이 같은 `names.EVIDENCE_ONLY_C_STAR_A`를 쓴다 |
| 특징 열 | 11개 | `names.FEATURE_COLUMNS`. `types.py`가 같은 튜플을 다시 내보낸다 |
| 거리 | 두 잔기의 최소 중원자(heavy atom) 거리. 수소·중수소·물 제외. 경계는 `<=` | `geometry` |

모델 번들 파일은 `n_poses`, `candidate_radius_A`, `c_star_A`를 스스로 적는다. `contracts.Bundle`은 세 값 중 하나라도 위 표와 다른 번들을 거부한다. $c^*$가 다른 번들의 확률은 `k_label` 열과 보고서 문장이 말하는 것과 다른 질문에 답하기 때문이다.

## 3. 모듈별 공개 함수

사용자 입력이나 설정 때문에 생기는 오류는 전부 `errors.RingpepCertError(code, message, hint=..., path=...)`로 던진다. `hint`에는 사용자가 다음에 할 일 한 가지를 적는다. 호출 코드가 인자를 잘못 준 경우(예: `featurize`의 `c_star_A`)는 `ValueError`로 던지고, 코어가 이를 `internal_error`로 바꿔 돌려준다.

### 3.1 `settings.py`

```python
@dataclass(frozen=True)
class Settings:
    allowed_roots: tuple[Path, ...] | None   # None이면 경로 제한 없음(CLI 기본). 빈 튜플이면 모든 경로를 거부한다
    state_dir: Path                          # handle·실행 색인 보관
    bundle_dirs: tuple[Path, ...]            # 모델 번들을 찾는 폴더(패키지 내장 폴더가 항상 첫째)
    lang: str                                # "ko" | "en"
    output_root: Path | None = None          # 실행 폴더를 둘 곳. None이면 입력 폴더 아래(<입력>/ringpepcert_out)

def default_state_dir(env: Mapping[str, str] | None = None) -> Path   # Windows: %LOCALAPPDATA%/RingpepCert, 그 외: $XDG_STATE_HOME/ringpepcert, 없으면 ~/.local/state/ringpepcert
def default_allowed_roots() -> tuple[Path, ...]   # Downloads, Documents, Desktop 중 존재하는 것. 빈 튜플일 수 있다
def builtin_bundle_dir() -> Path             # importlib.resources로 찾은 ringpepcert/data/bundles
def how_to_allow_a_folder() -> str           # 허용 폴더를 더하는 방법을 적은 구절. 허용 폴더에 관한 안내문이 함께 쓴다
def no_allowed_folder_notice(settings: Settings) -> str | None   # 경로를 제한하는데 허용 폴더가 하나도 없을 때 시작 로그에 남길 문장. 그 밖에는 None
def load_settings(*, restrict_paths: bool, allow_dirs: Sequence[str] = (), state_dir: str | None = None,
                  bundle_dirs: Sequence[str] = (), lang: str | None = None, output_dir: str | None = None,
                  env: Mapping[str, str] | None = None) -> Settings
```

| 환경변수 | 채우는 값 | 인자와의 관계 |
|---|---|---|
| `RINGPEPCERT_ALLOWED_DIRS` | 허용 폴더 목록(`os.pathsep` 구분) | `allow_dirs`와 합친다 |
| `RINGPEPCERT_STATE_DIR` | `state_dir` | 인자가 우선한다. 둘 다 없으면 `default_state_dir()` |
| `RINGPEPCERT_BUNDLE_DIRS` | 내장 폴더 뒤에 붙는 번들 폴더 목록 | `bundle_dirs`와 합친다 |
| `RINGPEPCERT_OUTPUT_DIR` | `output_root` | `output_dir` 인자가 우선한다 |
| `RINGPEPCERT_LANG` | `lang` | 인자가 우선한다. `ko`, `en`이 아니면 `ko` |

허용 폴더(allow-list)는 대화에서 넘어온 경로가 그 안에 있어야 하는 폴더의 목록이다. `restrict_paths=True`(MCP 서버, 그리고 `--allow-dir`를 준 CLI)일 때 허용 폴더는 인자 `allow_dirs`와 `RINGPEPCERT_ALLOWED_DIRS`를 합친 것이다. 빈 항목, 호스트가 채우지 않은 자리표시자(`${`로 시작하는 글), 절대 경로로 바꿀 수 없는 항목은 뺀다. 쓸 수 있는 항목이 하나도 없으면 `default_allowed_roots()`를 쓴다. 이 기본 목록은 홈 폴더 아래의 `Downloads`, `Documents`, `Desktop`과, Windows에서 셸에 물어 얻은 같은 세 폴더의 실제 위치(known folder. OneDrive가 옮긴 폴더도 여기서 잡힌다)를 합쳐, 존재하는 폴더만 중복 없이 담는다. 기본 목록은 비어 있을 수 있고, 그때는 폴더를 설정할 때까지 모든 경로가 거부된다. `restrict_paths=False`(CLI 기본)이면 `allowed_roots=None`이다.

허용 폴더와 출력 폴더로 설정한 값은 사용자가 입력한 경로와 같은 표기 변환(`io.paths.translate_path_text`)을 거친다. 그래서 WSL에서는 `C:\data`와 `C:/data`를 `/mnt/c/data`로, Windows에서는 `/mnt/c/data`를 `C:\data`로 읽는다. 구분자가 `:`인 플랫폼에서는 `C:/data`가 드라이브 글자 뒤에서 잘리지 않도록 한 글자 조각을 뒤 조각과 다시 붙인다. `state_dir`와 `bundle_dirs`는 `~`만 펼치고 이 변환을 하지 않는다. 이 모듈의 함수는 폴더가 없거나 잘못 적혀 있어도 예외를 던지지 않는다. 시작하지 못한 서버는 어느 설정이 틀렸는지 알릴 수 없기 때문이다.

### 3.2 `io/`

| 파일 | 함수 | 설명 |
|---|---|---|
| `io/paths.py` | `normalize_user_path(text: str) -> Path` | 따옴표·공백 제거, `~` 확장, 표기 변환. 쓸 글이 없으면 `path_not_found`. 경로를 해석하거나 검사하지는 않는다 |
| | `translate_path_text(text: str, *, windows: bool) -> str` | `windows=False`이면 `C:\...`와 `C:/...`를 `/mnt/c/...`로, `windows=True`이면 `/mnt/c/...`를 `C:\...`로 바꾼다. 그 밖의 글은 그대로 돌려준다 |
| | `resolve_allowed(text: str, settings: Settings, *, must_exist: bool = True, purpose: Literal["input", "output"] = "input") -> Path` | 허용 폴더가 있을 때의 검사 순서는 다음과 같다. 절대 경로가 아니면 `path_not_found`("is not an absolute path")로 거부한다. `Path.resolve()`로 링크와 `..`를 푼다. 허용 폴더 안이 아니면 `path_not_allowed`로 거부한다. `must_exist`이고 없으면 `path_not_found`로 거부한다. `purpose`는 거부 문구만 고르고 규칙은 같다. 허용 폴더가 하나도 없으면 `hint`가 그 사실과 설정 이름을 말한다. Windows가 아닌 곳에서 허용 폴더와 대소문자만 다르게 적힌 경로는 디스크에서 같은 디렉터리일 때만 받고, 허용 폴더의 표기로 바꿔 돌려준다. 그래서 돌려주는 경로는 항상 허용 폴더 안의 표기다. `allowed_roots=None`이면 절대 경로 검사와 허용 폴더 검사를 건너뛰고 상대 경로를 작업 디렉터리 기준으로 푼다 |
| `io/hashing.py` | `sha256_file(path) -> str`, `sha256_text(text) -> str` | |
| `io/manifest.py` | `load_manifest(path: Path) -> tuple[CaseManifest, Path]` | `case.json`을 읽어 검증. 둘째 값은 기준 폴더. 실패는 `manifest_invalid` |
| | `load_roles(manifest, base_dir) -> Roles \| None` | 인라인 또는 `roles.json` 경로 |
| `io/discover.py` | `discover(path: Path, *, detect_engines: bool = True) -> Discovery` | `path` 아래의 사례를 찾는다. 입력 폴더에 아무것도 쓰지 않는다. 규칙은 표 아래에 적는다 |
| | `detect_engine(manifest: CaseManifest, base_dir: Path) -> CaseManifest` | engine이 `ENGINE_PENDING`인 목록만 첫 포즈 파일의 첫 data block 이름을 읽어 `protenix-v2` 또는 `unknown`으로 채운다. 그 밖의 목록은 아무것도 열지 않고 그대로 돌려준다. 예외를 던지지 않는다 |
| | `ENGINE_PENDING = "not-read-yet"` | `discover(..., detect_engines=False)`가 engine 자리에 두는 표시. 이 이름을 다루는 번들은 없으므로 `detect_engine`을 빠뜨리면 근거 전용 실행이 된다 |
| | `@dataclass Discovery: manifests: list[tuple[CaseManifest, Path]]; notes: list[str]` | `discover`는 0개여도 예외를 던지지 않는다. 0개면 `core.validate_case`가 `manifest_missing`으로 바꾸고, 2개 이상이면 `choose_case` 질문을 만든다 |
| `io/poses.py` | `read_pose(path: Path, sample: int) -> Pose` | gemmi로 mmCIF를 읽어 중원자만 담는다. 첫 모델만. altloc이 있으면 첫 conformer. `.gz`는 먼저 푼다. `_struct_conn`의 공유결합(`covale`, `disulf`)을 `Pose.links`에 담고, 각 끝의 `AtomRef.ins`에 잔기의 삽입 코드를 채운다(없으면 `None`). 파일이 200 MiB(`_MAX_POSE_BYTES`)를 넘으면 읽지 않으며, `.gz`는 푼 크기에도 같은 한도를 적용한다. 빈 파일은 "the file is empty", data block이 없는 파일은 "the file holds no mmCIF data block"이라고 알린다. 실패는 전부 `pose_unreadable` |
| | `read_ranking_score(path: Path) -> float \| None` | 요약 JSON의 `ranking_score`. 파일을 읽지 못하거나 JSON이 아니면 `summary_unreadable`. 키가 없거나 값이 유한한 수가 아니면 `None` |
| `io/case.py` | `load_case(manifest, base_dir, *, roles_override: Roles \| None = None) -> LoadedCase` | 개수(정확히 5, 아니면 `pose_count`)·파일 존재·해시·포즈 읽기·역할 결정. 같은 포즈 파일을 두 번 적으면 `manifest_invalid`. `input_sha256`에는 포즈, 요약, 참조된 roles 파일이 들어간다. `full_data_sample_0`은 열지도 해시하지도 않는다 |
| | `input_notes(case: LoadedCase) -> list[str]` | 실행을 막지는 않지만 숫자의 뜻을 바꾸는 입력에 대한 경고. 내용이 바이트 단위로 같은 포즈 파일 묶음마다 하나(한 포즈를 여러 번 센 것이라 `k`와 포즈 간 퍼짐이 일치를 과장한다), 그리고 요약이 적혀 있는데 유한한 `ranking_score`가 없는 경우 하나. 바이트가 같은 파일만 찾는다 |
| | `summaries_usable(case: LoadedCase) -> bool` | 요약이 적혀 있고 다섯 포즈 모두에 유한한 `ranking_score`가 있을 때만 `True`. 점수 하나만 없어도 순위를 쓸 수 없다 |
| | `chain_table(case: LoadedCase) -> list[ChainInfo]` | 첫 포즈 기준 사슬 요약. `role`은 호출자가 채운다 |
| `io/roles.py` | `infer_roles(chains: list[ChainInfo], links: list[tuple[AtomRef, AtomRef]]) -> Roles \| None` | 포즈가 선언한 공유결합(`Pose.links`)과 사슬 길이로 역할을 제안한다. `source="inferred"`. 모호하면 `None`. `closures`는 비워 두고 호출자가 `closures_from_links`로 채운다 |
| | `accept_inferred_roles(peptide_residues: int, receptor_lengths: list[int], *, from_links: bool) -> bool` | 추정한 역할을 사용자에게 묻지 않고 써도 되는지 정한다. 조건은 표 아래에 적는다 |
| | `check_roles(roles: Roles, chains: list[ChainInfo]) -> None` | 없는 사슬이면 `roles_invalid` |
| | `closures_from_links(links, roles: Roles, chains: list[ChainInfo]) -> list[Closure]` | 선언된 결합 중 고리를 닫는 것(폐환, closure)만 파일 순서대로 고른다. 종류는 원자 이름으로 정한다(`SG`–`SG` = `disulfide`, 같은 고분자 사슬의 1번 잔기 `N` – 마지막 잔기 `C` = `head_to_tail`, 비고분자 사슬이 끼면 `linker`, 그 밖은 `other`). 파일의 `conn_type_id`는 쓰지 않는다(Protenix는 전부 `covale`) |
| | `attached_components(links, roles: Roles, chains: list[ChainInfo]) -> list[str]` | 펩타이드 사슬에 공유결합으로 이어졌지만 `peptide_chains`에 없는 비고분자 사슬(링커·캡)의 id 목록 |

**`discover`의 규칙.** `path`가 `.json` 파일이면 그 파일을 입력 목록으로 읽는다. 그 밖의 파일이면 그 파일이 든 폴더를 뜻하며, 그 폴더에 `case.json`이 있으면 그것을 쓰고 없으면 그 폴더만(하위 폴더 제외) 찾는다. `case.json`이 있는 폴더는 그 목록을 쓴다. 그 밖의 폴더는 그 폴더와 하위 폴더를 깊이 4까지 찾는다. 한 폴더 안의 `<prefix>_sample_<k>.cif`는 `prefix`별로 묶어 사례 하나로 만들고, 파일 수는 여기서 판단하지 않는다(`load_case`가 `pose_count`로 판단한다). 모든 포즈에 `<prefix>_summary_confidence_sample_<k>.json`이 있을 때만 요약을 싣는다. 그런 이름이 없고 `*.cif`가 정확히 5개인 폴더(`*_wounresol.cif`는 세지 않는다)는 이름순으로 다섯 포즈로 삼고 engine을 `unknown`으로 둔다. `case.json`이 있는 하위 폴더는 그 목록을 쓰고 더 내려가지 않는다. 이름이 `.`으로 시작하는 폴더, 이름이 정확히 `ringpepcert_out`인 폴더, 심볼릭 링크인 하위 폴더는 건너뛴다. `.gz` 포즈는 `case.json`으로만 지정할 수 있다. 탐색은 디렉터리 항목 20,000개 또는 사례 50개에서 멈추고 그 사실을 `notes`에 적는다. `detect_engines=True`(기본)는 Protenix 이름을 따르는 묶음마다 첫 포즈의 첫 data block 이름을 읽어 engine을 정한다. `detect_engines=False`는 포즈 파일을 하나도 열지 않고 engine을 `ENGINE_PENDING`으로 둔다. 파일 이름으로 만든 목록의 `condition`은 항상 `unknown`이다.

**역할 추정과 폐환의 규칙.** 일반 펩타이드 결합은 한 고분자 사슬에서 번호 차이가 1 이하인 서로 다른 두 잔기의, 앞 잔기 `C`와 뒤 잔기 `N` 사이 결합이며 어디서나 무시한다. 잔기는 `(사슬, 번호, 삽입 코드)`로 구분하므로 5와 5A는 다른 잔기다. `infer_roles`의 규칙 1은 그 밖의 결합에 참여하는 고분자 사슬이 속한 연결 성분의 고분자 사슬을 펩타이드 후보로, 나머지 고분자 사슬을 수용체 후보로 삼는다. 그런 사슬이 두 성분 이상에 걸치면 `None`이다. 규칙 2는 그런 사슬이 없을 때만 쓰며, 가장 짧은 고분자 사슬 하나를 펩타이드 후보로 삼는다(동률이면 `None`). `accept_inferred_roles`는 펩타이드 후보가 60잔기를 넘으면 거부한다. 규칙 1(`from_links=True`)에서는 펩타이드 후보의 잔기 수가 가장 짧은 수용체 후보 사슬의 잔기 수 이하일 것(같으면 허용)을, 규칙 2에서는 모든 수용체 후보 사슬이 펩타이드 잔기 수의 2배 이상일 것을 요구한다. 규칙 1의 이 조건은 결합을 선언한 수용체(이황화 결합, 공유결합 리간드)를 펩타이드로 잡는 일을 막기 위한 것이다. 결합을 선언한 60잔기 이하 수용체 사슬이 가장 짧은 고분자 사슬인 경우는 걸러 내지 못하며, 이 조건은 코드에 프로젝트 소유자가 정할 사항으로 표시돼 있다. `closures_from_links`는 펩타이드 사슬과 거기 붙은 비고분자 사슬의 잔기 그래프에서, 그 결합을 빼도 두 잔기가 여전히 이어지는 결합만 폐환으로 고른다. 일반 결합을 번호로 판정하므로, 번호가 건너뛰는 사슬(1, 2, 3, 5, 6)에서 선언된 `C`(3)–`N`(5) 결합은 폐환으로 잡힌다. Protenix 출력처럼 번호가 1부터 이어지면 이런 일은 없다.

**Protenix 출력에서 확인한 사실(2026-12-07, DEV 사례를 gemmi 0.7.5로 읽음).** `label_*`와 `auth_*`가 같다. 사슬마다 번호가 1부터 이어진다. 수소가 없다. `_struct_conn`은 전부 `covale`이고 결합이 하나면 loop가 아닌 key-value 형태다. 고리형 펩타이드는 고분자 사슬 여러 개(H, I, J…)와 잔기 하나짜리 비고분자 사슬(링커·캡)로 나뉘어 나올 수 있다. 다섯 포즈는 같은 좌표계에 있지 않다(포즈 간 좌표 비교 금지, 포즈 안의 거리만 쓴다). 파일 이름의 `sample_k`는 `ranking_score` 순위다. 자세한 근거는 조사 기록(`docs/research-notes/`)에 둔다.

### 3.3 `geometry/`

| 파일 | 함수 | 설명 |
|---|---|---|
| `geometry/mapping.py` | `build_mapped_case(poses: list[Pose], roles: Roles) -> MappedCase` | 역할별로 잔기를 모으고, 다섯 포즈 모두에 같은 중원자 이름 집합으로 있는 잔기만 `RoleAtoms`에 넣는다(원자 순서는 첫 포즈 기준으로 정렬해 맞춘다). 나머지는 `partial`. `RoleAtoms`의 행은 선언된 사슬 순서, 그 안에서는 파일에 처음 나온 순서다. `MappedCase.peptide_order`에는 펩타이드 사슬의 잔기를, `component_order`에는 구성요소 사슬의 잔기를, 어느 포즈에든 한 번이라도 나오면 매핑 여부와 무관하게 `residues_in_chain_order` 순으로 담는다. `components`는 구성요소 사슬의 `RoleAtoms`이며 후보 쌍을 만들지 않고 폐환 길이에만 쓴다. 실험 구조를 보지 않는다 |
| | `residues_in_chain_order(keys: Iterable[ResidueKey], chains: list[str]) -> list[ResidueKey]` | 서로 다른 잔기 키를 `chains`에서의 사슬 위치, 그다음 `(seq, ins, comp)`로 정렬한다. 삽입 코드가 없는 잔기가 먼저다(5, 5A, 5B, 6). 키 집합만으로 정해지므로 포즈 순서에 따라 달라지지 않는다 |
| | `component_chains(roles: Roles) -> list[str]` | 구성요소 사슬(component chain)의 id. 선언된 폐환이 가리키지만 펩타이드도 수용체도 아닌 링커·스테이플 사슬이다 |
| | `unmapped_components(mapped: MappedCase) -> list[ResidueKey]` | 모든 포즈에서 같지 않아 `components`에 들어가지 못한 구성요소 잔기. 보통은 비어 있다. 코어가 이 목록으로 폐환 길이가 비는 이유를 경고한다 |
| `geometry/distances.py` | `residue_min_distances(coords_a, res_a, n_res_a, coords_b, res_b, n_res_b) -> np.ndarray` | 한 포즈에서 (잔기 a × 잔기 b) 최소 중원자 거리 행렬. 메모리를 위해 a 쪽을 덩어리로 나눈다 |
| | `count_atom_pairs_within(coords_a, res_a, n_res_a, coords_b, res_b, n_res_b, cutoff) -> np.ndarray` | 문턱 이내 원자쌍 수 행렬 |
| `geometry/candidates.py` | `pose_distance_stack(mapped: MappedCase) -> np.ndarray` | `(n_poses, n_pep_res, n_rec_res)` 최소 중원자 거리. 매핑된 잔기만 |
| | `candidate_distance_table(mapped: MappedCase, radius: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]` | `(pep_idx, rec_idx, distances[n_rows, n_poses])`. 한 포즈라도 `<= radius`인 쌍의 합집합. 후보가 된 쌍은 반경 밖인 포즈에서도 실제 거리를 싣는다. 행 순서는 `(pep_idx, rec_idx)` 오름차순 |
| `geometry/features.py` | `featurize(mapped: MappedCase, roles: Roles, *, c_star_A: float, radius_A: float = 8.0) -> PairTable` | `names.FEATURE_COLUMNS` 전부를 채운다. `partial` 잔기가 낀 후보는 `status="unmapped"`로 뒤에 오고 특징은 `NaN`이며, 거리는 그 잔기가 없는 포즈에서 `NaN`이다. `0 < c_star_A <= radius_A`가 아니면(`NaN` 포함, 같은 값은 허용) `ValueError`를 던진다. 행은 어느 포즈에서든 거리가 `<= radius_A`일 때만 생기고 `k_label`은 `<= c_star_A`를 세므로, `c_star_A`가 더 크면 접촉인데 행이 없는 쌍과 `k_label > k8`인 행이 생기기 때문이다 |
| `geometry/agreement.py` | `pose_agreement(table: PairTable) -> PoseAgreement` | 포즈별 $c^*$ 접촉집합의 쌍별 Jaccard 중앙값. 두 집합이 모두 비면 그 쌍은 건너뛴다 |
| `geometry/closure.py` | `closure_features(mapped, roles) -> tuple[np.ndarray, np.ndarray, np.ndarray]` | 매핑된 펩타이드 잔기별 `(seq_dist_to_closure, closure_len_median_A, closure_len_range_A)` |
| | `closure_graph_distances(mapped, roles) -> np.ndarray` | `(n_closures, n_pep_res)` 그래프 거리. 무시된 폐환과 경로가 없는 잔기는 `NaN` |
| | `closure_lengths(mapped, roles) -> np.ndarray` | `(n_closures, n_poses)` 선언된 두 폐환 원자 사이 거리 |
| | `seq_dist_to_closure(mapped, roles) -> np.ndarray` | `closure_features`의 첫째 값 |

**공유결합 잔기 그래프.** `geometry/closure.py`는 선언된 폐환만 쓰고, 거리만 보고 결합을 추정하지 않는다. 그래프의 노드는 잔기 위치 `(chain, seq, ins)` 하나이며, 펩타이드 사슬과 구성요소 사슬의 잔기를 다섯 포즈의 합집합에서 모은다. 어느 포즈에 빠져 있어 매핑되지 않은 잔기도 노드로 남고, 두 포즈가 한 위치에 다른 성분 이름을 적어도 노드는 하나다. backbone 간선은 한 펩타이드 사슬의 위치를 `(seq, ins)` 순으로 늘어놓았을 때 이웃한 두 위치를 잇는다. 번호가 건너뛰어도(1, 2, 3, 5, 6) 사슬을 끊지 않는다. 구성요소 사슬에는 backbone 간선이 없다. 폐환 간선은 양 끝을 노드로 찾을 수 있는 선언된 폐환마다 하나다. 폐환의 끝(`AtomRef`)은 `chain`과 `seq`로 찾고, `comp`와 `ins`는 적혀 있을 때만 범위를 좁힌다(`None`은 "적지 않음", `ins=""`는 삽입 코드가 없는 잔기만). 맞는 노드가 여럿이면 사슬 순서에서 첫째를 쓴다. 한쪽 끝이 수용체 사슬에 있거나 어느 포즈에도 없는 잔기를 가리키는 폐환은 무시한다. 노드와 간선은 잔기의 합집합과 `Roles`만으로 정해지므로 포즈 순서에 따라 달라지지 않는다. `io/roles.py`는 backbone 간선을 고분자 사슬에만 두지만 이 모듈은 펩타이드로 선언된 모든 사슬에 둔다(`MappedCase`에 사슬 종류가 없다). 두 모듈은 잔기가 둘 이상인 비고분자 사슬을 펩타이드로 선언한 경우에만 어긋난다.

**폐환 특징 세 개의 뜻과 한계.** `seq_dist_to_closure`는 펩타이드 잔기에서 가장 가까운 선언된 폐환까지의 그래프 거리(간선 수)다. 폐환 하나까지의 거리는 그 폐환의 두 끝 잔기까지의 최단 경로 길이 중 작은 값이다. `closure_len_median_A`와 `closure_len_range_A`는 가장 가까운 폐환(거리가 같으면 먼저 선언된 폐환)의 두 선언 원자 사이 거리를 포즈마다 잰 값의 중앙값과 범위(최대 − 최소)다. 선언된 폐환이 없거나 잔기에서 폐환까지 경로가 없으면 세 값 모두 `NaN`이다. 폐환의 끝 잔기가 모든 포즈에 같은 원자 집합으로 있지 않으면 그래프 거리는 남고 길이 두 값만 `NaN`이 되며, 길이를 잴 수 있는 더 먼 폐환으로 바꾸지 않는다. 세 값은 `Roles.closures`에만 근거하고, 고리를 닫지 않는 결합(말단 캡, 두 조각을 잇는 다리)은 그래프에 없다. 그래서 엔진이 펩타이드를 여러 사슬로 나눠 쓴 경우 `seq_dist_to_closure`는 한 고리 안의 위치가 아니라 가장 가까운 조각 경계 또는 폐환 결합까지의 거리가 되고, 고리를 닫지 않는 결합으로만 붙은 조각은 `NaN`이 된다. 세 값은 같은 방식으로 적힌 펩타이드끼리만 비교할 수 있으며, 적합한 모델이 조각 구성이 다른 펩타이드에 걸쳐 이 열을 쓰면 안 된다. 폐환 길이는 특징이지 결합의 타당성 검사가 아니다.

### 3.4 `predict/`

| 파일 | 함수 | 설명 |
|---|---|---|
| `predict/bundle.py` | `load_bundle(path: Path) -> tuple[Bundle, str]` | 파일을 읽어 `SHA256SUMS` 대조, JSON·스키마 검증, 파일 이름이 `<bundle_id>.bundle.json`인지 확인을 차례로 한다. 둘째 값은 CRLF를 LF로 바꾼 파일 내용의 SHA-256이다. 파일이 없으면 `bundle_missing`, 그 밖의 거부는 전부 `bundle_invalid` |
| | `list_bundles(settings) -> list[tuple[Bundle, str, Path]]` | `bundle_dirs`의 `*.bundle.json` 중 받아들인 것. id가 같으면 앞 폴더가 이긴다. 거부된 파일은 빼고 계속한다 |
| | `rejected_bundles(settings) -> list[tuple[Path, ErrorItem]]` | 거부된 `*.bundle.json` 파일과 그 오류. 호출자가 사용자에게 보여 준다 |
| | `get_bundle(settings, bundle_id: str) -> tuple[Bundle, str]` | 받아들인 번들 중 id가 같은 것. 없는데 `<bundle_id>.bundle.json`이 거부된 파일이면 그 거부 오류(`bundle_invalid`)를, 그런 파일도 없으면 `bundle_missing`을 던진다 |
| | `compatibility(bundle, *, engine, condition, has_summaries, has_closures, has_full_data) -> str \| None` | 맞으면 `None`, 아니면 이유 문장. engine, condition(`"*"`는 모든 조건), `required_inputs` 순으로 본다. 코어는 `has_summaries`에 "요약 파일이 적혀 있다"가 아니라 순위를 매길 수 있는지(`io.case.summaries_usable`)를 넣는다 |
| | `bundle_refs(settings, *, engine, condition, has_summaries, has_closures, has_full_data) -> list[BundleRef]` | 받아들인 번들마다 호환 여부와 이유(`why_not`)를 담는다 |
| | `choose_bundle(bundle_id: str \| None, refs: list[BundleRef]) -> str \| None` | id를 지정하면 설치돼 있고 호환일 때 그 번들이고, 아니면 `bundle_missing` 또는 `incompatible_bundle`이다. 지정이 없으면 호환 번들 중 `KIND_ORDER`(`frozen_release` > `provisional_dev` > `baseline_b2_dev` > `synthetic_fixture`)에서 가장 앞선 종류를 고르고, 같은 종류 안에서는 `bundle_id`가 문자열 순서로 가장 앞선 것을 고른다. 호환 번들이 없으면 `None`이고 호출자는 근거 전용 실행을 한다 |
| | `same_kind_alternatives(refs: list[BundleRef], chosen_id: str \| None) -> list[str]` | 고른 번들과 종류가 같은 다른 호환 번들의 id(정렬). 문자열 순서는 최신 순서가 아니므로(`rpc-v10`이 `rpc-v2`보다 앞선다), 코어는 `bundle_id` 지정 없이 고른 경우 이 목록이 비어 있지 않으면 고른 id와 나머지를 경고에 적는다 |
| `predict/score.py` | `score_pairs(table: PairTable, bundle: Bundle) -> tuple[np.ndarray, np.ndarray]` | `(p, out_of_range)`. member별로 점수→보정(`np.interp`, 범위 밖은 clip)한 뒤 member 평균. 필요한 특징이 `NaN`인 행은 `p=NaN` |
| `predict/policy.py` | `split_scored_withheld(table, p, out_of_range, bundle: Bundle \| None, *, row_flags: list[str] \| None = None) -> tuple[list[ScoredContact], list[WithheldContact]]` | `bundle is None`이면 전부 보류(`unscorable`, `no_compatible_bundle`)이며 근거(`k_label`, `k8`, 중앙 거리)는 싣는다. `row_flags`는 채점된 모든 행의 `flags`에 붙는다 |

**`SHA256SUMS` 규칙.** 번들 폴더에 `SHA256SUMS` 파일이 있으면 그 폴더의 모든 번들이 올바른 SHA-256과 함께 거기 적혀 있어야 한다. 파일이 있다는 사실이 스위치이므로, 비어 있거나 읽을 수 없는 `SHA256SUMS`는 검사를 끄지 않고 그 폴더의 번들을 전부 거부한다. 형식은 UTF-8(BOM 허용)이고 한 줄에 `<16진수 64자> <파일 이름>`을 적는다. 빈 줄과 `#`으로 시작하는 줄은 건너뛴다. 파일을 UTF-8로 읽을 수 없거나, 그 밖의 줄이 있거나, 한 이름에 서로 다른 다이제스트가 적혀 있으면 `bundle_invalid`이고 오류의 `path`는 `SHA256SUMS` 파일이다. 이 검사는 실수로 생긴 변경(편집기, 동기화 도구, 잘못된 압축 풀기)을 잡기 위한 것이고 보안 경계가 아니다. 폴더에 쓸 수 있는 사람은 목록도 고칠 수 있고, `SHA256SUMS`가 없는 폴더는 검사하지 않는다. `bundle_kind`와 `label_basis`는 번들 파일에 적힌 대로 쓰므로, `RINGPEPCERT_BUNDLE_DIRS`로 더한 폴더의 번들은 그 폴더를 설정한 사람이 붙인 표지대로 믿는다.

**스키마가 거부하는 번들.** 번들 모델은 모르는 키와 유한하지 않은 수(`NaN`, `Infinity`)를 거부한다. `Bundle`은 그 밖에 §2의 고정값과 다른 `n_poses`·`candidate_radius_A`·`c_star_A`, `FEATURE_COLUMNS`에 없는 특징 이름, 두 번 적힌 특징, scorer와 `features`가 맞지 않는 경우를 거부한다. UTF-8이 아닌 파일과 너무 깊게 중첩된 JSON도 `bundle_invalid`다. 한 파일을 읽다 생긴 실패는 종류와 무관하게 그 파일의 거부로만 기록하므로, 잘못된 파일 하나가 다른 번들을 가리지 않는다.

**내장 번들.** 패키지 폴더 `src/ringpepcert/data/bundles/`에는 0.2.0.dev0부터 번들 두 개와 둘을 모두 적은 `SHA256SUMS`가 있다. 각 번들의 범위와 수치는 [모델 카드](model-cards/README.md)에 있다.

| 번들 | `bundle_kind` | `label_basis` | `engines` / `conditions` | 내용 |
|---|---|---|---|---|
| `b2-dev-protenix-v2-v1` | `baseline_b2_dev` | `provisional` | `protenix-v2` / `holo_receptor_template_given` | `k_label_frac`의 isotonic 보정. DEV 142개 사례로 맞췄고 TEST로 평가하지 않았다. `scripts/research/build_b2_registered.py`가 만든 파일을 바이트 그대로 옮겼다. [모델 카드](model-cards/b2-dev-protenix-v2-v1.md) |
| `synthetic-fixture-v1` | `synthetic_fixture` | `not_applicable` | `synthetic-fixture` / `*` | 손으로 적은 예시 숫자. 합성 예제 입력에만 맞는다. `scripts/make_synthetic_bundle.py`가 쓴다 |

엔진 이름이 겹치지 않으므로 기본 선택은 엔진과 조건으로 갈린다. Protenix 폴더는 조건이 `unknown`이므로 B2 번들이 호환되지 않고, 그래서 코어가 조건을 묻는다(3.8절의 `declare_condition`). 시험 `tests/unit/test_builtin_bundles.py`가 두 파일의 SHA-256, `SHA256SUMS`의 형식, 기본 선택, B2 매듭과 모델 카드의 수치가 맞는지를 본다.

### 3.5 `report/`

| 파일 | 함수 | 설명 |
|---|---|---|
| `report/tables.py` | `write_tables(result: CaseResult, table: PairTable, run_dir: Path) -> dict[str, str]` | `contacts_scored.csv`, `contacts_withheld.csv`, `pair_features.csv`, `result.json`, `summary.json`. 반환은 `{이름: 절대경로}`. UTF-8, 줄바꿈 `\n` |
| `report/html.py` | `render_html(result: CaseResult, lang: str) -> str` | 네트워크 없이 열리는 한 파일. 모든 식별자 escape(autoescape). 번들 종류 표지를 맨 위에 둔다 |
| `report/summary.py` | `make_report_summary(result, files, *, top_n, withheld_n, lang) -> ReportSummary` | 정렬: `p_contact` 내림차순, 같으면 `k_label` 내림차순, 그다음 중앙 거리 오름차순, 그다음 id |
| | `interpretation_lines(header, lang) -> list[str]` | 해석 범위와 한계 문장 |
| `report/text.py` | `STRINGS: dict[str, dict[str, str]]` | 한국어·영어 문구 |

### 3.6 `runs.py`

```python
class StateStore:
    def __init__(self, state_dir: Path): ...
    def save_case(self, record: dict) -> str            # case_handle 반환("case_" + 16 hex). 기록의 다이제스트라서 내용이 같으면 같은 handle
    def load_case(self, case_handle: str) -> dict       # 없거나, 읽을 수 없거나, 내용이 handle과 맞지 않으면 unknown_handle
    def find_run(self, case_handle: str, bundle_id: str | None, request_id: str | None) -> str | None
    def register_run(self, run_id: str, run_dir: Path, case_handle: str, bundle_id: str | None, request_id: str | None) -> None
    def run_dir(self, run_id: str) -> Path              # 기록이 없거나, 손상됐거나, 폴더가 없으면 unknown_run
def new_run_id(now: datetime) -> str                    # "run_YYYYMMDD_HHMMSS_xxxxxx"
```

전부 파일로 저장한다(프로세스 메모리에 상태를 두지 않는다). 쓰기는 임시 파일에 쓴 뒤 `os.replace`로 교체한다. `state_dir` 아래에는 `cases/<case_handle>.json`(사례 기록: 검증 때 확정한 입력 목록, 역할, 파일 해시), `runs/<run_id>.json`(실행 폴더를 가리키는 기록), `requests/<요청 키>.json`(`(case_handle, bundle_id, request_id)`에서 `run_id`로 가는 기록)이 있다.

`find_run`은 `(case_handle, bundle_id, request_id)`가 정확히 같은 요청에 등록된 `run_id`를 돌려준다. 요청 기록이나 실행 기록이 없거나 손상됐을 때, 실행 폴더가 없을 때, 그 폴더에 `result.json`이 없을 때는 `None`을 돌려준다. `result.json`의 내용은 읽지 않으며, 내용 검사는 호출자(`core._reusable_run`)가 한다. `register_run`은 요청 기록을 덮어쓰므로 요청 하나는 가장 최근 실행 하나만 가리킨다.

### 3.7 `core.py`

```python
def validate_case(path: str, *, settings: Settings, peptide_chains: Sequence[str] | None = None,
                  receptor_chains: Sequence[str] | None = None, case_choice: str | None = None,
                  condition: str | None = None) -> ValidationResult
def analyze_case(case_handle: str, *, settings: Settings, bundle_id: str | None = None, request_id: str | None = None,
                 output_dir: str | None = None, progress: Callable[[int, int, str], None] | None = None) -> RunStatus
def get_report(run_id: str, *, settings: Settings, top_n: int = 5, withheld_n: int = 10) -> ReportSummary
```

- `validate_case`는 예외를 던지지 않고 `ValidationResult.errors`에 담는다. `analyze_case`도 `RunStatus(status="failed", errors=[...])`로 돌려준다. `get_report`는 `RingpepCertError("unknown_run")`을 던진다. 실행 기록이 없을 때, 실행 기록이 손상됐을 때, 실행 폴더가 없을 때, `result.json`이 없거나 손상됐거나 스키마가 다를 때가 모두 여기에 든다. `top_n`은 1~25, `withheld_n`은 0~25로 맞춘다.
- 비어 있거나 공백뿐인 `case_choice`, `condition`, `bundle_id`, `request_id`, `output_dir`는 생략한 것으로 본다.
- `validate_case`는 `discover(..., detect_engines=False)`로 사례를 나열하고, 분석할 사례가 정해진 뒤에만 `detect_engine`과 `load_case`로 그 사례의 포즈를 연다. 사례가 여럿인데 `case_choice`가 없거나 틀리면 `choose_case` 질문을 돌려주고, 틀린 답에는 `ErrorItem(code="manifest_missing")`을 함께 싣는다.
- 조건(condition)은 예측 엔진에 무엇을 주었는지를 적는 이름이다. `condition` 인자는 `case.json`의 조건이 `unknown`일 때만 그 자리를 채우고, `case.json`이 다른 조건을 선언했으면 쓰지 않고 경고한다. 도구는 조건을 가정하지 않는다.
- 사례 기록의 키는 `schema`(`ringpepcert.case_record.v1`), `manifest`, `base_dir`, `roles`, `input_sha256`, `condition_source`다. `condition_source`는 조건을 누가 말했는지를 `manifest`(`case.json`), `argument`(호출자), `undeclared`(아무도 말하지 않아 `unknown`) 중 하나로 적는다. handle은 기록의 다이제스트이므로 조건이 바뀌면 handle도 바뀐다.
- `validate_case`의 경고에는 `io.case.input_notes`, 거부된 번들 파일(파일 이름, 이유, `hint`. 10개까지 적고 나머지는 수만 적는다), 같은 종류의 다른 호환 번들, 추정한 역할, 펩타이드에 붙은 비고분자 사슬, 조건을 누가 말했는지가 들어간다. 호환 번들이 없을 때의 이유 문장은 실제 이유만 말한다. 엔진을 다루는 번들이 있으면 그 번들의 `why_not`을, 없고 거부된 파일이 있으면 그 파일을, 둘 다 아니면 엔진을 다루는 번들이 없다는 것을 적는다.
- `analyze_case`는 사례 기록을 읽고, `output_dir`를 `resolve_allowed(..., must_exist=False, purpose="output")`로 검사하고, 입력 파일 해시를 다시 확인한 뒤(다르면 `stale_handle`) 번들을 정한다. `bundle_id`를 지정했으면 `get_bundle`을 먼저 불러 거부된 파일이 `bundle_missing`이 아니라 `bundle_invalid`로 드러나게 한다.
- 호환 번들이 없으면 근거 전용 실행을 한다. `scored_count=0`이고 모든 후보가 `withheld[]`에 들어간다.
- `RunState`는 `completed`, `partial`, `failed` 셋이다. `completed`는 번들을 썼고 모든 후보 쌍에 확률이 있을 때만이다. 번들 없는 실행은 수와 무관하게 `partial`이다.
- 재사용 규칙. `find_run`이 같은 요청(`request_id`를 생략한 호출끼리, 또는 같은 값을 준 호출끼리)의 실행을 찾으면 `core._reusable_run`이 다음을 모두 확인하고, 모두 맞을 때만 그 실행을 `reused=True`로 돌려준다. 저장된 `result.json`을 읽을 수 있고 지금의 결과 스키마에 맞는다. 헤더의 `case_handle`, `bundle_sha256`(지금 번들 파일의 SHA-256), `tool_version`(지금 버전)이 같다. `output_dir`를 주었으면 실행 폴더가 그 폴더 바로 아래에 있다. 하나라도 어긋나면 새로 계산하고 요청 기록이 새 실행을 가리키게 한다. 저장된 파일은 다시 쓰지 않으므로, 저장된 보고서의 언어가 지금 설정과 다르면 경고만 붙인다.
- 실행 폴더는 다음 순서로 정한다. 첫째, `output_dir` 인자가 있으면 `<output_dir>/<run_id>`. 둘째, `Settings.output_root`(`RINGPEPCERT_OUTPUT_DIR`)가 있으면 `<output_root>/<run_id>`. 셋째, `<입력 폴더>/ringpepcert_out/<run_id>`. 셋째만, 만들 수 없을 때 `<홈>/RingpepCert/runs/<run_id>`로 물러나고 그 사실을 경고에 적는다. 첫째와 둘째는 만들 수 없으면 `output_not_writable`이다. 허용 폴더는 대화에서 넘어온 경로(입력, `output_dir`)만 묶고, 도구가 스스로 고르는 곳(상태 폴더, `output_root`, 홈 폴더로 물러난 곳)은 묶지 않는다.
- 소스 체크아웃에서 실행할 때의 보호. 패키지 위쪽에 프로젝트 이름이 `ringpepcert`인 `pyproject.toml`이 있고 입력이 `<체크아웃>/data/raw` 아래에 있으면, 셋째 자리 대신 `<체크아웃>/results/runs/<run_id>`에 쓰고 경고한다. 설치된 패키지에는 체크아웃이 없으므로 이 규칙이 적용되지 않는다.
- `analyze_case`의 경고에는 번들의 `notice` 또는 근거 전용 실행의 이유, `input_notes`, 그리고 `unmapped_components`가 비어 있지 않을 때 폐환 길이를 내지 않는 링커 잔기의 id가 들어간다.

### 3.8 `cli.py`, `mcp_server.py`

| 명령 | 대응 함수 | 표준 출력 |
|---|---|---|
| `ringpepcert validate PATH [--peptide-chain X ...] [--receptor-chain Y ...] [--case NAME] [--condition NAME]` | `core.validate_case` | `ValidationResult` JSON |
| `ringpepcert analyze PATH_OR_HANDLE [--bundle ID] [--out DIR] [--request-id R] [--peptide-chain X ...] [--receptor-chain Y ...] [--case NAME] [--condition NAME] [--lang ko\|en]` | 인자가 `case_` + 16진수 16자이면 바로 `analyze_case`, 아니면 `validate_case` 뒤 `analyze_case` | `RunStatus` JSON. 검증에서 handle이 나오지 않으면 `ValidationResult` JSON |
| `ringpepcert report RUN_ID [--top-n 5] [--withheld-n 10] [--lang ko\|en]` | `core.get_report` | `ReportSummary` JSON |
| `ringpepcert bundles` | `predict.bundle.list_bundles`, `rejected_bundles` | `{"bundles": [...], "rejected": [...]}`. `rejected`의 항목은 `file`과 `ErrorItem`의 `code`, `message`, `hint`, `path`다 |
| `ringpepcert mcp [DIR]... [--transport stdio] [--allow-dir D ...]` | `mcp_server.main(argv)` | MCP 메시지 전용 |

명령 이름 앞에 두는 전역 옵션은 `--state-dir DIR`, `--bundle-dir DIR`(반복), `--allow-dir DIR`(반복), `--lang ko|en`, `--version`이다. `--allow-dir`를 주면 CLI도 경로를 제한하며, 이때 상대 경로인 `PATH`와 `--out`은 `cli.py`가 작업 디렉터리 기준 절대 경로로 바꿔 코어에 넘긴다. handle로 `analyze`를 부르면 `--peptide-chain`, `--receptor-chain`, `--case`, `--condition`은 쓰지 않고 그 사실을 표준 오류에 적는다.

표준 출력에는 명령마다 JSON 문서 하나만 쓴다. 문서는 ASCII만 쓰고 그 밖의 글자는 `\uXXXX`로 적는다. Windows PowerShell 5.1이 프로그램 출력을 콘솔 코드 페이지로 풀어 한글 경로를 깨뜨리기 때문이다. `--help`는 예외로, 표준 출력에 일반 글을 쓴다. 사람이 읽는 안내(오류와 `hint`, 경고, 질문, 번들 종류 표지)는 표준 오류에 UTF-8로 보낸다. 종료 코드는 쓸 수 있는 결과 0, 입력 문제 2(명령줄 사용법 오류 포함), 내부 오류 1이다. `validate`는 handle이 나오고 상태가 `supported` 또는 `unsupported`일 때만 0이고, `analyze`는 `completed` 또는 `partial`일 때 0이다.

MCP 도구는 `validate_case(path, peptide_chains?, receptor_chains?, case_choice?, condition?)`, `analyze_case(case_handle, bundle_id?, request_id?, output_dir?)`, `get_report(run_id, top_n?)` 세 개다. 반환형은 `contracts.py`의 Pydantic 모델이다. `get_report` 도구는 `withheld_n`을 받지 않아 코어의 기본값 10을 쓰고, 실패하면 오류의 코드·문장·`hint`를 담은 `ToolError`를 낸다. 도구 인자로 들어온 경로는 항상 허용 폴더로 제한한다.

`Question.id`는 `choose_case`, `declare_roles`, `declare_condition` 셋이다. `declare_condition`은 호환 번들이 없고, 조건을 `case.json`도 `condition` 인자도 말하지 않았고, 그 엔진을 다루는 설치된 번들 중 적어도 하나가 자기가 적은 조건 아래에서는 이 사례를 채점할 수 있을 때만 묻는다. 선택지는 그런 조건들과 `unknown`이다. 이때 결과는 `needs_input`이고 `case_handle`을 내지 않으며, 답은 `validate_case`의 `condition` 인자로 준다. `condition="unknown"`도 답이며 근거 전용 실행으로 이어진다. 질문 문장은 선택지마다 뜻을 붙인다. 뜻은 `core.CONDITION_MEANINGS`에 있고, 거기 없는 조건 이름은 이름만 보인다. 내장 B2 번들이 `protenix-v2`를 `holo_receptor_template_given`으로 제한하므로, 0.2.0.dev0부터는 내장 번들만 있어도 Protenix 폴더마다 이 질문이 나온다(0.1.0에서는 내장 번들의 조건이 모두 `"*"`라서 나오지 않았다). 서버의 `INSTRUCTIONS`, `validate_case`의 `condition` 인자 설명, 스킬 문서가 "사용자에게 묻고, 사용자가 그렇다고 할 때만 `holo_receptor_template_given`을 넘긴다"는 같은 규칙을 적는다.

상태가 `unsupported`인데 `case_handle`이 있는 경우의 규칙은 하나다. 사용자에게 이 입력에는 확률이 없다고 알리고(이유는 `warnings`에 있다), `analyze_case`와 `get_report`로 이어 가서 결과를 근거 전용으로 제시한다. 같은 규칙을 `core.UNSUPPORTED_NEXT_STEP`(`next_step`), 서버의 `INSTRUCTIONS`, `validate_case` 도구 설명, 스킬 문서가 함께 적는다.

`mcp_server.main(argv)`는 인자(`DIR`..., `--allow-dir`, `--state-dir`, `--bundle-dir`, `--lang`, `--transport`)를 읽고 `configure(...)`로 이 프로세스의 설정을 정한 뒤 stdio로 서비스한다. `--transport`는 `stdio`만 받고 다른 값이면 종료 코드 2로 끝난다. 시작할 때 허용 폴더, `no_allowed_folder_notice`의 문장(해당할 때), 상태 폴더, 설치된 번들의 id와 종류, 거부된 번들 파일을 로그(표준 오류)에 남긴다. `main`과 CLI는 `load_settings`에 `output_dir`를 넘기지 않으므로, `output_root`는 환경변수 `RINGPEPCERT_OUTPUT_DIR`로 정한다.

## 4. 실행 폴더의 파일

| 파일 | 내용 |
|---|---|
| `result.json` | `CaseResult` 전체 |
| `summary.json` | `ResultHeader`만 |
| `contacts_scored.csv` | 채점된 후보 전체 |
| `contacts_withheld.csv` | 보류된 후보 전체와 사유 |
| `pair_features.csv` | 후보별 다섯 거리와 특징 |
| `report.html` | 사람이 읽는 보고서 |
| `run.json` | 실행 기록. 키는 `run_id`, `case_handle`, `bundle_id`, `bundle_kind`, `label_basis`, `bundle_sha256`, `request_id`, `tool_version`, `report_lang`, `started`, `finished`, `input_sha256`이다 |

## 5. 연구 경로 (`research/`, `scripts/research/`)

연구 경로는 배포 묶음에 들어가지 않는다. 배포 경로의 어떤 모듈도 이 패키지를 import하지 않으며, `tests/unit/test_import_boundary.py`가 이를 검사한다. scikit-learn, scipy, pandas는 여기서만 쓴다.

| 모듈 | 공개 함수 | 책임 |
|---|---|---|
| `splits.py` | `read_dev_table`, `filter_dev`, `dev_cases`, `frozen_split_digest(freeze_files)`, `check_split_file(path, freeze_files) -> SplitFileCheck`, `group_key` | split 파일을 읽고 DEV가 아닌 행을 만나면 `SplitViolation`으로 멈춘다. split 파일의 SHA-256을 `configs/FREEZE_v*.sha256`에 적힌 값과 비교한다 |
| `metrics.py` | `hierarchy`, `hierarchical_weights`, `hierarchical_brier`, `group_bootstrap`, `paired_group_bootstrap`, `reliability_table`, `distinct_ids` | 그룹 → 사례 → 잔기쌍 계층 가중 Brier와 그룹 bootstrap. 식별자 열에 종류가 섞여 있거나 같은 id가 두 표기로 있으면 `ValueError`로 멈춘다 |
| `calibration.py` | `gate_group_kfold`, `group_folds`, `fit_isotonic`, `oof_isotonic` | 그룹 단위 fold 배정과 fold 밖 isotonic 보정. `gate_group_kfold(groups, n_splits=5)`는 게이트 실행(`scripts/gates/g3_headroom.py`)이 쓴 scikit-learn `GroupKFold`(섞지 않음, seed 없음)의 배정을 그대로 재현한다. 그룹 id를 정수로 바꾼 뒤 배정하므로, 글자로 읽은 id(`"10"`과 `"2"`)도 게이트와 같은 fold를 받고, 정수가 아닌 id는 `ValueError`로 거부한다. `group_folds(groups, n_splits, seed)`는 id를 글자 순서로 정렬해 seed로 섞은 뒤 돌아가며 나눈다. `oof_isotonic`은 `fold_of_group`으로 받은 배정을 쓰고, 받지 않으면 `group_folds`를 쓴다 |
| `bundle_builder.py` | `build_b2_bundle(pairs, *, ..., weighting="none", split_table, split_check=None)`, `check_unique_pairs`, `require_two_classes`, `table_c_star_source`, `write_bundle` | 쌍 단위 표에서 B2 기준선 번들(JSON)을 만든다. `weighting`(`WEIGHTINGS`)은 `none`(기본. 표본 가중치 없이 적합하며, 게이트가 등록된 B2를 적합한 방식이다), `uniform`(모든 행 가중치 1. scikit-learn에서 `none`과 같은 적합), `hierarchical`(행 가중치 `1/(S·m_g·n_i)`. P3 모델 보정기용 설정이고 B2용이 아니다) 중 하나다 |

`build_b2_bundle`이 지키는 규칙은 다음과 같다. `split_table`은 필수이고 표의 모든 사례가 DEV인지 항상 검사한다. 표에는 `case_pdb`, `case_chain`, `peptide_residue_id`, `receptor_residue_id`, `k_label`, `y` 열이 있어야 하고, 같은 쌍이 두 행에 있으면 멈춘다. 라벨이 한 클래스뿐이면 멈춘다. `c_star_A`는 `names.C_STAR_A`와 같아야 하고, 표에 `c_star_A` 열이 있으면 그 값과도 대조한다. 번들의 `training`에는 split 파일의 이름과 SHA-256, 동결 여부(`split_frozen`), 문턱의 출처(`c_star_A_source`), 가중 방식(`weighting`), 단위 수가 적히고, 스크립트가 fold 밖 진단(`dev_oof_single_class_folds`, `dev_oof_rows_out_of_range`)을 더한다. 호출자가 넘긴 `training` 항목이 이 키들과 겹치면 멈춘다.

fold 밖 Brier는 "이 절차로 적합한 보정기"의 성능을 추정한다. 번들에 싣는 보정기는 DEV 전체로 다시 적합한 것이다. 한 fold에 한 클래스만 있으면 그 fold의 기여가 정해지지 않으므로 빌더는 멈춘다. 보정기와 fold 밖 Brier는 표의 행, 곧 실험 구조에서 두 잔기가 관측되고 라벨을 정할 수 있는 후보 쌍에 대한 것이다. 그래서 `p_contact`는 "쌍이 실험 구조에서 관측 가능하고 라벨을 정할 수 있다는 조건 아래의 접촉 확률"이다. 도구는 `k_label`을 모든 후보에 같은 방식으로 세므로 사상 자체는 그대로 맞지만, 실험 구조에서 관측되지 않거나 라벨이 정해지지 않았을 쌍에 붙는 값은 이 자료로 확인할 수 없는 외삽이다. 그런 쌍의 수는 번들 `training`의 `population_*` 항목에 적는다.

명령줄 진입점은 네 개다. 모두 종료 코드 0(성공), 2(입력 문제. 아무것도 쓰지 않는다)를 쓴다.

| 스크립트 | 인자 | 하는 일 |
|---|---|---|
| `scripts/research/make_dev_pairs.py` | `--shards`, `--split`, `--out`, `--allow-unfrozen-split`, `--overwrite` | 게이트의 사례별 쌍 파일(`<PDB>_<CHAIN>.csv`)에서 DEV 쌍 단위 표 `pairs_DEV.csv`와 `MANIFEST.json`을 만든다(R-04). 파일 이름은 split 파일의 DEV 사례로 만들며 TEST 파일은 열지 않고 개수만 센다. 행의 사례·split·그룹이 파일 이름이나 split 파일과 다르거나 값이 게이트 정의에 어긋나면 멈춘다. `k_label`은 `5 × b2_k45`(정수 0~5)다. 잔기 열은 게이트 대응 목록의 위치이지 도구의 잔기 id가 아니다. `MANIFEST.json`에는 스크립트·split 파일·열어 본 파일·결과 표의 SHA-256과 개수가 적힌다 |
| `scripts/research/build_b2_bundle.py` | `--pairs`, `--split`, `--out`, `--bundle-id`, `--label-basis`, `--c-star-A`, `--created`, `--bundle-kind`, `--engine`, `--condition`(기본 `holo_receptor_template_given`), `--label-basis-detail`, `--exclude-case`, `--folds`, `--weighting`, `--gate-report`, `--notice-template`, `--n-splits`, `--n-boot`, `--seed`, `--drop-undetermined`, `--allow-unfrozen-split`, `--overwrite` | 쌍 단위 표에서 B2 번들을 만들고 보고를 표준 출력에 JSON으로 낸다. 어느 인자가 필수인지는 `--help`가 말한다. split 파일이 동결된 것과 다르면 `--allow-unfrozen-split` 없이는 멈춘다. 아래 네 인자의 뜻은 표 다음에 적는다. 다른 스크립트는 `execute(argv, extra_training=...)`로 부르며, 이때 넘긴 항목이 `training`에 더해진다 |
| `scripts/research/population_audit.py` | `--pairs`, `--split`, `--out`, `--pretzel`, `--rcsb`, `--overwrite` | DEV 사례마다 도구의 후보 쌍(도구 자신의 `load_case`·`build_mapped_case`·`featurize`)과 보정기의 적합 행(`pairs_DEV.csv`)이 어떻게 겹치는지 센다. 도구 후보를 적합 행에 있음, 수용체 잔기 미관측, 펩타이드 잔기 미관측, 라벨 미결정으로 나누고, 적합 행 중 부착 성분(링커·캡) 행을 센다. 겹치는 행의 `k_label`이 하나라도 다르거나 짝이 맞지 않으면 아무것도 쓰지 않고 멈춘다. 게이트 대응 함수(`scripts/gates/correspond.py`)는 고치지 않고 import만 하며 바이트코드를 쓰지 않는다. 참조 구조의 PDB가 TEST 사례에도 쓰이면 그 파일을 열기 전에 멈춘다 |
| `scripts/research/build_b2_registered.py` | `--pairs`, `--split`, `--gate-report`, `--population-audit`, `--out`, `--created`, `--bundle-id`, `--overwrite` | 내장할 B2 번들을 등록된 절차로 만든다. `build_b2_bundle.py`의 인자를 고정하고(`--folds gate-groupkfold --weighting none --n-splits 5`, 등록된 bootstrap 수와 seed, 게이트 보고의 비교 집합에서 빠진 사례, 엔진 `protenix-v2`, 조건 `holo_receptor_template_given`, `label_basis` `provisional`), A5의 두 분모와 kappa를 게이트 보고의 `G5`에서 읽어 `label_basis_detail`에 넣는다. `--population-audit`의 표가 같은 `pairs_DEV.csv`(SHA-256)와 같은 비교 집합으로 계산된 것인지 확인한 뒤 `population_*`와 `p_contact_meaning`을 `training`에 넣는다. 만든 시점의 빌드 코드 SHA-256, Python·numpy·scikit-learn·pandas·ringpepcert 버전, 받은 명령줄을 `training`과 `<out>/build_report.json`에 함께 적는다. `build_report.json`이 이미 있으면 `--overwrite` 없이는 아무것도 만들지 않고 멈춘다 |

`build_b2_bundle.py`의 네 인자는 다음과 같다. `--folds`는 fold 밖 배정 방식이다. 기본값 `gate-groupkfold`는 `calibration.gate_group_kfold`이고, `seeded`는 `calibration.group_folds`(`--seed` 사용)다. `--weighting`의 기본값은 `none`이다. `--gate-report`는 게이트 보고(`gate_report.json`)에서 `G3.baselines.B2`와 `G3_pi_prerecorded`만 읽어 `training`에 따로 적는다. 등록된 절차(`gate-groupkfold`, `none`, fold 5개)일 때는 fold 밖 계층 Brier와 pooled Brier가 소수 여섯째 자리까지, 쌍·사례·그룹 수가 정확히 게이트와 같아야 하고, 다르면 아무것도 쓰지 않고 멈춘다. 다른 절차에서는 값을 적기만 하고 비교하지 않는다. `--notice-template`은 번들 안내문의 틀이며 `str.format`의 필드(`oof_brier`, `ci_low`, `ci_high`, `n_boot`, `engines`, `conditions`, `c_star_A`, `detail[...]` 등. 목록은 스크립트 docstring)로 채운다. 모르는 필드가 있으면 멈추고, 주지 않으면 빌더의 기본 안내문을 쓴다.

## 6. 배포 묶음 (`scripts/build_dist.py`, `packaging/`)

`scripts/build_dist.py`는 표준 라이브러리만 써서 묶음을 만든다. 같은 소스에서는 어느 운영체제에서 만들어도 같은 바이트가 나온다. zip 항목의 시각은 그 항목의 이름과 내용에서 계산하므로, 내용이 바뀐 파일만 시각이 바뀐다.

| 대상 (`--only`) | 파일 | 내용 |
|---|---|---|
| `uv-mcpb` | `ringpepcert-<버전>-uv.mcpb` | manifest 0.4의 uv 형식. 서버 폴더(`server.py`, `pyproject.toml`, `uv.lock`, `.python-version`, 패키지 소스) |
| `binary-mcpb` | `ringpepcert-<버전>-binary-<플랫폼>.mcpb` | PyInstaller 폴더형 빌드를 `server/`에 담는다. `--binary-dir`를 줄 때만 만든다 |
| `claude-plugin` | `ringpepcert-<버전>-claude-plugin.zip` | `.claude-plugin/plugin.json`, `.mcp.json`, 스킬, 서버 폴더 |
| `codex` | `ringpepcert-<버전>-codex.zip` | `codex-config.toml`, 스킬, 서버 폴더 |
| `example` | `ringpepcert-<버전>-example-cyc8_demo.zip` | 합성 예제 입력 |

서버 폴더의 `uv.lock`은 `packaging/server-uv.lock`에서 온다. `pyproject.toml`의 버전, 의존성, `requires-python`을 바꾸면 `python scripts/build_dist.py --update-lock`(uv와 네트워크 필요)으로 잠금 파일을 다시 만들어야 하고, 그러지 않으면 빌드가 종료 코드 2로 멈춘다. 빌드는 내장 번들 종류의 집합에 따라 manifest, 플러그인, 스킬의 설명 끝에 문장 하나를 붙이고, README 세 개(플러그인, Codex, 예제)에 같은 내용의 한국어 안내를 넣는다(`BUNDLE_STATE_TEXTS`). 종류가 `synthetic_fixture`뿐이면 "합성 예제 번들만 싣는다"는 문장이고, `synthetic_fixture`와 `baseline_b2_dev`이면 "실제 예측의 확률은 B2 기준선 번들에서만 나오며 그 범위는 Protenix-v2와 실험 수용체 주형 조건, DEV로만 보정, TEST 미평가, 잠정 라벨"이라는 문장이다. 그 밖의 집합에는 문장이 없으므로 빌드가 종료 코드 2로 멈춘다. 새 종류의 번들이 옛 설명을 단 채 배포되지 않게 하려는 것이다. CLI 도움말, 서버 `INSTRUCTIONS`, `pyproject.toml`의 설명은 같은 문장 하나(`cli.BUILT_IN_BUNDLES_NOTE`, `mcp_server.BUILT_IN_BUNDLES_NOTE`)를 쓰고, 시험이 그 문장을 내장 번들 종류에 묶는다. PEP 440의 개발 버전은 semver로 `0.1.0.dev0` → `0.1.0-0.dev.0`처럼 옮긴다. 설치 방법과 실기기 확인 상태는 [설치 안내](INSTALL.md)에 있다.
