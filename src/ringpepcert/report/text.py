"""Every user-visible sentence of the chat summary and the HTML report, in Korean and English.

``STRINGS[lang][key]`` is a ``str.format`` template. Both languages hold the same keys with
the same placeholders (``tests/unit/test_report_summary.py`` checks it). Values put into
a placeholder are never parsed again, so a residue id or a bundle notice that contains
braces is harmless.

Wording rules: no result value appears here except through a placeholder, so a sentence
can only repeat what the result header records. No threshold for "good" or "bad" is
stated anywhere, because none is registered.
"""

from __future__ import annotations

from ..settings import DEFAULT_LANG, SUPPORTED_LANGS

_KO: dict[str, str] = {
    # ------------------------------------------------------------------ labels of coded values
    "kind_synthetic_fixture": "합성 예제(synthetic_fixture)",
    "kind_baseline_b2_dev": "B2 기준선 번들, DEV 자료로 보정(baseline_b2_dev)",
    "kind_provisional_dev": "잠정 DEV 번들(provisional_dev)",
    "kind_frozen_release": "동결된 배포 번들(frozen_release)",
    "label_basis_not_applicable": "해당 없음(not_applicable)",
    "label_basis_provisional": "잠정(provisional)",
    "label_basis_confirmed": "확정(confirmed)",
    "label_basis_indeterminate": "판정 불가(indeterminate)",
    "status_unmapped": "대응 실패(unmapped)",
    "status_unscorable": "채점 불가(unscorable)",
    "status_withheld_by_policy": "정책상 보류(withheld_by_policy)",
    "roles_source_declared": "입력 파일에 선언된 역할(declared)",
    "roles_source_arguments": "호출 인자로 지정한 역할(arguments)",
    "roles_source_inferred": "포즈 파일에서 추정한 역할(inferred)",
    "value_missing": "기록 없음",
    # ------------------------------------------------------------------ reason codes and flags
    "reason_missing_pose_atoms": "잔기가 하나 이상의 포즈에 없습니다.",
    "reason_atom_set_differs": "잔기의 중원자(heavy atom) 이름 구성이 포즈마다 다릅니다.",
    "reason_no_compatible_bundle": "입력에 맞는 모델 번들(model bundle)이 없어 확률을 계산하지 않았습니다.",
    "reason_missing_feature": "번들이 요구하는 특징(feature) 값이 없습니다.",
    "reason_policy_min_poses": "거리를 잴 수 있는 포즈 수가 번들 정책이 요구하는 최소 포즈 수보다 적습니다.",
    "reason_out_of_calibration_range": (
        "원점수(raw score)가 보정 범위(calibration range) 밖입니다. 채점된 쌍에서는 범위의 끝 값으로 "
        "잘라 확률을 계산했다는 표시이고, 보류된 쌍에서는 번들 정책에 따른 보류 사유입니다."
    ),
    "reason_roles_inferred": (
        "사슬 역할을 사용자가 지정하지 않아 포즈 파일의 공유결합과 사슬 길이로 추정했습니다."
    ),
    "reason_item": "{code} {count}건: {text}",
    "reason_item_unknown": "{code} {count}건",
    # ------------------------------------------------------------------ chat interpretation
    "interp_p_contact": (
        "p_contact는 후보쌍이 실험 구조(experimental structure)에서 접촉으로 관측될 확률입니다. "
        "후보쌍은 포즈 {n_poses}개 중 하나 이상에서 최소 중원자 거리(minimum heavy-atom distance)가 "
        "{radius} Å 이하인 펩타이드 잔기와 수용체 잔기의 쌍이고, 접촉은 실험 구조에서 그 거리가 "
        "{c_star} Å 이하인 경우입니다. k_label은 같은 기준으로 접촉을 예측한 포즈 수입니다."
    ),
    "interp_not_affinity": (
        "p_contact는 결합 친화도(binding affinity)가 아니고 개별 포즈의 품질 점수도 아닙니다."
    ),
    "interp_synthetic": (
        "이 실행은 합성 예제(synthetic fixture) 번들을 사용했습니다. 확률 값은 도구의 동작을 보여 주는 "
        "예시이며 성능의 근거가 없습니다."
    ),
    "interp_bundle": "모델 번들(model bundle) ID는 {bundle_id}입니다. 번들 종류는 {kind}입니다.",
    "interp_notice": "번들에 적힌 안내문은 다음과 같습니다. {notice}",
    "interp_scope": (
        "이 실행에 기록된 예측 엔진(prediction engine)은 {engine}, 조건(condition)은 {condition}입니다. "
        "보정 범위(calibration scope)는 번들이 정하며, 엔진이나 조건이 그 범위와 다른 입력에서는 "
        "확률을 보정된 값으로 볼 수 없습니다."
    ),
    "interp_scope_evidence": (
        "이 실행에 기록된 예측 엔진(prediction engine)은 {engine}, 조건(condition)은 {condition}입니다."
    ),
    "interp_condition_unknown": (
        "입력에 조건이 기록되어 있지 않아(unknown) 번들의 보정 조건과 같은지 확인할 수 없습니다."
    ),
    "interp_label_basis": "번들에 기록된 라벨 근거(label basis)는 {label_basis}입니다.",
    "interp_label_basis_detail": "라벨 근거의 세부 기록은 다음과 같습니다. {detail}",
    "interp_label_provisional": (
        "라벨 근거가 잠정(provisional)이므로 결과를 전달할 때 이 사실을 함께 밝혀야 합니다."
    ),
    "interp_evidence_only": (
        "이 실행은 근거 전용(evidence-only) 실행입니다. 입력에 맞는 모델 번들(model bundle)이 없어 "
        "확률(p_contact)을 계산하지 않았습니다."
    ),
    "interp_support_counts": (
        "제공하는 값은 포즈 지지수(pose-support count)와 거리뿐입니다. k_label은 포즈 {n_poses}개 중 "
        "두 잔기의 최소 중원자 거리(minimum heavy-atom distance)가 {c_star} Å 이하인 포즈 수이고, "
        "k8은 {radius} Å 이하인 포즈 수입니다. 포즈 지지수는 확률이 아닙니다."
    ),
    "interp_roles_inferred": (
        "사슬 역할은 사용자가 지정하지 않아 포즈 파일의 공유결합과 사슬 길이로 추정했습니다. "
        "펩타이드 사슬: {peptide}. 수용체 사슬: {receptor}. 추정이 틀렸다면 사슬을 지정해 다시 "
        "실행해야 합니다."
    ),
    "interp_counts_empty": (
        "어느 포즈에서도 최소 중원자 거리가 {radius} Å 이하인 펩타이드-수용체 잔기쌍이 없어 후보쌍이 "
        "0개입니다."
    ),
    "interp_counts_all_scored": "후보쌍 {candidate}개 모두에 확률을 계산했습니다.",
    "interp_counts_split": (
        "후보쌍 {candidate}개 중 {scored}개에 확률을 계산했고 {withheld}개는 보류(withheld)했습니다."
    ),
    "interp_counts_evidence": "후보쌍 {candidate}개는 모두 확률 없이 보류(withheld) 목록에 있습니다.",
    "interp_withheld_meaning": (
        "보류된 쌍에는 확률이 없습니다. 보류는 접촉이 없다는 판정이 아니므로 접촉으로도 비접촉으로도 "
        "말할 수 없습니다."
    ),
    "interp_withheld_reasons": (
        "보류 사유 코드별 건수는 다음과 같습니다(한 쌍에 코드가 둘 이상 붙을 수 있습니다). {reasons}"
    ),
    "interp_unmapped": (
        "모든 포즈에서 같은 원자 구성으로 확인되지 않아 대응하지 못한 잔기가 {n}개 있습니다. "
        "이 잔기가 낀 후보쌍은 보류했습니다."
    ),
    "interp_pose_agreement": (
        "포즈 일치도(pose agreement)는 {value}입니다. 포즈별 접촉 집합({c_star} Å 기준) 사이의 "
        "쌍별 Jaccard 지수 중앙값이며 포즈 쌍 {n_pairs}개로 계산했습니다. 탐색적 지표(exploratory "
        "indicator)이고 등록된 평가 지표가 아니며, 이 값으로 확률을 바꾸거나 쌍을 보류하지 않습니다."
    ),
    "interp_candidates_limit": (
        "후보 밖의 잔기쌍은 채점하지 않았습니다. 실험 구조 없이 계산한 결과이므로 실제 접촉 중 몇 개를 "
        "찾았는지(재현율, recall)는 알 수 없습니다."
    ),
    # ------------------------------------------------------------------ HTML: banner
    "title": "RingpepCert 접촉 확률 보고서",
    "banner_synthetic_title": "합성 예제(synthetic example) 결과입니다. 성능 근거가 없습니다.",
    "banner_synthetic_body": (
        "이 실행은 합성 예제 번들을 사용했습니다. 표의 확률은 도구의 동작을 보여 주는 예시 값이며 "
        "검증된 결과로 사용할 수 없습니다."
    ),
    "banner_evidence_title": "근거 전용(evidence-only) 실행입니다. 확률이 없습니다.",
    "banner_evidence_body": (
        "입력에 맞는 모델 번들(model bundle)이 없어 확률을 계산하지 않았습니다. 후보쌍마다 포즈 "
        "지지수와 거리만 제공합니다."
    ),
    "banner_bundle_title": "모델 번들(model bundle)로 계산한 결과입니다.",
    "banner_bundle_line": "번들 ID: {bundle_id} / 번들 종류: {kind} / 라벨 근거(label basis): {label_basis}",
    "banner_notice": "번들 안내문: {notice}",
    # ------------------------------------------------------------------ HTML: sections and tables
    "section_case": "사례 정보",
    "section_warnings": "주의 사항",
    "section_scored": "채점된 접촉",
    "section_withheld": "보류된 접촉",
    "section_legend": "사유 코드와 표시",
    "section_howto": "읽는 방법",
    "section_limits": "한계",
    "section_hashes": "입력과 번들의 해시",
    "row_case_id": "사례 ID",
    "row_engine": "예측 엔진",
    "row_condition": "조건",
    "row_poses": "포즈 수",
    "row_peptide_chains": "펩타이드 사슬",
    "row_receptor_chains": "수용체 사슬",
    "row_roles_source": "역할을 정한 방법",
    "row_c_star": "접촉 기준 거리 c*",
    "row_radius": "후보 반경",
    "row_counts": "후보쌍 수",
    "row_unmapped": "대응하지 못한 잔기",
    "row_pose_agreement": "포즈 일치도(탐색적 지표)",
    "row_tool_version": "도구 버전",
    "row_run_id": "실행 ID",
    "row_created": "생성 시각",
    "value_poses": "{n}개",
    "value_angstrom": "{value} Å",
    "value_counts": "후보 {candidate}개, 채점 {scored}개, 보류 {withheld}개",
    "value_unmapped": "{n}개: {ids}",
    "value_unmapped_more": "{n}개: {ids} 외 {more}개",
    "value_agreement": "{value} (포즈 쌍 {n_pairs}개의 Jaccard 지수 중앙값)",
    "value_agreement_none": "계산하지 않음 ({note})",
    "col_rank": "순번",
    "col_peptide": "펩타이드 잔기",
    "col_receptor": "수용체 잔기",
    "col_p": "p_contact",
    "col_k_label": "k_label",
    "col_k8": "k8",
    "col_min": "최소 거리 (Å)",
    "col_median": "중앙 거리 (Å)",
    "col_rank1": "1위 포즈 거리 (Å)",
    "col_flags": "표시",
    "col_status": "상태",
    "col_reasons": "사유 코드",
    "col_code": "코드",
    "col_meaning": "뜻",
    "col_file": "파일",
    "col_sha256": "SHA-256",
    "value_k_of_n": "{k}/{n}",
    "none_scored": "채점된 접촉이 없습니다.",
    "none_withheld": "보류된 접촉이 없습니다.",
    "scored_order": "p_contact가 큰 순서로 정렬했습니다. 값이 같으면 k_label이 큰 쌍, 중앙 거리가 짧은 쌍이 앞에 옵니다.",
    "withheld_order": "상태, k_label이 큰 순서, 중앙 거리가 짧은 순서로 정렬했습니다. 이 표의 쌍에는 확률이 없습니다.",
    "capped_note": "전체 {total}행 중 앞의 {shown}행만 표시했습니다. 전체 목록은 {file} 파일에 있습니다.",
    "withheld_reason_counts": "사유 코드별 건수(한 쌍에 코드가 둘 이상 붙을 수 있습니다): {reasons}",
    "legend_none": "이 결과에는 사유 코드나 표시가 없습니다.",
    # ------------------------------------------------------------------ HTML: how to read
    "howto_rows": (
        "표의 한 행은 펩타이드 잔기 하나와 수용체 잔기 하나의 쌍입니다. 잔기 ID는 "
        "'사슬:번호:잔기 이름' 형식입니다."
    ),
    "howto_p": (
        "p_contact는 그 쌍이 실험 구조(experimental structure)에서 최소 중원자 거리 {c_star} Å 이하로 "
        "관측될 확률입니다. 보정에 쓴 자료와 같은 엔진과 조건의 입력이라면, 같은 값 p를 받은 쌍들 가운데 "
        "실험 구조에서 접촉으로 관측되는 비율이 p에 가깝다는 뜻입니다. 개별 접촉의 세기나 중요도를 "
        "나타내지 않습니다."
    ),
    "howto_p_synthetic": (
        "이 보고서의 p_contact는 합성 예제 번들로 계산한 예시 값이므로 위의 해석을 실제 판단에 적용할 수 "
        "없습니다."
    ),
    "howto_p_evidence": "이 실행에는 p_contact가 없습니다. 아래의 포즈 지지수와 거리만 읽을 수 있습니다.",
    "howto_k": (
        "k_label은 포즈 {n_poses}개 중 그 쌍의 최소 중원자 거리(minimum heavy-atom distance)가 "
        "{c_star} Å 이하인 포즈 수이고, k8은 {radius} Å 이하인 포즈 수입니다. 경계값과 같은 거리는 "
        "기준 이내로 세고, 거리를 잴 수 없는 포즈는 세지 않습니다."
    ),
    "howto_distances": (
        "최소 거리와 중앙 거리는 포즈 {n_poses}개에서 잰 그 쌍의 최소 중원자 거리의 최솟값과 중앙값입니다. "
        "1위 포즈 거리는 순위 점수(ranking score)가 가장 높은 포즈에서 잰 값이며, 순위 점수가 없으면 "
        "비어 있습니다."
    ),
    "howto_rounding": (
        "표의 거리는 소수 셋째 자리로 반올림해 표시했습니다. k_label과 k8은 반올림하기 전의 거리로 센 "
        "값이므로 표시된 거리와 경계에서 다르게 보일 수 있습니다."
    ),
    "howto_withheld": (
        "보류된 접촉 표의 쌍에는 확률이 없습니다. 상태와 사유 코드는 확률을 내지 않은 이유를 나타내며, "
        "보류는 접촉이 없다는 판정이 아닙니다. 일부 포즈에서 거리를 잴 수 없는 쌍의 중앙 거리는 잴 수 "
        "있는 포즈만으로 구한 값입니다."
    ),
    "howto_files": (
        "전체 목록은 같은 폴더의 contacts_scored.csv, contacts_withheld.csv, pair_features.csv, "
        "result.json 파일에 있습니다."
    ),
    # ------------------------------------------------------------------ HTML: limits
    "limit_affinity": (
        "p_contact는 결합 친화도(binding affinity), 결합 자유에너지, 수소결합의 존재, 약효를 나타내지 "
        "않습니다."
    ),
    "limit_pose": (
        "p_contact는 개별 포즈의 품질 점수가 아닙니다. 포즈 {n_poses}개에서 얻은 값을 모아 잔기쌍 하나에 "
        "대해 계산한 값입니다."
    ),
    "limit_evidence": (
        "이 실행에는 확률이 없습니다. k_label과 k8은 포즈들이 그 쌍에 대해 서로 일치하는 정도를 보여 줄 "
        "뿐이며, 실험 구조에서 접촉이 관측될 확률이 아닙니다."
    ),
    "limit_candidates": (
        "후보쌍은 포즈 {n_poses}개 중 하나 이상에서 최소 중원자 거리가 {radius} Å 이하인 잔기쌍으로 "
        "한정됩니다. 후보 밖의 쌍은 채점하지 않았으며, 이는 접촉이 없다는 판정이 아닙니다."
    ),
    "limit_recall": (
        "실험 구조 없이 계산한 결과이므로 실제 접촉 중 몇 개를 찾았는지(재현율, recall)는 이 보고서에서 "
        "계산할 수 없습니다."
    ),
    "limit_scope": (
        "확률은 모델 번들이 보정된 예측 엔진과 조건에 해당하는 입력에서만 보정된 값으로 볼 수 있습니다. "
        "보정 범위는 번들이 정하며 이 보고서는 번들에 기록된 내용만 옮겨 적습니다."
    ),
    "limit_agreement": (
        "포즈 일치도는 탐색적 지표이며 등록된 평가 지표가 아닙니다. 포즈들이 서로 다른 결합 양식을 "
        "가리키면 쌍별 확률만으로 사례 전체를 판단하기 어렵습니다. 이 값으로 확률을 바꾸거나 쌍을 "
        "보류하지 않습니다."
    ),
    "limit_atoms": "거리 계산에는 중원자만 사용했습니다. 수소와 물 분자는 제외했습니다.",
    # ------------------------------------------------------------------ HTML: bottom
    "hash_bundle": "모델 번들 SHA-256",
    "hash_bundle_none": "모델 번들을 사용하지 않았습니다.",
    "hash_inputs": "입력 파일 SHA-256",
    "hash_inputs_none": "입력 파일 해시가 기록되어 있지 않습니다.",
    "footer": "RingpepCert {tool_version} / 실행 ID {run_id}",
}

_EN: dict[str, str] = {
    # ------------------------------------------------------------------ labels of coded values
    "kind_synthetic_fixture": "synthetic example (synthetic_fixture)",
    "kind_baseline_b2_dev": "B2 baseline bundle, calibrated on DEV data (baseline_b2_dev)",
    "kind_provisional_dev": "provisional DEV bundle (provisional_dev)",
    "kind_frozen_release": "frozen release bundle (frozen_release)",
    "label_basis_not_applicable": "not applicable (not_applicable)",
    "label_basis_provisional": "provisional",
    "label_basis_confirmed": "confirmed",
    "label_basis_indeterminate": "indeterminate",
    "status_unmapped": "unmapped",
    "status_unscorable": "unscorable",
    "status_withheld_by_policy": "withheld by policy (withheld_by_policy)",
    "roles_source_declared": "declared in the input files (declared)",
    "roles_source_arguments": "given as call arguments (arguments)",
    "roles_source_inferred": "inferred from the pose files (inferred)",
    "value_missing": "not recorded",
    # ------------------------------------------------------------------ reason codes and flags
    "reason_missing_pose_atoms": "The residue is absent in at least one pose.",
    "reason_atom_set_differs": "The heavy-atom names of the residue differ between poses.",
    "reason_no_compatible_bundle": "No model bundle covers this input, so no probability was computed.",
    "reason_missing_feature": "A feature that the bundle needs has no value.",
    "reason_policy_min_poses": (
        "The distance can be measured in fewer poses than the bundle policy requires."
    ),
    "reason_out_of_calibration_range": (
        "The raw score lies outside the calibration range. On a scored pair it marks that the score was "
        "clipped to the end of the range before the probability was computed; on a withheld pair it is "
        "the reason the bundle policy withheld it."
    ),
    "reason_roles_inferred": (
        "The chain roles were not given by the user; they were inferred from the covalent links and "
        "chain lengths in the pose files."
    ),
    "reason_item": "{code} x {count}: {text}",
    "reason_item_unknown": "{code} x {count}",
    # ------------------------------------------------------------------ chat interpretation
    "interp_p_contact": (
        "p_contact is the probability that a candidate pair is observed as a contact in the experimental "
        "structure. A candidate pair is a peptide residue and a receptor residue whose minimum heavy-atom "
        "distance is {radius} Å or less in at least one of the {n_poses} poses; a contact means that this "
        "distance is {c_star} Å or less in the experimental structure. k_label is the number of poses "
        "that predict the contact by the same criterion."
    ),
    "interp_not_affinity": (
        "p_contact is not a binding affinity and not a quality score of an individual pose."
    ),
    "interp_synthetic": (
        "This run used the synthetic example bundle (synthetic fixture). The probabilities illustrate how "
        "the tool works and carry no performance evidence."
    ),
    "interp_bundle": "The model bundle id is {bundle_id}. The bundle kind is {kind}.",
    "interp_notice": "The notice written in the bundle reads: {notice}",
    "interp_scope": (
        "The prediction engine recorded for this run is {engine} and the condition is {condition}. The "
        "calibration scope is set by the bundle; for an input whose engine or condition differs from that "
        "scope the probabilities cannot be taken as calibrated."
    ),
    "interp_scope_evidence": (
        "The prediction engine recorded for this run is {engine} and the condition is {condition}."
    ),
    "interp_condition_unknown": (
        "The input does not record a condition (unknown), so it cannot be checked against the condition "
        "the bundle was calibrated for."
    ),
    "interp_label_basis": "The label basis recorded in the bundle is {label_basis}.",
    "interp_label_basis_detail": "The recorded details of the label basis are: {detail}",
    "interp_label_provisional": (
        "The label basis is provisional; state this whenever the result is passed on."
    ),
    "interp_evidence_only": (
        "This is an evidence-only run. No model bundle covers this input, so no probability (p_contact) "
        "was computed."
    ),
    "interp_support_counts": (
        "Only pose-support counts and distances are given. k_label is the number of poses, out of "
        "{n_poses}, in which the minimum heavy-atom distance between the two residues is {c_star} Å or "
        "less; k8 is the number in which it is {radius} Å or less. A pose-support count is not a "
        "probability."
    ),
    "interp_roles_inferred": (
        "The chain roles were not given by the user; they were inferred from the covalent links and chain "
        "lengths in the pose files. Peptide chains: {peptide}. Receptor chains: {receptor}. If this is "
        "wrong, run again with the chains stated."
    ),
    "interp_counts_empty": (
        "No peptide-receptor residue pair has a minimum heavy-atom distance of {radius} Å or less in any "
        "pose, so there are 0 candidate pairs."
    ),
    "interp_counts_all_scored": "A probability was computed for all {candidate} candidate pairs.",
    "interp_counts_split": (
        "Of {candidate} candidate pairs, {scored} received a probability and {withheld} were withheld."
    ),
    "interp_counts_evidence": (
        "All {candidate} candidate pairs are in the withheld list, without a probability."
    ),
    "interp_withheld_meaning": (
        "A withheld pair has no probability. Withholding is not a finding of no contact, so such a pair "
        "can be called neither a contact nor a non-contact."
    ),
    "interp_withheld_reasons": (
        "Counts by withholding reason code (one pair can carry more than one code): {reasons}"
    ),
    "interp_unmapped": (
        "{n} residue(s) could not be mapped because they do not have the same atoms in every pose. "
        "Candidate pairs that involve them were withheld."
    ),
    "interp_pose_agreement": (
        "The pose agreement is {value}. It is the median pairwise Jaccard index of the per-pose contact "
        "sets (at {c_star} Å), computed over {n_pairs} pose pairs. It is an exploratory indicator, not a "
        "registered metric; no probability is changed and no pair is withheld because of it."
    ),
    "interp_candidates_limit": (
        "Residue pairs outside the candidate set were not scored. The result is computed without an "
        "experimental structure, so the share of true contacts that was found (recall) is unknown."
    ),
    # ------------------------------------------------------------------ HTML: banner
    "title": "RingpepCert contact probability report",
    "banner_synthetic_title": "Synthetic example result. It carries no performance evidence.",
    "banner_synthetic_body": (
        "This run used the synthetic example bundle. The probabilities in the tables illustrate how the "
        "tool works and cannot be used as a validated result."
    ),
    "banner_evidence_title": "Evidence-only run. There are no probabilities.",
    "banner_evidence_body": (
        "No model bundle covers this input, so no probability was computed. Only pose-support counts and "
        "distances are given for each candidate pair."
    ),
    "banner_bundle_title": "Result computed with a model bundle.",
    "banner_bundle_line": "Bundle id: {bundle_id} / bundle kind: {kind} / label basis: {label_basis}",
    "banner_notice": "Bundle notice: {notice}",
    # ------------------------------------------------------------------ HTML: sections and tables
    "section_case": "Case",
    "section_warnings": "Warnings",
    "section_scored": "Scored contacts",
    "section_withheld": "Withheld contacts",
    "section_legend": "Reason codes and flags",
    "section_howto": "How to read",
    "section_limits": "Limits",
    "section_hashes": "Input and bundle hashes",
    "row_case_id": "Case id",
    "row_engine": "Prediction engine",
    "row_condition": "Condition",
    "row_poses": "Poses",
    "row_peptide_chains": "Peptide chains",
    "row_receptor_chains": "Receptor chains",
    "row_roles_source": "How the roles were decided",
    "row_c_star": "Contact cutoff c*",
    "row_radius": "Candidate radius",
    "row_counts": "Candidate pairs",
    "row_unmapped": "Residues not mapped",
    "row_pose_agreement": "Pose agreement (exploratory)",
    "row_tool_version": "Tool version",
    "row_run_id": "Run id",
    "row_created": "Created",
    "value_poses": "{n}",
    "value_angstrom": "{value} Å",
    "value_counts": "{candidate} candidates, {scored} scored, {withheld} withheld",
    "value_unmapped": "{n}: {ids}",
    "value_unmapped_more": "{n}: {ids} and {more} more",
    "value_agreement": "{value} (median Jaccard index over {n_pairs} pose pairs)",
    "value_agreement_none": "not computed ({note})",
    "col_rank": "No.",
    "col_peptide": "Peptide residue",
    "col_receptor": "Receptor residue",
    "col_p": "p_contact",
    "col_k_label": "k_label",
    "col_k8": "k8",
    "col_min": "Min distance (Å)",
    "col_median": "Median distance (Å)",
    "col_rank1": "Top-ranked pose distance (Å)",
    "col_flags": "Flags",
    "col_status": "Status",
    "col_reasons": "Reason codes",
    "col_code": "Code",
    "col_meaning": "Meaning",
    "col_file": "File",
    "col_sha256": "SHA-256",
    "value_k_of_n": "{k}/{n}",
    "none_scored": "There are no scored contacts.",
    "none_withheld": "There are no withheld contacts.",
    "scored_order": "Ordered by p_contact, largest first; ties by larger k_label, then by shorter median distance.",
    "withheld_order": "Ordered by status, then larger k_label, then shorter median distance. Pairs in this table have no probability.",
    "capped_note": "Showing the first {shown} of {total} rows. The full list is in {file}.",
    "withheld_reason_counts": "Counts by reason code (one pair can carry more than one code): {reasons}",
    "legend_none": "This result has no reason codes or flags.",
    # ------------------------------------------------------------------ HTML: how to read
    "howto_rows": (
        "Each row is one peptide residue paired with one receptor residue. A residue id has the form "
        "'chain:number:residue name'."
    ),
    "howto_p": (
        "p_contact is the probability that the pair is observed in the experimental structure with a "
        "minimum heavy-atom distance of {c_star} Å or less. For an input with the same engine and "
        "condition as the calibration data it means: among pairs that receive the same value p, the share "
        "observed as a contact in the experimental structure is close to p. It does not express the "
        "strength or the importance of an individual contact."
    ),
    "howto_p_synthetic": (
        "The p_contact values in this report come from the synthetic example bundle, so the reading "
        "above cannot be applied to a real decision."
    ),
    "howto_p_evidence": (
        "This run has no p_contact. Only the pose-support counts and distances below can be read."
    ),
    "howto_k": (
        "k_label is the number of poses, out of {n_poses}, in which the pair's minimum heavy-atom "
        "distance is {c_star} Å or less; k8 is the number in which it is {radius} Å or less. A distance "
        "equal to the cutoff counts as within; a pose in which the distance cannot be measured is not "
        "counted."
    ),
    "howto_distances": (
        "Min distance and median distance are the minimum and the median, over the {n_poses} poses, of "
        "the pair's minimum heavy-atom distance. The top-ranked pose distance is the value in the pose "
        "with the highest ranking score; it is empty when no ranking scores were given."
    ),
    "howto_rounding": (
        "Distances are shown rounded to three decimals. k_label and k8 are counted on the unrounded "
        "distances, so they can differ from what the shown distance suggests at the cutoff."
    ),
    "howto_withheld": (
        "Pairs in the withheld table have no probability. Status and reason codes say why none was "
        "given; withholding is not a finding of no contact. For a pair whose distance cannot be "
        "measured in some poses, the median distance is taken over the poses where it can."
    ),
    "howto_files": (
        "The full lists are in contacts_scored.csv, contacts_withheld.csv, pair_features.csv and "
        "result.json in the same folder."
    ),
    # ------------------------------------------------------------------ HTML: limits
    "limit_affinity": (
        "p_contact does not express binding affinity, binding free energy, the presence of a hydrogen "
        "bond, or efficacy."
    ),
    "limit_pose": (
        "p_contact is not a quality score of an individual pose. It is computed for one residue pair "
        "from values collected over the {n_poses} poses."
    ),
    "limit_evidence": (
        "This run has no probabilities. k_label and k8 only show how far the poses agree on a pair; they "
        "are not the probability that the contact is observed in the experimental structure."
    ),
    "limit_candidates": (
        "Candidate pairs are limited to residue pairs whose minimum heavy-atom distance is {radius} Å or "
        "less in at least one of the {n_poses} poses. Pairs outside the candidate set were not scored, "
        "which is not a finding of no contact."
    ),
    "limit_recall": (
        "The result is computed without an experimental structure, so the share of true contacts that "
        "was found (recall) cannot be computed in this report."
    ),
    "limit_scope": (
        "The probabilities can be taken as calibrated only for inputs from the prediction engine and "
        "condition the model bundle was calibrated for. The calibration scope is set by the bundle; this "
        "report only copies what the bundle records."
    ),
    "limit_agreement": (
        "Pose agreement is an exploratory indicator, not a registered metric. When the poses point at "
        "different binding modes, per-pair probabilities say little about the case as a whole. No "
        "probability is changed and no pair is withheld because of it."
    ),
    "limit_atoms": "Distances use heavy atoms only. Hydrogens and water molecules are excluded.",
    # ------------------------------------------------------------------ HTML: bottom
    "hash_bundle": "Model bundle SHA-256",
    "hash_bundle_none": "No model bundle was used.",
    "hash_inputs": "Input file SHA-256",
    "hash_inputs_none": "No input file hashes are recorded.",
    "footer": "RingpepCert {tool_version} / run id {run_id}",
}

STRINGS: dict[str, dict[str, str]] = {"ko": _KO, "en": _EN}


def resolve_lang(lang: str | None) -> str:
    """Return a supported language code; anything else falls back to the default (Korean)."""
    code = (lang or "").strip().lower()
    return code if code in SUPPORTED_LANGS and code in STRINGS else DEFAULT_LANG


def tr(lang: str, key: str, **values: object) -> str:
    """Format the sentence ``key`` in ``lang``. A missing key is a programming error (KeyError)."""
    return STRINGS[resolve_lang(lang)][key].format(**values)


def coded_label(lang: str, prefix: str, value: str | None) -> str:
    """Readable label of a coded value (bundle kind, label basis, status, roles source).

    An unknown code is returned unchanged and a missing one as the "not recorded" text, so
    a newer contract value is still shown rather than hidden.
    """
    table = STRINGS[resolve_lang(lang)]
    if value is None:
        return table["value_missing"]
    return table.get(f"{prefix}_{value}", value)


def reason_text(code: str, lang: str) -> str:
    """One-line explanation of a reason code or flag; an unknown code is returned as-is."""
    return STRINGS[resolve_lang(lang)].get(f"reason_{code}", code)


def fmt_number(value: float, max_decimals: int, min_decimals: int = 0) -> str:
    """Fixed-point text with trailing zeros removed down to ``min_decimals`` places.

    This only changes how a stored number is written (``0.5`` not ``0.500000``); with
    ``max_decimals`` at least the precision the core stored, no digit is lost.
    """
    text = f"{float(value):.{max_decimals}f}"
    if "." not in text:
        return text
    whole, frac = text.split(".")
    frac = frac.rstrip("0")
    if len(frac) < min_decimals:
        frac = frac.ljust(min_decimals, "0")
    return f"{whole}.{frac}" if frac else whole


def fmt_angstrom(value: float) -> str:
    """A cutoff or radius in angstrom, e.g. ``4.5`` and ``8.0`` (no unit attached)."""
    return fmt_number(value, 3, 1)
