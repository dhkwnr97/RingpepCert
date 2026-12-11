# 합성 예제 입력

이 폴더의 파일은 전부 합성 자료다. `scripts/make_synthetic_example.py`가 수식으로 만든 좌표이며,
예측 엔진의 출력도 실험 구조도 아니다. 실제 구조를 재배포하지 않으려고 만든 것이고,
여기서 나온 숫자는 성능 근거가 아니다.

## 다시 만들기

```
uv run python scripts/make_synthetic_example.py            # 이 폴더를 다시 쓴다
uv run python scripts/make_synthetic_example.py --check    # 저장된 파일과 다르면 종료 코드 1
uv run python scripts/make_synthetic_example.py --report   # 잔기쌍별 포즈 지지수를 출력한다
```

파일을 손으로 고치지 않는다. 고칠 일이 있으면 스크립트를 고치고 다시 만든다.

## 예제 두 개

| 폴더 | 내용 | 쓰임 |
|---|---|---|
| `cyc8_demo/` | `case.json`, 포즈 `pose_0.cif`~`pose_4.cif`, 요약 `summary_0.json`~`summary_4.json`. 머리-꼬리로 닫힌 8잔기 펩타이드(사슬 H)와 30잔기 수용체(사슬 A). 역할과 폐환을 `case.json`에 선언했다 | 시연 경로. 엔진 이름이 `synthetic-fixture`라서 합성 번들 `synthetic-fixture-v1`로 채점된다 |
| `protenix_layout_demo/` | Protenix 출력 배치(`SYNTHETIC_FIXTURE_seq_Protenix/seed_101/predictions/`)를 흉내 낸 포즈 다섯 개와 요약 다섯 개. `case.json`이 없다. 10잔기 펩타이드(사슬 H, MLE 1개)가 탄소 3개짜리 링커(사슬 B)로 두 시스테인의 SG에 묶여 있고, NH2 캡(사슬 C)과 40잔기 수용체(사슬 A)가 있다 | 자동 탐색, `_struct_conn`으로 역할 추정, 조건 질문(`declare_condition`). `unknown`으로 답하면 근거 전용 실행이고, `holo_receptor_template_given`으로 답하면 B2 기준선 번들이 지어낸 좌표를 채점한다(그 확률은 어떤 복합체에 대한 근거도 아니다) |

두 예제 모두 다섯 포즈가 서로 다른 좌표계에 있다(실제 Protenix 출력과 같다). 포즈 사이에서 좌표를 직접
비교하면 틀린 값이 나오고, 포즈 안의 거리만 쓰면 아래 설계값이 나온다.

- 후보 잔기쌍(어느 한 포즈에서든 8 Å 이내) 가운데 4.5 Å 이내 포즈 수(`k_label`)가 0부터 5까지 모두 나온다.
- 8 Å 이내인 포즈가 하나뿐인 쌍이 여럿 있다.
- 모든 쌍·포즈 거리가 4.5 Å과 8 Å에서 0.01 Å 이상 떨어져 있어서, 소수 셋째 자리 반올림이나 읽는 쪽의
  부동소수점 정밀도 때문에 지지수가 바뀌지 않는다. 문턱과 정확히 같은 거리의 처리(`<=`)는 이 예제로
  확인할 수 없다.

`protenix_layout_demo`의 링커 성분 이름 `LIG`는 실제 화학 성분 사전 항목이 아니다(wwPDB가 사용자 정의
리간드용으로 비워 둔 이름이다). 요약 JSON의 `ranking_score` 등도 지어낸 값이다.

`protenix_layout_demo`의 파일은 Protenix 출력의 이름 규칙을 따르므로 도구는 엔진을 `protenix-v2`로
적는다. 엔진이 이 입력을 만든 것은 아니다. 그래서 파일 이름 앞부분(도구가 사례 이름으로 쓴다)을
`SYNTHETIC_FIXTURE_seq_Protenix`로 지었다. 이 예제의 보고서와 결과 파일에는 사례 이름에 SYNTHETIC이 들어간다.
