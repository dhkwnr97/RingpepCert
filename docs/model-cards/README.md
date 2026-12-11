# 모델 카드

RingpepCert에 들어 있는 모델 번들의 설명서다. 번들이 무엇을 계산하는지, 어떤 입력에 쓰는지, 무엇으로 맞췄는지, 그 수치가 무엇을 추정하고 무엇을 추정하지 않는지를 적는다.

| 번들 | 종류 | 라벨 근거 | 들어 있는 버전 | 카드 |
|---|---|---|---|---|
| `b2-dev-protenix-v2-v1` | `baseline_b2_dev` | `provisional` | 0.2.0.dev0부터 | [b2-dev-protenix-v2-v1.md](b2-dev-protenix-v2-v1.md) |
| `synthetic-fixture-v1` | `synthetic_fixture` | `not_applicable` | 0.1.0부터 | 없음. 확률은 손으로 적은 예시 숫자이고 어떤 자료에도 맞추지 않았다. 합성 예제 입력(`synthetic-fixture` 엔진)에만 쓰인다 |

도구는 번들을 고를 때 엔진과 조건이 맞는 번들만 쓰고, 보고서와 채팅 답의 맨 앞에 번들의 종류(`bundle_kind`), 라벨 근거(`label_basis`), 안내문(`notice`)을 적는다.
