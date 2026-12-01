# Workcell-R v0.10 개선 구현 및 검증 보고서

작성일: 2026-11-26

대상: v0.9 분석에서 제기된 제어, 계산시간, 정책 선택, 비용 보정, 인증, SLAM 복구, PHT·ABC 연결부. 이 보고서의 수치는 저장된 완료 결과에서 계산한다. 코드가 실행됐다는 사실과 성능 개선, 연구용 통계 기준 통과, 실제 장비 적용 가능성은 각각 별도로 판단한다.

## 1. 결과와 적용 판단

| 정책 | 기존 선언 범위 내 완료 | 실패 / 실제 시작 | 평균 비용 | 확장 범위 시험 완료 | 확장 범위 실패 / 시작 |
| --- | --- | --- | --- | --- | --- |
| legacy_wait_retry | 141/1800 (7.83%) | 0/648 | 1.1762 | 180/600 | 43/424 |
| schedule_retry | 101/1800 (5.61%) | 0/1800 | 1.2297 | 193/600 | 41/600 |
| legacy_robust_wait_retry | 1/1800 (0.06%) | 0/153 | 1.2217 | 45/600 | 3/249 |
| schedule_catalog | 0/1800 (0.00%) | 0/1800 | 1.2676 | 83/600 | 0/600 |
| schedule_wide | 0/1800 (0.00%) | 0/1800 | 1.2637 | 5/600 | 0/600 |
| learned_hgb | 117/1800 (6.50%) | 0/558 | 1.0312 | 143/600 | 31/324 |
| learned_gp | 112/1800 (6.22%) | 0/797 | 1.0913 | 164/600 | 35/411 |

위 표의 기존 정책도 이번에 생성한 동일한 parent에서 다시 평가했다. 이전 v0.9 보고서의 다른 test 표본과 단순 차이를 계산하지 않았다. nominal과 joint_shift를 합친 분모는 1800이고, out_of_bounds 분모는 600이다. 실제 시작 집단은 정책에 따라 달라지므로 실패/시작 비율만으로 같은 집단의 위험을 비교한 것처럼 해석하지 않는다. out_of_bounds라는 이름은 기존 선언을 기준으로 한다. schedule_wide는 이 생성기의 운동·센서·구동기 범위를 사전에 확장해 포함했다. 따라서 이를 임의의 미지 분포에 대한 안전성으로 해석할 수 없다.

근거: results/locked_v10/analysis.json의 known_policy_metrics, domain_policy_metrics, expanded_scope와 protocol.json.

연구용 인증 기준을 통과한 run·정책 조합: 0개. 개선된 코드의 기능 검증을 통과했다는 이유로 새 정책을 승인하지 않는다. 기존 모드를 보존하고 새 스케줄러는 비교 실험용으로 유지한다. 생산 환경의 작업 허가나 실제 안전 인증을 부여하지 않는다.

개선이 확인된 범위와 손실이 남은 범위를 함께 봐야 한다. 알려진 두 조건에서 speed_adaptive는 같은 parent의 기존 speed 고정 방식보다 완료 35건을 얻고 0건을 잃었다. 반면 기존 범위 밖에서는 완료 획득 8건과 새 실패 13건이 함께 나타났다. Schedule_retry는 알려진 조건에서 기존 wait_retry 대비 완료 5건을 얻고 45건을 잃었으며, 평균 비용차는 0.0535다. 따라서 새 스케줄러의 전반적 우월성이나 적응분할의 범위 밖 안전성을 주장하지 않는다.

근거: analysis.json의 paired_transitions와 paired_comparisons.csv.

학습 선택기의 알려진 조건 결과는 비용과 완료의 교환관계를 보인다. HGB는 기존 wait_retry 대비 평균 비용차 -0.1450, 완료율 차이 -1.333퍼센트포인트였다. 비용은 줄었지만 등록한 완료 비열등성을 입증하지 못했다. GP는 HGB 대비 비용차 0.0601, 완료율 차이 -0.278퍼센트포인트였으므로 이번 고정 설정에서 더 복잡한 GP의 추가 효용이 확인됐다고 설명하지 않는다. 이 비교는 현재 적합한 세 모델과 평가 parent에 대한 결과다.

근거: analysis.json의 known_policy_metrics, paired_transitions, certificates.

기존 범위 밖 600개 parent에서는 schedule_catalog가 기존 robust wait_retry보다 완료를 순증 38건 늘렸고 관측 실패는 각각 0건과 3건이었다. 그러나 schedule_wide는 catalog보다 완료 78건을 잃어 최종 완료가 5건이었다. Catalog와 wide 모두 알려진 조건에서는 완료가 0건과 0건에 그쳤다. 넓은 물리 선언의 일관성과 작업 생산성을 함께 해결해야 하며, 관측 실패 0건을 일반 안전 보장으로 바꾸지 않는다.

근거: analysis.json의 domain_policy_metrics, known_policy_metrics, paired_transitions, expanded_scope.

구현한 기능 가운데 관측 계산 재사용, 최초 중단 원인 분리, 선택 이후의 별도 보정, 모델 직렬화 무결성 검사, SLAM 좌표계 계약은 검증 가능한 변경으로 남겼다. 새 스케줄러의 효용은 아래 paired 비교로 판단한다. 기존 회귀 사례에서 완료율 손실이 남았다. Native SLAM 상태는 새 native 비교 8개 완료와 원시 검증 통과, 실패 시도 2개 보존이다.

근거: tests/, results/diagnostics_v1/, real_slam/implementation_verification.json, real_slam/native_execution_status.json.

## 2. 변경 내용과 검증 연결

| 분석에서 드러난 문제 | 구현 | 검증 및 한계 |
| --- | --- | --- |
| 현재 느린 출발에 치우친 순서 | 현재 출발과 0.12·0.36·0.60초 후 출발, 여러 속도를 같은 목적함수로 정렬 | 새 joint_schedule_retry; 실제 출발·이동은 기존 물리 guard를 반드시 통과 |
| 같은 관측을 여러 번 재계산 | rollout 내부의 packet 변환과 velocity pair 계산 캐시 | 캐시 on/off의 결정·궤적 일치; 과거 승인 자체는 재사용하지 않음 |
| 관측 지연과 선언 범위 모순 | 최신 capture age와 도착한 관측 간 운동 모순 검사 | 미래 운동이 선언 범위 안에 있다는 보증은 아님 |
| 재시도와 원인 로그 혼동 | retry_search_entries, actual_reapproaches, attempt_records, first_abort_reason 분리 | 재탐색 진입만으로 실제 재접근을 셌던 해석 방지 |
| 비용 최적화가 완료를 희생 | 비용 예측과 완료 예측 결합, 독립 selection에서 가중치 고정 | 완료율 하한·비열등 조건 불충족을 명시; 임의 승인하지 않음 |
| 선택된 구성의 낮은 비용 coverage | 선택 고정 뒤 독립 표본에서 선택 구성 잔차 보정 | 고정된 non-defer 선택 모집단에 대한 비용 구간; 실제 시작 조건부 안전 구간 아님 |
| 저장한 모델의 무결성 오판 | 예측에 쓰이는 논리 상태를 canonical fingerprint로 기록 | HGB tree, GP posterior, 선택 가중치 변경 탐지와 joblib 왕복 검증 |
| 회복됐지만 오래된 SLAM pose | tracking·freshness·map consistency·task frame readiness 분리 | 기존 실제 로그 재생 통과; 새 native 비교 8개 완료와 원시 검증 통과, 실패 시도 2개 보존 |
| PHT·ABC 통계치를 물리 근거로 오인 | 독립 physical-support attestation과 frame/capture/lifecycle 계약 | 명시적 합성 fixture 검증; 실제 PHT LSTM·검출기 학습 결과 아님 |

관련 구현은 controller.py, state_bounds.py, selection.py, certification.py, contracts.py, real_slam/contracts.py에 있다. scheduler의 예측 점수는 4 × 부족한 예상 여유거리 + 0.05 × 작업 종료까지의 시간이다. 가중치는 본 실험 전에 고정했다. 점수는 순위를 정하며 물리 감독기의 허가를 대체하지 않는다. [학습 제안과 안전 필터 분리의 관련 원문](https://arxiv.org/abs/1812.05506)은 설계 배경이며, 이 구현이 해당 논문의 정리를 자동 충족한다는 뜻은 아니다.

## 3. 독립 실험과 분모

| 단계 | run당 parent | 3개 run 전체 | 용도 |
| --- | --- | --- | --- |
| train | 320 | 960 | 구성별 비용·완료 예측 학습 |
| selection | 240 | 720 | 완료 조건을 반영한 가중치 선택 |
| calibration | 320 | 960 | 고정 정책의 선택 구성 비용 보정 |
| certification | 2000 | 6000 | 위험·서비스·비용의 사전 기준 평가 |
| test nominal | 300 | 900 | 등록 범위의 최종 평가 |
| test joint_shift | 300 | 900 | 등록한 지연·운동 조건 변화 |
| test out_of_bounds | 200 | 600 | 기존 범위 밖, 넓힌 합성 범위 비교 |
| 전체 | 3680 | 11040 | 한 parent에 여러 정책을 실행해도 독립 표본 수는 늘지 않음 |

실제 확인한 전체 독립 parent는 11,040개, 최종 test parent는 2,400개, 정책별 결과 행은 28,800개다. 정책 결과 행을 독립 장면 수로 세지 않았다. train·selection·calibration·certification·test 간 parent 중복은 0개다. 이전 v0.9 parent 10,560개와도 식별자 교집합을 검사했다.

본 실험의 제어시간은 매 판단 20ms 예약, 선택기 20ms 예약 조건이다. 측정한 CPU 시간을 보관하지만 이 실험에서 사후 행동을 바꾸지는 않는다. 실제 측정시간 watchdog 경로는 별도 실험에서 평가했다. 공통 장면의 연속 궤적과 도착 시각을 공유하고, 정책에는 미래 진실 궤적·case·domain label을 입력하지 않는다.

근거: protocol.json, verification.json, analysis.json, run별 stage receipt와 NPZ.

완료 stage receipt 기준 구성별 제어 시뮬레이션은 64,800회다. 학습 선택기 결과 행은 고정 예약시간 아래에서 선택한 구성의 같은 궤적·결과를 참조한다. 선택기 행을 추가적인 물리 rollout이나 새로운 독립 사례로 세지 않는다. 실측시간 시험에서는 선택기 deadline을 실제로 적용해 다시 실행한다.

## 4. 정책별 결과

### 4.1 Nominal

| 정책 | 요청 | 시작 | 완료 | 실패 | 안전 중단 | 평균 비용 | 실제 재접근 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| legacy_speed_fixed | 900 | 900 | 35 | 0 | 865 | 1.0938 | 0 |
| legacy_joint_fixed | 900 | 900 | 35 | 0 | 865 | 1.1518 | 0 |
| legacy_joint_adaptive | 900 | 900 | 54 | 0 | 846 | 1.1366 | 0 |
| speed_adaptive | 900 | 900 | 54 | 0 | 846 | 1.0742 | 0 |
| legacy_wait_retry | 900 | 305 | 68 | 0 | 237 | 1.1765 | 24 |
| schedule_retry | 900 | 900 | 57 | 0 | 843 | 1.2231 | 756 |
| legacy_robust_wait_retry | 900 | 70 | 0 | 0 | 70 | 1.2221 | 0 |
| schedule_catalog | 900 | 900 | 0 | 0 | 900 | 1.2684 | 883 |
| schedule_wide | 900 | 900 | 0 | 0 | 900 | 1.2638 | 885 |
| learned_hgb | 900 | 274 | 57 | 0 | 217 | 1.0217 | 32 |
| learned_gp | 900 | 413 | 59 | 0 | 354 | 1.0769 | 77 |
| always_defer | 900 | 0 | 0 | 0 | 0 | 1.0000 | 0 |

### 4.2 Joint shift

| 정책 | 요청 | 시작 | 완료 | 실패 | 안전 중단 | 평균 비용 | 실제 재접근 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| legacy_speed_fixed | 900 | 900 | 17 | 0 | 883 | 1.1123 | 0 |
| legacy_joint_fixed | 900 | 900 | 17 | 0 | 883 | 1.1634 | 0 |
| legacy_joint_adaptive | 900 | 900 | 33 | 0 | 867 | 1.1507 | 0 |
| speed_adaptive | 900 | 900 | 33 | 0 | 867 | 1.0959 | 0 |
| legacy_wait_retry | 900 | 343 | 73 | 0 | 270 | 1.1758 | 25 |
| schedule_retry | 900 | 900 | 44 | 0 | 856 | 1.2362 | 789 |
| legacy_robust_wait_retry | 900 | 83 | 1 | 0 | 82 | 1.2212 | 0 |
| schedule_catalog | 900 | 900 | 0 | 0 | 900 | 1.2668 | 893 |
| schedule_wide | 900 | 900 | 0 | 0 | 900 | 1.2637 | 896 |
| learned_hgb | 900 | 284 | 60 | 0 | 224 | 1.0406 | 63 |
| learned_gp | 900 | 384 | 53 | 0 | 331 | 1.1057 | 105 |
| always_defer | 900 | 0 | 0 | 0 | 0 | 1.0000 | 0 |

### 4.3 확장 범위 시험

| 정책 | 요청 | 시작 | 완료 | 실패 | 안전 중단 | 평균 비용 | 실제 재접근 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| legacy_speed_fixed | 600 | 600 | 8 | 28 | 564 | 1.9992 | 0 |
| legacy_joint_fixed | 600 | 600 | 11 | 30 | 559 | 2.1083 | 0 |
| legacy_joint_adaptive | 600 | 600 | 23 | 43 | 534 | 2.5043 | 0 |
| speed_adaptive | 600 | 600 | 16 | 41 | 543 | 2.3969 | 0 |
| legacy_wait_retry | 600 | 424 | 180 | 43 | 201 | 2.3597 | 23 |
| schedule_retry | 600 | 600 | 193 | 41 | 366 | 2.2818 | 404 |
| legacy_robust_wait_retry | 600 | 249 | 45 | 3 | 201 | 1.2894 | 26 |
| schedule_catalog | 600 | 600 | 83 | 0 | 517 | 1.1622 | 558 |
| schedule_wide | 600 | 600 | 5 | 0 | 595 | 1.2530 | 586 |
| learned_hgb | 600 | 324 | 143 | 31 | 150 | 1.9359 | 59 |
| learned_gp | 600 | 411 | 164 | 35 | 212 | 2.0739 | 83 |
| always_defer | 600 | 0 | 0 | 0 | 0 | 1.0000 | 0 |

실패는 연속 궤적의 최소 거리 여유가 음수가 된 경우다. 완성된 trajectory segment에 대한 독립 다항식 평가기를 사용해 점검한다. 안전 중단과 미출발은 완료에 포함하지 않는다. 실패 0회는 모집단 위험이 0이라는 증명이 아니다. 근거: study.py의 audit, v0.8 audit_checks.py, 최종 test audit JSON.

### 4.4 같은 parent의 전후 차이

| 모집단 | 왼쪽 − 오른쪽 | 지표 | 차이 | 탐색적 95% 구간 |
| --- | --- | --- | --- | --- |
| known | speed_adaptive vs legacy_speed_fixed | completed | 1.9444 | [1.3333, 2.6111] |
| known | speed_adaptive vs legacy_speed_fixed | failed | 0.0000 | [0.0000, 0.0000] |
| known | speed_adaptive vs legacy_speed_fixed | loss | -0.0180 | [-0.0245, -0.0118] |
| known | legacy_joint_adaptive vs legacy_joint_fixed | completed | 1.9444 | [1.3333, 2.6111] |
| known | legacy_joint_adaptive vs legacy_joint_fixed | failed | 0.0000 | [0.0000, 0.0000] |
| known | legacy_joint_adaptive vs legacy_joint_fixed | loss | -0.0139 | [-0.0200, -0.0087] |
| known | speed_adaptive vs legacy_joint_adaptive | completed | 0.0000 | [0.0000, 0.0000] |
| known | speed_adaptive vs legacy_joint_adaptive | failed | 0.0000 | [0.0000, 0.0000] |
| known | speed_adaptive vs legacy_joint_adaptive | loss | -0.0586 | [-0.0602, -0.0570] |
| known | schedule_retry vs legacy_wait_retry | completed | -2.2222 | [-3.0000, -1.5000] |
| known | schedule_retry vs legacy_wait_retry | failed | 0.0000 | [0.0000, 0.0000] |
| known | schedule_retry vs legacy_wait_retry | loss | 0.0535 | [0.0473, 0.0597] |
| known | schedule_catalog vs legacy_robust_wait_retry | completed | -0.0556 | [-0.1667, 0.0000] |
| known | schedule_catalog vs legacy_robust_wait_retry | failed | 0.0000 | [0.0000, 0.0000] |
| known | schedule_catalog vs legacy_robust_wait_retry | loss | 0.0459 | [0.0437, 0.0480] |
| known | schedule_wide vs schedule_catalog | completed | 0.0000 | [0.0000, 0.0000] |
| known | schedule_wide vs schedule_catalog | failed | 0.0000 | [0.0000, 0.0000] |
| known | schedule_wide vs schedule_catalog | loss | -0.0039 | [-0.0044, -0.0033] |
| known | learned_hgb vs legacy_wait_retry | completed | -1.3333 | [-1.9458, -0.7778] |
| known | learned_hgb vs legacy_wait_retry | failed | 0.0000 | [0.0000, 0.0000] |
| known | learned_hgb vs legacy_wait_retry | loss | -0.1450 | [-0.1516, -0.1382] |
| known | learned_gp vs learned_hgb | completed | -0.2778 | [-0.8889, 0.3333] |
| known | learned_gp vs learned_hgb | failed | 0.0000 | [0.0000, 0.0000] |
| known | learned_gp vs learned_hgb | loss | 0.0601 | [0.0527, 0.0676] |
| out_of_bounds | speed_adaptive vs legacy_speed_fixed | completed | 1.3333 | [0.5000, 2.3333] |
| out_of_bounds | speed_adaptive vs legacy_speed_fixed | failed | 2.1667 | [1.1667, 3.5000] |
| out_of_bounds | speed_adaptive vs legacy_speed_fixed | loss | 0.3978 | [0.2024, 0.6465] |
| out_of_bounds | legacy_joint_adaptive vs legacy_joint_fixed | completed | 2.0000 | [1.0000, 3.1667] |
| out_of_bounds | legacy_joint_adaptive vs legacy_joint_fixed | failed | 2.1667 | [1.1667, 3.3333] |
| out_of_bounds | legacy_joint_adaptive vs legacy_joint_fixed | loss | 0.3961 | [0.2025, 0.6222] |
| out_of_bounds | speed_adaptive vs legacy_joint_adaptive | completed | -1.1667 | [-2.1667, -0.3333] |
| out_of_bounds | speed_adaptive vs legacy_joint_adaptive | failed | -0.3333 | [-0.8333, 0.0000] |
| out_of_bounds | speed_adaptive vs legacy_joint_adaptive | loss | -0.1074 | [-0.2069, -0.0414] |
| out_of_bounds | schedule_retry vs legacy_wait_retry | completed | 2.1667 | [-0.6667, 5.0000] |
| out_of_bounds | schedule_retry vs legacy_wait_retry | failed | -0.3333 | [-1.8333, 1.0000] |
| out_of_bounds | schedule_retry vs legacy_wait_retry | loss | -0.0779 | [-0.3601, 0.1838] |
| out_of_bounds | schedule_catalog vs legacy_robust_wait_retry | completed | 6.3333 | [4.0000, 8.6667] |
| out_of_bounds | schedule_catalog vs legacy_robust_wait_retry | failed | -0.5000 | [-1.1667, 0.0000] |
| out_of_bounds | schedule_catalog vs legacy_robust_wait_retry | loss | -0.1272 | [-0.2531, -0.0326] |
| out_of_bounds | schedule_wide vs schedule_catalog | completed | -13.0000 | [-15.6667, -10.3333] |
| out_of_bounds | schedule_wide vs schedule_catalog | failed | 0.0000 | [0.0000, 0.0000] |
| out_of_bounds | schedule_wide vs schedule_catalog | loss | 0.0908 | [0.0683, 0.1142] |
| out_of_bounds | learned_hgb vs legacy_wait_retry | completed | -6.1667 | [-8.3333, -4.0000] |
| out_of_bounds | learned_hgb vs legacy_wait_retry | failed | -2.0000 | [-3.3333, -0.8333] |
| out_of_bounds | learned_hgb vs legacy_wait_retry | loss | -0.4238 | [-0.6665, -0.2070] |
| out_of_bounds | learned_gp vs learned_hgb | completed | 3.5000 | [1.0000, 5.8333] |
| out_of_bounds | learned_gp vs learned_hgb | failed | 0.6667 | [-0.5000, 1.8333] |
| out_of_bounds | learned_gp vs learned_hgb | loss | 0.1381 | [-0.0680, 0.3527] |

completed와 failed 차이의 단위는 퍼센트포인트, loss는 비용 단위다. 여덟 등록 비교와 네 모집단의 세 지표에 대해 총 96개 구간을 저장했고, 위 표에는 known과 out_of_bounds를 표시했다. 이 구간은 고정된 3개 fit의 run×domain 내부에서 parent를 paired bootstrap 2,000회 재표집하고 원래 strata 비중을 유지했다. 다중 비교를 보정한 확증적 구간도, 미래의 새 학습 run 변동을 포함한 구간도 아니다. 전부 0인 관측 차이의 퇴화 구간을 위험 0의 증거로 사용하지 않는다. 근거: paired_comparisons.csv와 analysis.json의 paired_intervals.

### 4.5 완료가 늘어난 장면과 사라진 장면

| 모집단 | 비교 | 완료 획득 | 완료 손실 | 기존 실패 회피 | 새 실패 |
| --- | --- | --- | --- | --- | --- |
| out_of_bounds | speed_adaptive vs legacy_speed_fixed | 8 | 0 | 0 | 13 |
| known | speed_adaptive vs legacy_speed_fixed | 35 | 0 | 0 | 0 |
| out_of_bounds | legacy_joint_adaptive vs legacy_joint_fixed | 12 | 0 | 0 | 13 |
| known | legacy_joint_adaptive vs legacy_joint_fixed | 35 | 0 | 0 | 0 |
| out_of_bounds | speed_adaptive vs legacy_joint_adaptive | 0 | 7 | 2 | 0 |
| known | speed_adaptive vs legacy_joint_adaptive | 0 | 0 | 0 | 0 |
| out_of_bounds | schedule_retry vs legacy_wait_retry | 43 | 30 | 11 | 9 |
| known | schedule_retry vs legacy_wait_retry | 5 | 45 | 0 | 0 |
| out_of_bounds | schedule_catalog vs legacy_robust_wait_retry | 45 | 7 | 3 | 0 |
| known | schedule_catalog vs legacy_robust_wait_retry | 0 | 1 | 0 | 0 |
| out_of_bounds | schedule_wide vs schedule_catalog | 0 | 78 | 0 | 0 |
| known | schedule_wide vs schedule_catalog | 0 | 0 | 0 | 0 |
| out_of_bounds | learned_hgb vs legacy_wait_retry | 3 | 40 | 13 | 1 |
| known | learned_hgb vs legacy_wait_retry | 3 | 27 | 0 | 0 |
| out_of_bounds | learned_gp vs learned_hgb | 37 | 16 | 4 | 8 |
| known | learned_gp vs learned_hgb | 14 | 19 | 0 | 0 |

### 4.6 알려진 조건의 case별 결과

| Case | 정책 | 요청 | 완료 | 실패 / 시작 | 평균 비용 |
| --- | --- | --- | --- | --- | --- |
| stationary | learned_gp | 453 | 51 | 0/212 | 1.0290 |
| stationary | learned_hgb | 453 | 54 | 0/135 | 0.9663 |
| stationary | legacy_robust_wait_retry | 453 | 0 | 0/42 | 1.2197 |
| stationary | legacy_wait_retry | 453 | 57 | 0/196 | 1.1287 |
| stationary | schedule_catalog | 453 | 0 | 0/453 | 1.2642 |
| stationary | schedule_retry | 453 | 56 | 0/453 | 1.1704 |
| stationary | schedule_wide | 453 | 0 | 0/453 | 1.2579 |
| drift | learned_gp | 457 | 5 | 0/141 | 1.1216 |
| drift | learned_hgb | 457 | 3 | 0/120 | 1.0802 |
| drift | legacy_robust_wait_retry | 457 | 0 | 0/2 | 1.2140 |
| drift | legacy_wait_retry | 457 | 4 | 0/28 | 1.2100 |
| drift | schedule_catalog | 457 | 0 | 0/457 | 1.2801 |
| drift | schedule_retry | 457 | 3 | 0/457 | 1.2866 |
| drift | schedule_wide | 457 | 0 | 0/457 | 1.2779 |
| temporary_intrusion | learned_gp | 434 | 33 | 0/262 | 1.0897 |
| temporary_intrusion | learned_hgb | 434 | 36 | 0/180 | 1.0228 |
| temporary_intrusion | legacy_robust_wait_retry | 434 | 0 | 0/93 | 1.2295 |
| temporary_intrusion | legacy_wait_retry | 434 | 39 | 0/261 | 1.1804 |
| temporary_intrusion | schedule_catalog | 434 | 0 | 0/434 | 1.2683 |
| temporary_intrusion | schedule_retry | 434 | 35 | 0/434 | 1.2086 |
| temporary_intrusion | schedule_wide | 434 | 0 | 0/434 | 1.2612 |
| recovery | learned_gp | 456 | 23 | 0/182 | 1.1243 |
| recovery | learned_hgb | 456 | 24 | 0/123 | 1.0545 |
| recovery | legacy_robust_wait_retry | 456 | 1 | 0/16 | 1.2239 |
| recovery | legacy_wait_retry | 456 | 41 | 0/163 | 1.1854 |
| recovery | schedule_catalog | 456 | 0 | 0/456 | 1.2576 |
| recovery | schedule_retry | 456 | 7 | 0/456 | 1.2514 |
| recovery | schedule_wide | 456 | 0 | 0/456 | 1.2576 |

### 4.7 적합 run별 결과

| Run | 정책 | 알려진 조건의 요청 | 완료율 | 실패 / 시작 | 평균 비용 |
| --- | --- | --- | --- | --- | --- |
| 2101 | learned_gp | 600 | 6.33% | 0/246 | 1.0669 |
| 2101 | learned_hgb | 600 | 6.17% | 0/153 | 1.0164 |
| 2101 | legacy_robust_wait_retry | 600 | 0.00% | 0/44 | 1.2212 |
| 2101 | legacy_wait_retry | 600 | 7.83% | 0/204 | 1.1758 |
| 2101 | schedule_catalog | 600 | 0.00% | 0/600 | 1.2672 |
| 2101 | schedule_retry | 600 | 5.33% | 0/600 | 1.2317 |
| 2101 | schedule_wide | 600 | 0.00% | 0/600 | 1.2637 |
| 2203 | learned_gp | 600 | 7.67% | 0/288 | 1.1009 |
| 2203 | learned_hgb | 600 | 7.33% | 0/188 | 1.0286 |
| 2203 | legacy_robust_wait_retry | 600 | 0.17% | 0/54 | 1.2196 |
| 2203 | legacy_wait_retry | 600 | 9.00% | 0/217 | 1.1646 |
| 2203 | schedule_catalog | 600 | 0.00% | 0/600 | 1.2675 |
| 2203 | schedule_retry | 600 | 6.83% | 0/600 | 1.2188 |
| 2203 | schedule_wide | 600 | 0.00% | 0/600 | 1.2634 |
| 2309 | learned_gp | 600 | 4.67% | 0/263 | 1.1061 |
| 2309 | learned_hgb | 600 | 6.00% | 0/217 | 1.0485 |
| 2309 | legacy_robust_wait_retry | 600 | 0.00% | 0/55 | 1.2243 |
| 2309 | legacy_wait_retry | 600 | 6.67% | 0/227 | 1.1881 |
| 2309 | schedule_catalog | 600 | 0.00% | 0/600 | 1.2680 |
| 2309 | schedule_retry | 600 | 4.67% | 0/600 | 1.2386 |
| 2309 | schedule_wide | 600 | 0.00% | 0/600 | 1.2641 |

Case별·run별 표는 같은 최종 평가를 나누어 표시한 기술통계다. 이를 별도의 독립 실험으로 더하거나, 세 run만으로 미래 재학습 변동을 충분히 추정했다고 해석하지 않는다. Domain×case와 완료 획득·손실의 세부 분해도 analysis.json의 domain_case_policy_metrics와 case_paired_transitions에 남겼다.

### 4.8 비용 구성과 고정 행동의 민감도

| 모집단 | 정책 | 종료 비용 | 관측 참조 비용 | 감독 비용 | 등록 총비용 | 관측 단가 0의 비용 |
| --- | --- | --- | --- | --- | --- | --- |
| known | legacy_wait_retry | 0.9498 | 0.2102 | 0.0161 | 1.1762 | 0.9659 |
| known | schedule_retry | 1.0383 | 0.1802 | 0.0112 | 1.2297 | 1.0494 |
| known | legacy_robust_wait_retry | 1.0079 | 0.1985 | 0.0153 | 1.2217 | 1.0232 |
| known | schedule_catalog | 1.1000 | 0.1586 | 0.0089 | 1.2676 | 1.1089 |
| known | schedule_wide | 1.1000 | 0.1551 | 0.0086 | 1.2637 | 1.1086 |
| known | learned_hgb | 0.9595 | 0.0660 | 0.0056 | 1.0312 | 0.9651 |
| known | learned_gp | 0.9758 | 0.1067 | 0.0088 | 1.0913 | 0.9846 |
| out_of_bounds | legacy_wait_retry | 2.0952 | 0.2452 | 0.0192 | 2.3597 | 2.1144 |
| out_of_bounds | schedule_retry | 2.0377 | 0.2283 | 0.0159 | 2.2818 | 2.0535 |
| out_of_bounds | legacy_robust_wait_retry | 1.0535 | 0.2189 | 0.0170 | 1.2894 | 1.0705 |
| out_of_bounds | schedule_catalog | 0.9478 | 0.2016 | 0.0128 | 1.1622 | 0.9606 |
| out_of_bounds | schedule_wide | 1.0908 | 0.1535 | 0.0087 | 1.2530 | 1.0995 |
| out_of_bounds | learned_hgb | 1.7683 | 0.1553 | 0.0123 | 1.9359 | 1.7806 |
| out_of_bounds | learned_gp | 1.8703 | 0.1886 | 0.0149 | 2.0739 | 1.8853 |

관측 단가 0, 0.001, 0.0025, 0.005의 민감도는 저장된 동일 행동과 종료 결과에 대한 재가중이다. 단가를 바꿔 선택기를 재학습하거나 다시 승인하지 않았다. 관측 단가가 0이어도 평균 비용이 1을 넘는 행은 관측 참조 비용만 줄여서는 현재 행동의 비용 목표에 도달하지 못한다. 실제 센서 취득비나 에너지 절감의 추정치는 아니다. 근거: analysis.json의 cost_sensitivity. 주 평가와 인증은 등록 단가 0.005를 유지한다.

## 5. 선택기와 선택 후 비용 보정

| run | 모델 | 고정 가중치 | selection 완료율 | 비교 정책 대비 차이 %p | selection 비용 | 선택 조건 | fallback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2101 | hgb | 2.0 | 6.67% | -0.8333 | 1.0021 | 통과 | none |
| 2101 | gp | 4.0 | 7.08% | -0.4167 | 1.0464 | 통과 | none |
| 2203 | hgb | 2.0 | 6.25% | -2.0833 | 1.0298 | 미통과 | highest_completion_then_lowest_cost_not_claimed_feasible |
| 2203 | gp | 16.0 | 6.67% | -1.6667 | 1.1089 | 미통과 | highest_completion_then_lowest_cost_not_claimed_feasible |
| 2309 | hgb | 4.0 | 9.17% | -0.8333 | 1.0173 | 통과 | none |
| 2309 | gp | 16.0 | 7.92% | -2.0833 | 1.0684 | 미통과 | highest_completion_then_lowest_cost_not_claimed_feasible |

같은 55개 pre-query 관측 특징으로 구성별 비용과 완료를 예측한다. HGB는 예측 비용 − lambda×예측 완료, GP는 예측 비용 + 0.25×비용 표준편차 − lambda×예측 완료를 최소화하며 defer 점수는 1이다. 모델 hyperparameter는 고정한 기준 설정이고 두 모델 계열을 최적으로 튜닝해 비교했다는 주장은 하지 않는다.

Lambda 후보는 0, 0.5, 1, 2, 4, 8, 16이다. 완료율 조건은 selection 표본에서 5% 이상, 고정 비교 정책 legacy_wait_retry보다 1퍼센트포인트 넘게 낮지 않은 것이다. 조건을 만족하는 후보 중 비용이 가장 작은 값을 택한다. 가능한 가중치가 없으면 완료율이 가장 높은 가중치, 그 안에서 비용이 낮은 값을 택하되 infeasible 상태를 기록한다. 이 선택은 독립 certification 통과를 의미하지 않는다. GP의 예측 표준편차 가산도 보정된 물리 안전 경계로 해석하지 않는다.

근거: selection.py, run별 selection_freeze.json.

| run | 모델 | 보정 요청 | 선택된 구성 | 분위수 순위 | 잔차 보정 q | q의 척도 | 무한 구간 여부 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2101 | hgb | 320 | 105 | 96 | 0.5893 | 비용 단위 | False |
| 2101 | gp | 320 | 198 | 180 | 2.5739 | 표준화 잔차 | False |
| 2203 | hgb | 320 | 131 | 119 | 0.3365 | 비용 단위 | False |
| 2203 | gp | 320 | 242 | 219 | 1.9608 | 표준화 잔차 | False |
| 2309 | hgb | 320 | 156 | 142 | 0.2019 | 비용 단위 | False |
| 2309 | gp | 320 | 217 | 197 | 1.8623 | 표준화 잔차 | False |

HGB의 보정 잔차는 실제 비용 − 예측 비용이고 척도는 1이다. GP의 잔차는 같은 차이를 max(예측 비용 표준편차, 0.05)로 나눈 값이다. 따라서 HGB와 GP의 q 숫자는 같은 비용 단위의 상한 폭으로 직접 비교할 수 없다. 실제 한쪽 상한은 HGB에서 예측 비용 + q, GP에서 예측 비용 + q×max(표준편차, 0.05)로 계산한다. Coverage가 높다는 사실만으로 상한이 좁거나 실용적이라고 판단하지 않으며, 상한의 폭을 별도로 평가하지 않은 상태에서 예측 효용 개선을 주장하지 않는다. 근거: selection.py의 calibrate_selected_cost와 calibrated_upper.

| 모집단 | 모델 | 요청 | 구성 선택 | 실제 시작 | 포함 건수 | 새 선택 비용 coverage | 무한 구간 셀 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| nominal | hgb | 900 | 343 | 274 | 320/343 | 93.29% | 0 |
| nominal | gp | 900 | 573 | 413 | 515/573 | 89.88% | 0 |
| joint_shift | hgb | 900 | 362 | 284 | 325/362 | 89.78% | 0 |
| joint_shift | gp | 900 | 592 | 384 | 534/592 | 90.20% | 0 |
| out_of_bounds | hgb | 600 | 371 | 324 | 329/371 | 88.68% | 0 |
| out_of_bounds | gp | 600 | 488 | 411 | 440/488 | 90.16% | 0 |
| known | hgb | 1800 | 705 | 558 | 645/705 | 91.49% | 0 |
| known | gp | 1800 | 1165 | 797 | 1049/1165 | 90.04% | 0 |

| 모집단 | GP joint 포함 / 요청 | 기존 joint 전체 coverage | 선택 구성 수 | 기존 joint의 선택 coverage | 새 선택 비용 coverage |
| --- | --- | --- | --- | --- | --- |
| nominal | 808/900 | 89.78% | 573 | 86.39% | 89.88% |
| joint_shift | 812/900 | 90.22% | 592 | 87.33% | 90.20% |
| out_of_bounds | 486/600 | 81.00% | 488 | 89.55% | 90.16% |
| known | 1620/1800 | 90.00% | 1165 | 86.87% | 90.04% |

선택 이후 보정 6개 중 6개가 유한 상한을 얻었다. 알려진 조건에서 HGB는 645/705 (91.49%), GP는 1049/1165 (90.04%)의 선택 비용을 포함했다. GP의 기존 joint 상한은 전체 parent에서 90.00%였지만 선택 부분에서는 86.87%였다. 새 선택 보정의 관측 coverage는 그 선택 부분보다 3.18퍼센트포인트 높았다. 이는 같은 고정 선택 정책의 비용 coverage 진단이며, 더 좁은 상한이나 실제 안전성의 개선을 뜻하지 않는다.

기존 범위 밖에서는 선택 비용 coverage가 HGB 88.68%, GP 90.16%여도 실제 정책 실패가 각각 31건과 35건 있었다. 비용 coverage와 물리적 위험은 다른 평가 대상이다. 근거: analysis.json의 calibration, cost_coverage, domain_policy_metrics.

보정 대상은 정책을 고정한 뒤 non-defer 구성을 선택한 모집단이다. Lambda 선택을 끝낸 뒤 독립 calibration을 사용하며, 비용 상한을 행동 선택에 다시 입력하지 않는다. Calibration에서 실제로 시작했는지에 따라 다시 거르지 않는다. 시작은 뒤의 제어와 관측에 의해 결정되므로 선택 모집단에 대한 보장을 시작 모집단의 조건부 보장으로 옮길 수 없다. 고정 선택 규칙과 교환가능성 아래 선택 집단의 marginal coverage를 다루며, 개별 입력·domain·case마다의 조건부 보장은 아니다.

선택된 calibration parent 수가 m이면 90% 상한의 순위는 ceil((m+1)×0.90)이다. 순위가 표본 수를 넘으면 상한을 무한대로 남기고 vacuous를 표시한다. 이 경우 100% 관측 coverage는 유용한 구간을 얻었다는 뜻이 아니다. 무한 구간 셀은 run×domain 셀 수이며, known의 두 domain은 같은 run의 보정을 공유한다. 기존 joint 전체 coverage는 한 parent의 모든 arm 비용을 동시에 포함하는 사건이고, 선택 부분 coverage는 non-defer를 선택한 parent를 분모로 삼는다. 여러 fit의 pooled 수치도 기술 통계다. [Conformal prediction 원문](https://arxiv.org/abs/2107.07511)은 교환가능성 하의 통계 보정을 다루며, 미래 물리적 최대 오차나 임의 분포 변화의 보증을 제공하는 것으로 사용하지 않는다.

근거: selected_cost_calibration.json, joint_cost_calibration.json, test별 coverage JSON, selection.py, analyze.py.

## 6. 위험·완료·비용 인증 결과

주 인증은 15개 고정 그룹에서 실행 조건부 위험 상한 ≤5%, 전체 요청 완료율 하한 >5%, 고정 비교 정책 legacy_wait_retry 대비 완료율 손실 상한 <1퍼센트포인트, 평균 비용 상한 <1, paired 평균 비용차 상한 <0을 모두 요구한다. 위험 그룹은 전체 1개, domain 2개, case 4개, domain×case 8개다. 정책 내부는 모든 조건을 통과해야 하는 intersection-union이고, 다섯 후보와 세 run에 전체 δ=0.05를 배분한다. 후보당 수준은 0.05/15다. 승인 오류확률을 제어하기 위해 15개 그룹에 다시 Bonferroni를 더하지 않는다. 실패가 0인 단일 그룹도 현재 수준에서 위험 5% 상한을 만족하려면 최소 112회 실행이 필요하다. 작은 그룹의 실행 수 부족을 전체 표본으로 덮지 않는다.

각 표시 상한·하한은 후보 수준의 개별 한계다. 모든 수치 한계의 동시 coverage 또는 개별 행동의 안전확률이라는 주장은 아니다. 고정 정책·그룹, 독립 parent, 미래와 인증 모집단의 일치 등은 적용 가정이며 True로 기록됐다는 사실만으로 현실에서 입증되지는 않는다.

근거: certification.py와 각 certificate.json. [Learn then Test](https://arxiv.org/abs/2110.01052)는 위험 제약을 다중 가설 검정으로 다루는 설계 배경이다. 이 보고서의 구체적인 서비스 기준은 연구용 등록 기준이다.

| run | 정책 | 종합 | 위험 미통과 그룹 | 위험 p | 완료 하한 p | 완료 비열등 p | 비용<1 p | paired 비용 p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2101 | schedule_retry | 미통과 | 0 | 0.0000 | 0.0313 | 1.0000 | 1.0000 | 1.0000 |
| 2101 | schedule_catalog | 미통과 | 0 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 2101 | schedule_wide | 미통과 | 0 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 2101 | learned_hgb | 미통과 | 9 | 0.5404 | 0.0004 | 1.0000 | 1.0000 | 0.0882 |
| 2101 | learned_gp | 미통과 | 5 | 0.1424 | 0.0002 | 1.0000 | 1.0000 | 0.2410 |
| 2203 | schedule_retry | 미통과 | 0 | 0.0000 | 0.3178 | 1.0000 | 1.0000 | 1.0000 |
| 2203 | schedule_catalog | 미통과 | 0 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 2203 | schedule_wide | 미통과 | 0 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 2203 | learned_hgb | 미통과 | 7 | 0.2039 | 0.0095 | 1.0000 | 1.0000 | 0.1235 |
| 2203 | learned_gp | 미통과 | 2 | 0.0157 | 0.0157 | 1.0000 | 1.0000 | 0.5403 |
| 2309 | schedule_retry | 미통과 | 0 | 0.0000 | 0.0707 | 1.0000 | 1.0000 | 1.0000 |
| 2309 | schedule_catalog | 미통과 | 0 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 2309 | schedule_wide | 미통과 | 0 | 0.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| 2309 | learned_hgb | 미통과 | 8 | 0.0897 | 0.0043 | 1.0000 | 1.0000 | 0.1704 |
| 2309 | learned_gp | 미통과 | 3 | 0.0461 | 0.0123 | 1.0000 | 1.0000 | 0.4592 |

총 15개 run·정책 조합 중 위험 조건을 모두 통과한 것은 9개, 완료 하한을 통과한 것은 2개, 완료 비열등성을 통과한 것은 0개다. 평균 비용은 15개에서 관측 평균 자체가 기준 1을 넘었다. 따라서 미승인 원인을 작은 위험 그룹의 표본 부족만으로 설명할 수 없다. 아래 효과와 한계 표를 함께 보면 작업 손실·비용 목표 미달과 통계적 근거 부족을 구분할 수 있다.

근거: analysis.json의 certificates.

| run | 정책 | 인증 완료율 | 완료율 하한 | 완료율 차이 %p | 완료율 차이 하한 %p |
| --- | --- | --- | --- | --- | --- |
| 2101 | schedule_retry | 5.95% | 4.61% | -2.4000 | -3.8794 |
| 2101 | schedule_catalog | 0.00% | 0.00% | -8.3500 | -10.3196 |
| 2101 | schedule_wide | 0.00% | 0.00% | -8.3500 | -10.3196 |
| 2101 | learned_hgb | 6.75% | 5.32% | -1.6000 | -2.7819 |
| 2101 | learned_gp | 6.85% | 5.41% | -1.5000 | -2.6581 |
| 2203 | schedule_retry | 5.25% | 3.99% | -1.9500 | -3.3415 |
| 2203 | schedule_catalog | 0.00% | 0.00% | -7.2000 | -9.0546 |
| 2203 | schedule_wide | 0.00% | 0.00% | -7.2000 | -9.0546 |
| 2203 | learned_hgb | 6.20% | 4.83% | -1.0000 | -2.0772 |
| 2203 | learned_gp | 6.10% | 4.74% | -1.1000 | -2.2516 |
| 2309 | schedule_retry | 5.75% | 4.43% | -2.4000 | -3.8794 |
| 2309 | schedule_catalog | 0.00% | 0.00% | -8.1500 | -10.1004 |
| 2309 | schedule_wide | 0.00% | 0.00% | -8.1500 | -10.1004 |
| 2309 | learned_hgb | 6.35% | 4.96% | -1.8000 | -2.8549 |
| 2309 | learned_gp | 6.15% | 4.78% | -2.0000 | -3.2706 |

완료율 하한은 정확한 단측 이항 한계다. 비열등성에서는 같은 parent에서 후보만 완료한 확률 W와 비교 정책만 완료한 확률 L을 사용한다. L의 상한과 W의 하한을 각각 후보 수준의 절반에 구해 U(L)−L(W)를 완료율 손실의 유효한 상한으로 삼는다. 이는 union bound를 사용하는 보수적인 방법이고, 한 parent 안의 두 정책이 독립일 것을 요구하지 않는다. 같은 결과가 많아도 비교 정책보다 엄격히 우월하다는 결론과는 다르다.

근거: certification.py의 paired_noninferiority_test와 certificate.json의 utility_results.

| run | 정책 | 평균 비용 | 평균 비용 상한 | 비교 정책 대비 비용차 | 비용차 상한 |
| --- | --- | --- | --- | --- | --- |
| 2101 | schedule_retry | 1.2247 | 1.3990 | 0.0530 | 0.3780 |
| 2101 | schedule_catalog | 1.2663 | 1.4246 | 0.0946 | 0.4275 |
| 2101 | schedule_wide | 1.2625 | 1.4207 | 0.0908 | 0.4233 |
| 2101 | learned_hgb | 1.0103 | 1.1834 | -0.1615 | 0.1643 |
| 2101 | learned_gp | 1.0611 | 1.2360 | -0.1107 | 0.2150 |
| 2203 | schedule_retry | 1.2328 | 1.4060 | 0.0506 | 0.3746 |
| 2203 | schedule_catalog | 1.2674 | 1.4259 | 0.0851 | 0.4167 |
| 2203 | schedule_wide | 1.2640 | 1.4224 | 0.0817 | 0.4129 |
| 2203 | learned_hgb | 1.0380 | 1.2119 | -0.1443 | 0.1811 |
| 2203 | learned_gp | 1.1129 | 1.2877 | -0.0694 | 0.2558 |
| 2309 | schedule_retry | 1.2286 | 1.4025 | 0.0566 | 0.3813 |
| 2309 | schedule_catalog | 1.2665 | 1.4249 | 0.0945 | 0.4270 |
| 2309 | schedule_wide | 1.2632 | 1.4215 | 0.0913 | 0.4234 |
| 2309 | learned_hgb | 1.0438 | 1.2177 | -0.1282 | 0.1974 |
| 2309 | learned_gp | 1.0939 | 1.2684 | -0.0781 | 0.2479 |

| run | 정책 | 실행 0인 그룹 | 미통과 중 p가 가장 큰 그룹 | 실패 / 실행 | 해당 위험 상한 |
| --- | --- | --- | --- | --- | --- |
| 2101 | schedule_retry | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2101 | schedule_catalog | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2101 | schedule_wide | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2101 | learned_hgb | 0 | nominal__recovery | 0/12 | 37.83% |
| 2101 | learned_gp | 0 | nominal__recovery | 0/38 | 13.94% |
| 2203 | schedule_retry | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2203 | schedule_catalog | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2203 | schedule_wide | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2203 | learned_hgb | 0 | nominal__recovery | 0/31 | 16.81% |
| 2203 | learned_gp | 0 | joint_shift__drift | 0/81 | 6.80% |
| 2309 | schedule_retry | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2309 | schedule_catalog | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2309 | schedule_wide | 0 | 없음 | 해당 없음 | 해당 없음 |
| 2309 | learned_hgb | 0 | joint_shift__drift | 0/47 | 11.43% |
| 2309 | learned_gp | 0 | joint_shift__drift | 0/60 | 9.07% |

표에는 위험 미통과 그룹 중 p가 가장 큰 한 그룹을 표시했다. 전체 미통과 그룹·실행 수·실패 수·한계는 analysis.json의 certificates에 보존했다. 위험 근거 부족, 관측된 완료·비용 방향의 목표 미달, 방향은 좋아도 유한 표본 한계가 넓은 경우를 구분해서 읽어야 한다.

비용은 v0.9의 completed=0, deferred=1, safe_abort=1.1, failed=20에 서로 다른 참조 capture당 0.005와 guard 판단당 0.001을 더한다. 참조 capture 수는 실제 하드웨어 센서 취득 횟수나 금액이 아니다. 요청당 capture 104개와 guard 결정 64개의 등록 상한은 최대 비용 20.584를 주므로 비용 범위 [0,21]과 paired 차이 [-21,21]을 유지한다. 관측한 작은 분산·범위에 맞춰 사후 통계 범위를 줄이지 않았다. [Empirical Bernstein 원문](https://arxiv.org/abs/0907.3740)의 분산항과 범위 보정항을 함께 사용한다. 비용 검정이 보수적으로 실패했을 때 이를 구현 오류와 동일시하지 않는다.

| run | 새 constrained 통과 정책 | 구형 우월성 기준 통과 정책 |
| --- | --- | --- |
| 2101 | 없음 | 없음 |
| 2203 | 없음 | 없음 |
| 2309 | 없음 | 없음 |

같은 v0.10 인증 자료에서 구형 엄격 우월성 기준도 참고용으로 재계산했다. 등록한 승인 경로는 constrained뿐이며 두 기준 중 유리한 것을 사후에 선택하지 않는다. 새 비열등성 통과를 기존 완료율 우월성 통과로 바꿔 설명하지 않는다. 근거: certificate.json의 constrained와 legacy_superiority_reference.

## 7. 실측 처리시간과 캐시 검증

주 실험의 원시 controller 판단은 651,620회이며, 중앙값 3.64ms, p95 19.85ms, 최대 1922.57ms다. 이 중 등록한 20ms를 넘은 측정은 32,110회 (4.93%)다. 주 실험에서는 이 측정값이 고정 예약시간을 대체하지 않는다.

| 주 실험 단계 | Controller 판단 | 판단별 가중 평균 ms | 20ms 초과 | 초과 비율 |
| --- | --- | --- | --- | --- |
| calibration | 49304 | 6.90 | 1165 | 2.36% |
| certification | 306386 | 5.64 | 3926 | 1.28% |
| selection | 37194 | 8.21 | 2021 | 5.43% |
| test_joint_shift | 75231 | 5.75 | 6537 | 8.69% |
| test_nominal | 76782 | 5.53 | 6575 | 8.56% |
| test_out_of_bounds | 57758 | 4.78 | 3993 | 6.91% |
| train | 48965 | 12.57 | 7893 | 16.12% |

| 주 실험 단계 | 선택기 | 요청 | 중앙값 ms | p95 ms | 20ms 초과 |
| --- | --- | --- | --- | --- | --- |
| calibration | learned_gp | 960 | 3.63 | 15.12 | 39 |
| calibration | learned_hgb | 960 | 8.43 | 26.86 | 71 |
| certification | learned_gp | 6000 | 3.12 | 10.51 | 91 |
| certification | learned_hgb | 6000 | 7.67 | 19.50 | 293 |
| test_joint_shift | learned_gp | 900 | 2.27 | 7.22 | 6 |
| test_joint_shift | learned_hgb | 900 | 5.05 | 11.41 | 15 |
| test_nominal | learned_gp | 900 | 2.21 | 5.82 | 1 |
| test_nominal | learned_hgb | 900 | 5.00 | 9.57 | 7 |
| test_out_of_bounds | learned_gp | 600 | 2.30 | 10.73 | 6 |
| test_out_of_bounds | learned_hgb | 600 | 5.03 | 15.46 | 19 |

위 판단 수는 실제 구성별 rollout의 원시 기록이다. 선택된 구성의 결과를 다시 참조하는 learned policy 행을 추가 물리 rollout이나 추가 controller 측정으로 중복 계산하지 않았다. 단계별 평균은 원시 판단 수로 가중했고 단계별 p95를 다른 p95의 평균으로 만들지 않았다. 전체 세부 구성·단계별 값은 analysis.json의 timing과 selector_timing에 있다. 아래 실측시간 실험은 같은 전체 test에 다시 더할 독립 표본이 아니라 고정한 일부 parent에서 clock 처리만 달리한 진단이다.

주 연구의 첫 run에서 각 domain의 앞 30개 parent를 결과 값과 무관하게 선택해 총 90개를 평가했다. 540개 정책 결과, 443개 실제 제어 시뮬레이션, 5854회 판단을 기록했다. 실제 하드웨어 실험은 아니다. 같은 측정시간 배열을 다시 입력했을 때 판단과 로봇 궤적, watchdog 수가 일치하는지 검사했다.

캐시 on/off의 행동 일치 검증은 96쌍이다. 시간은 공유 호스트 상태에 영향을 받으므로 아래 값은 이 실행 조건의 측정치로 한정한다. 근거: measured_runtime/protocol.json, replay_checks.json, cache_checks.json, completion.json.

| 구성 | 캐시 | 측정 rollout | episode 시간 중앙값 ms | rollout별 판단 p95 중앙값 ms | 20ms 초과 판단 |
| --- | --- | --- | --- | --- | --- |
| schedule_catalog | False | 48 | 50.79 | 9.19 | 0 |
| schedule_catalog | True | 48 | 49.06 | 8.52 | 0 |
| schedule_wide | False | 48 | 52.66 | 9.62 | 0 |
| schedule_wide | True | 48 | 53.32 | 10.00 | 1 |

| 구성 | 쌍 수 | 캐시 미사용/사용 시간비 중앙값 | paired 시간 차이 중앙값 ms |
| --- | --- | --- | --- |
| schedule_catalog | 48 | 1.018 | 0.97 |
| schedule_wide | 48 | 0.992 | -0.43 |

캐시만 바꾼 비교에서 catalog의 시간비 중앙값은 1.0179, wide는 0.9916였다. 행동이 일치한다는 검증과 처리시간이 줄었다는 주장은 별개다. 이 측정은 두 구성 모두에서 일관된 큰 가속을 입증하지 않는다. 캐시 전체의 가속 효과로 다른 스케줄러 사이의 시간 차이를 설명하지 않는다.

| domain | 정책 | 요청 | 예약시간 완료 | 실측시간 완료 | 실측 실패 | controller watchdog | selector watchdog |
| --- | --- | --- | --- | --- | --- | --- | --- |
| joint_shift | learned_gp | 30 | 3 | 3 | 0 | 0 | 1 |
| joint_shift | learned_hgb | 30 | 3 | 3 | 0 | 0 | 0 |
| joint_shift | legacy_robust_wait_retry | 30 | 0 | 0 | 0 | 246 | 0 |
| joint_shift | schedule_catalog | 30 | 0 | 0 | 0 | 0 | 0 |
| joint_shift | schedule_retry | 30 | 3 | 3 | 0 | 0 | 0 |
| joint_shift | schedule_wide | 30 | 0 | 0 | 0 | 3 | 0 |
| nominal | learned_gp | 30 | 3 | 3 | 0 | 0 | 0 |
| nominal | learned_hgb | 30 | 2 | 2 | 0 | 0 | 1 |
| nominal | legacy_robust_wait_retry | 30 | 0 | 0 | 0 | 262 | 0 |
| nominal | schedule_catalog | 30 | 0 | 0 | 0 | 0 | 0 |
| nominal | schedule_retry | 30 | 2 | 2 | 0 | 0 | 0 |
| nominal | schedule_wide | 30 | 0 | 0 | 0 | 0 | 0 |
| out_of_bounds | learned_gp | 30 | 11 | 11 | 3 | 0 | 1 |
| out_of_bounds | learned_hgb | 30 | 5 | 5 | 3 | 1 | 2 |
| out_of_bounds | legacy_robust_wait_retry | 30 | 3 | 7 | 0 | 235 | 0 |
| out_of_bounds | schedule_catalog | 30 | 2 | 2 | 0 | 1 | 0 |
| out_of_bounds | schedule_retry | 30 | 9 | 9 | 5 | 0 | 0 |
| out_of_bounds | schedule_wide | 30 | 0 | 0 | 0 | 6 | 0 |

| 실측시간 결과의 후속 검증 | 확인 결과 |
| --- | --- |
| 독립적으로 다시 계산한 primary 궤적 | 443 |
| 연속 궤적 구간 | 48134 |
| 최소 거리 여유의 최대 재계산 차이 m | 4.441e-16 |
| 최초 위반 시각의 최대 재계산 차이 s | 2.109e-15 |
| 도착·판단 인과성 확인 | 5854 |
| Selector 시간 초과 | 5회, 모두 보류 |
| 저장된 cache 행동 일치 receipt | 96 |
| 저장된 측정시간 replay 일치 receipt | 443 |

후속 검증은 저장한 primary 궤적을 별도의 기존 다항식 기하 평가기로 다시 계산했다. Cache 비교의 두 궤적과 두 번째 replay 궤적은 보존하지 않았으므로, 그 행동 일치는 저장된 실행 receipt를 확인한 결과이며 새 독립 재실행으로 검증한 것으로 설명하지 않는다. Cache 시간 반복은 같은 24개 parent를 공유하며 96개의 독립 환경이 아니다. 관측한 cache 시간비가 1 근처인 결과로 일관된 큰 속도 향상을 주장하지 않는다. 근거: results/measured_runtime/runtime_verification.json의 passed, recomputed_saved_geometry, cache_exact_behavior_receipts, exact_timing_replay_receipts, limits.

시간 초과로 출발을 미루면 우연히 다른 시점에 완료할 수 있다. 이 때문에 실측시간 시험에서 완료가 늘어도 시간 초과가 좋은 제어라는 결론을 내리지 않는다. 또한 소프트웨어에서 모델링한 watchdog은 독립 하드웨어 interrupt의 제시간 작동을 실증하지 않는다. 속도·분리 감시에 필요한 측정, 반응, 제동 조건의 일반적 배경은 [NIST 원문](https://www.nist.gov/publications/implementing-speed-and-separation-monitoring-collaborative-robot-workcells)을 참조한다. 이 논문 인용은 실제 안전 규격 인증을 대신하지 않는다.

## 8. 기존 실패와 query 내용의 회귀 검사

### v0.10 진단 결과 해석

#### 범위와 원본

이 문서는 고정된 정책으로 완료한 `diagnostics_v1`의 원시 결과를 다시 집계한 해석이다. 정책이나 연구 소스는 수정하지 않았고, 이 결과로 가중치를 조정하지 않았다. 기존 모드는 보존되며 새 scheduler는 실험 후보이다. 새 알고리즘을 모든 상황에 채택했다는 결과가 아니다.

근거 파일은 이 폴더의 `protocol.json`, `targeted_rows.csv`, `targeted_traces.jsonl.gz`, `query_rows.csv`, `checks.json`, `completion.json` 및 `../../regression_study.py`이다. 기존 비교 원본은 `../../../workcell_r_v09/results/locked_v09/test_outcomes.csv`이다. 해석 시점에 완료 receipt의 모든 파일 해시, 진단 실행 소스 해시, 기록된 정책 소스 해시, 기존 결과 해시가 일치했다.

#### 1. 과거 실패·완료 손실의 재검증

대상은 23개 parent이다. 22개는 과거 `wait_forecast`가 완료했으나 `wait_slow`가 완료하지 못한 알려진 조건이다. 이 중 nominal 5개, joint_shift 17개이며 모두 recovery 유형이다. 나머지 1개는 기존 robust 정책의 남은 stress 실패이다. 이전 결과를 보고 선택한 회귀 진단이므로 새로운 무작위 최종 평가나 모집단 개선 추정으로 사용하면 안 된다.

22개 완료 손실 사례의 결과:

| 정책 | 실제 시작 | 완료 | 실패 | 평균 비용 |
|---|---:|---:|---:|---:|
| 과거 wait_forecast | 원본 결과 참조 | 22 | 0 | 이 진단에서 재실행하지 않음 |
| 과거 wait_slow | 원본 결과 참조 | 0 | 0 | 이 진단에서 재실행하지 않음 |
| legacy_wait_retry | 22 | 5 | 0 | 1.130545 |
| legacy_robust_wait_retry | 5 | 0 | 0 | 1.278773 |
| schedule_retry | 22 | 2 | 0 | 1.199455 |
| schedule_catalog | 22 | 0 | 0 | 1.257227 |
| schedule_wide | 22 | 0 | 0 | 1.257227 |

`legacy_wait_retry`와 `legacy_robust_wait_retry`의 재실행은 기존 원시 결과와 outcome, 시작, 실패, 완료, 접근·재탐색 횟수, 감독 검사 수, 관측 수, 비용이 일치했다. 측정 CPU 시간은 비교에 포함하지 않았다.

새 `schedule_retry`는 기존 retry의 완료 5개 중 1개를 유지하고 4개를 잃었으며, 기존 retry가 완료하지 못한 1개를 새로 완료했다. 따라서 기존 retry에 대한 완료 순변화는 −3개다. 이는 저속 추가로 생긴 22개 생산성 손실을 해결했다는 결과가 아니다. Catalog와 wide는 모두 출발했지만 22개 전부 안전 중단으로 끝났다. 출발 가능성이 늘어난 것을 작업 성공 증가로 설명하면 안 된다.

#### 2. 기존 robust 실패 1건

Parent `458716769311613790`, out_of_bounds, temporary_intrusion 사례의 결과:

| 정책 | 결과 | 최소 여유, m | 실제 접근 수 | 최초 abort 명령 / 적용, s |
|---|---|---:|---:|---|
| legacy_wait_retry | failed | −0.221774 | 2 | 기존 마지막 abort 열과 trace 참조 |
| legacy_robust_wait_retry | failed | −0.035047 | 1 | 1.050753 / 1.150753 |
| schedule_retry | failed | −0.221774 | 1 | 1.050753 / 1.150753 |
| schedule_catalog | safe_abort | +0.287065 | 2 | 0.690753 / 0.790753 |
| schedule_wide | safe_abort | +0.218164 | 2 | 0.570753 / 0.670753 |

세 새 정책의 최초 출발은 모두 0.210753초이고 속도는 0.8m/s이다. 기존 robust는 0.6m/s로 출발했다. 새 catalog는 첫 퇴피 명령이 기존 robust보다 0.36초 이르고, wide는 0.48초 이르다. 두 정책은 home 복귀 후 두 번째 접근을 시작했고 다시 안전 중단했다. 둘 다 작업을 완료하지 않았다.

Wide는 이 생성기의 실제 최대 속도 4m/s, 최대 가속도 16m/s², 실제 장비 쌍을 포함하는 범위를 모든 domain에 동일하게 선언했다. 센서 반경도 모든 관측에 같은 식으로 증가시켰다. 해당 parent를 입력 seed로 재생성해 확인한 wide 관측은 104개이며 실제 위치 오차가 증가된 반경을 벗어난 관측은 0개였다.

그러나 이 단일 사례는 `schedule_catalog`도 안전 중단했으므로 실패 제거를 wide 범위 확대 하나의 효과로 귀속할 수 없다. Catalog는 장애물 속도 2.5m/s, 가속도 8m/s²의 기존 선언을 유지해 이 stress의 운동 범위를 포함하지 않는다. 이번 경로에서 침범하지 않았다는 관측과 해당 stress 전체의 물리적 포괄은 구분해야 한다. Wide의 전체 최소 여유가 catalog보다 작다는 사실도 이상이 아니다. 두 번의 접근·퇴피 시각이 달라 전체 경로의 최소 거리가 비단조적으로 달라질 수 있다.

`Schedule_retry`는 최초 침범 1.322824초를 피하지 못했다. `observed_speed_bound_inconsistent`는 home 복귀 후 2.245753초의 재탐색에서 발생했다. 최초 abort 이유는 `clearance_bound`다. 따라서 최종 검색 원인만 보고 운동 모순 감지가 사고를 예방했다고 설명하면 안 된다. 관측된 모순 감지는 이후 재출발을 막았지만 최초 침범에는 늦었다.

#### 3. Query 내용의 추가 행동 가치

새 query parent는 domain당 20개, 총 60개다. 각 parent에서 두 제어기와 네 변형을 비교해 480개의 결과 행이 있다. 이 60개의 ID는 기존 v0.9 주 실험 parent와 겹치지 않는다.

네 변형은 즉시 reuse, fresh, 같은 시작 시각과 같은 query 비용을 부과한 hidden-content reuse, 같은 지연을 부과하고 query 비용을 제거한 reuse이다. 마지막 두 변형은 동일 제어 결과 객체를 비용만 달리해 사용하므로 독립적인 두 물리 실행으로 세면 안 된다. 실제 계산한 경로는 parent당 제어기별 세 개, 총 360개이다.

`fresh`와 `fresh_content_hidden`의 비교는 60 parent × 2 제어기 = 120쌍이다. `checks.json`은 모든 쌍에서 knots, positions, velocities, accelerations의 배열 일치를 기록했고, 경로 차이 0개 및 최종 outcome 차이 0개를 기록했다. 원시 CSV에서도 완료·실패·시작·접근·재탐색·검사 수·관측 수·최소 여유·비용이 모두 일치했다. 두 조건의 query 비용도 각각 0.3으로 동일하다.

이 대비는 새 응답과 revised-cache를 포함한 관측 패키지 대 기존 cache의 대비다. `observations_for_action(2)`는 fresh 하나만 추가하는 것이 아니라 revised cache도 사용한다. 그러므로 개별 fresh packet과 개별 cache 재해석의 효과를 각각 식별한 실험이라고 설명하면 안 된다. 두 조건 모두 공통 passive stream을 유지한다.

전체 60 parent의 결과:

| 제어기 | 조건 | 완료 | 실패 | Query 포함 평균 비용 |
|---|---|---:|---:|---:|
| schedule_retry | 즉시 reuse | 10 | 1 | 1.443017 |
| schedule_retry | fresh | 6 | 1 | 1.788750 |
| schedule_retry | 내용 숨김, 같은 지연·유료 | 6 | 1 | 1.788750 |
| schedule_retry | 같은 지연·무료 reuse | 6 | 1 | 1.488750 |
| schedule_wide | 즉시 reuse | 0 | 0 | 1.261700 |
| schedule_wide | fresh | 1 | 0 | 1.540233 |
| schedule_wide | 내용 숨김, 같은 지연·유료 | 1 | 0 | 1.540233 |
| schedule_wide | 같은 지연·무료 reuse | 1 | 0 | 1.240233 |

즉시 reuse와 지연 조건의 완료 전이는 schedule_retry에서 획득 3개·상실 7개이고, schedule_wide에서는 획득 1개·상실 0개다. 두 제어기 모두 실패의 획득·구제 전이는 없었다. Stress에서 schedule_retry의 완료는 7개에서 2개로 줄었다. 대기가 언제나 유리하다는 결론도 성립하지 않는다.

현재 조건에서 추가 관측 패키지의 최종 행동 가치가 확인되지 않았다는 결론은 가능하다. 실제 detector, 카메라 장애, 다른 passive stream, 다른 선택 규칙에 대한 일반적 무가치 증거는 아니다.

#### 4. 검사 수와 checker 범위

`targeted_geometry` 115개는 23 parent × 5 정책의 궤적 감사다. 전부 통과했고 최대 최소거리 재계산 차이는 1.1102230246251565e−16m이다. 이 감사들이 확인한 결정 event는 합계 1,539개이고 연속 구간은 12,601개다. Event나 구간 수를 독립 상황 수로 세지 않는다.

`matched_content` 120개는 60 parent × 2 제어기의 fresh 대 hidden-content 비교다. 480개 결과 행 전체를 480개 독립 query 실험으로 세면 안 된다. `checks.json`의 독립 다항식 기하 감사는 targeted 115개에 대한 것이며 query 360개 경로 전체의 독립 기하 재검산을 기록한 것은 아니다.

`same_start`, `same_query_charge`, `common_stream_retained`는 코드가 구성한 조건을 True로 기록한 항목이다. 소스에서 두 대비가 같은 `start_id=2`, 같은 비용 0.3, 동일 passive stream을 사용하는 것을 확인했고 CSV 비용도 일치했다. 다만 이 세 Boolean을 별도의 독립 측정 검사 수로 세면 안 된다. Query 경로 원본은 따로 저장되지 않아 배열 일치 여부는 실행 시 기록된 비교 receipt이며, 이번 사후 검토에서는 CSV 결과 일치와 구현을 확인했다.

이번 검토에서 결과를 바꾸는 checker 계산 오류는 발견하지 못했다. 위 분모·범위 제한은 최종 보고서에 유지해야 한다.

#### 판단

기존 robust의 남은 실패는 새 catalog·wide 경로에서 안전 중단으로 바뀌었다. 완료 손실 22개에 대한 새 scheduler의 개선은 입증되지 않았고, 기존 retry보다 완료가 적었다. Query 내용의 추가 행동 가치도 이 실험에서는 0이었다. 이 부정적 결과를 보존하고, 새 최종 평가 결과와 함께 후보별 채택 여부를 판단해야 한다.

#### 5. 기존 제어 모드의 동작 보존 확인

별도 개발 namespace `[20261126,1001]`의 사전에 정한 8개 parent에서 `joint_wait_retry`와 `joint_adaptive`를 기존 v0.9 및 새 v0.10 구현으로 비교했다. 16개 paired 비교, 합계 32개 합성 rollout 모두 통과했다. 동일한 고정 시간·물리 설정에서 종료 결과, 시작·중단·완료 시각, 최소 여유·최초 침범, 접근·재탐색 횟수, 검사·관측 수와 trajectory의 knots·positions·velocities·accelerations가 정확히 일치했다. 비교한 결정 시각·승인·경계·사용 capture도 일치했다. 새 scheduler 또는 새 유효성 gate의 성능 검사가 아니라 기존 모드 및 cache 변경의 동작 보존 확인이다. 공유 호스트 실제 계산시간의 성능 주장은 하지 않는다.

근거: `check_legacy_compatibility.py`, `compatibility_protocol.json`, `compatibility_checks.json`. 최초 독립 스크립트 실행의 import 경로 문제를 results 내부 스크립트에서 수정한 뒤 검사를 완료했다. 고정된 정책·연구 소스는 변경하지 않았다.

### 8.1 새 최종 표본의 실패·완료 손실 해석

### v0.10 최종 실패·생산성 진단

완료된 최종 평가 receipt와 원시 CSV·보존 trace를 읽어 집계했다. 정책을 변경하거나 새 rollout을 실행하지 않았다. 아래 support 검사는 평가자가 실제 궤적을 사용한 사후 진단이며 정책 입력이 아니다.

#### 최종 판정

새 정책은 보편적으로 기존 정책을 대체할 단계가 아니다. 알려진 조건 1,800개에서 기존 `legacy_wait_retry`는 141개를 완료했지만, `schedule_retry`는 101개, `schedule_catalog`와 `schedule_wide`는 각각 0개를 완료했다. 네 정책 모두 이 영역에서는 실패가 0개였다. 새 catalog와 wide는 1,800개 모두 작업을 시작했으므로 이 결과를 단순히 항상 대기하는 정책으로 해석할 수도 없다. 시작한 뒤 안전 중단하는 비중이 문제다.

Stress 600개에서는 기존 정책의 완료 180개·실패 43개가 `schedule_retry`에서 완료 193개·실패 41개로 바뀌었다. 그러나 동일 parent를 짝지으면 기존 실패를 없앤 경우 11개와 새 실패를 만든 경우 9개가 함께 존재한다. 총 실패 수의 2개 감소를 모든 장면에서의 안전 개선이라고 주장할 수 없다. `schedule_catalog`는 완료 83개·실패 0개, `schedule_wide`는 완료 5개·실패 0개였다. 실패 제거와 완료율 손실을 함께 보고해야 한다.

`schedule_catalog`는 실제 장비의 지연·감속 조합을 포함하지만 운동 선언은 여전히 속도 2.5와 가속도 8이다. 따라서 stress에서 관측된 무실패를 전체 stress의 운동 support가 보장된 결과로 바꿔 말할 수 없다. `schedule_wide`는 전 입력에 동일하게 확장한 운동·센서 선언과 장비 catalog를 사용한다. 이번 평가의 wide 실패는 0개지만, 완료 성능은 알려진 조건 0/1,800, stress 5/600에 머문다. 이 선언은 합성 생성기에 한정된다.

근거: `failure_interpretation.json`의 `metrics`, `paired_transitions`, `failure_summary`; 각 run의 완료된 `test_nominal.csv`, `test_joint_shift.csv`, `test_out_of_bounds.csv`와 receipt.

##### 실패가 발생한 구간과 적용 가정

물리 정책의 실패 행 229개는 서로 다른 실패 parent 58개에서 나온다. 정책별 행을 독립적인 장면 229개로 계산하면 안 된다. 최초 침범은 222개 행에서 해당 접근의 abort가 실제 적용된 뒤 퇴피 중에 발생했고, 7개 행에서는 적용 전 또는 중단되지 않은 경로에서 발생했다. 조기 경고가 있었다는 사실만으로 실제 퇴피 안전성을 확인할 수 없다.

`schedule_retry`의 실패 41개는 모두 실제 actuator가 정책의 단일 선언 모델 밖에 있었고, 37개는 운동 속도·가속도 범위도 초과했다. 41개 모두 해당 접근에서 abort 적용 뒤 침범했다. 최초 abort 이유는 28개가 `clearance_bound`, 13개가 `observed_speed_bound_inconsistent`다. 관측의 모순을 알아차린 경우에도 남은 지연과 퇴피 과정까지 실제 조건을 포함하는 보장이 필요하다. 마지막 승인 상태로 재구성한 occupancy가 최초 침범 시 실제 장애물을 포함하지 못한 경우는 32개였다. 나머지 9개에서 그 시점의 장애물이 포함되었다는 결과는 장비 모델 범위 밖의 문제를 제거하지 않는다.

Actuator catalog를 이미 포함하는 기존 `legacy_robust_wait_retry`에도 stress 실패 3개가 남았다. 세 장면 모두 실제 최대 속도 4와 가속도 16으로 좁은 2.5/8 선언을 넘었다. 센서 반경 및 z slab의 관측된 위반은 없었다. 세 실패 모두 첫 접근에서 최초 abort가 적용된 뒤 약 0.216~0.372초에 침범했고, 마지막 승인 상태의 미래 occupancy는 세 장면 모두 침범 지점의 실제 장애물을 포함하지 못했다. 두 장면은 마지막 승인 시점부터 일부 occupancy 구의 포함 조건을 위반했고, 한 장면은 승인 시점에는 포함되었지만 이후 벗어났다. 현재 위치가 포함되었다는 사실만으로 미래의 support 유효성을 보장할 수 없음을 보여준다.

이 기존 robust 실패 세 장면은 새 catalog와 wide에서 모두 `safe_abort`로 바뀌었으며 작업 완료로 바뀐 것은 아니다. 세 장면에서 catalog의 최소 여유는 약 0.1060, 0.1142, 0.4694m, wide는 약 0.2874, 0.2616, 0.0639m다. 여러 정책 요소가 동시에 달라졌으므로 이 차이를 특정 한 요소의 단독 효과라고 해석하지 않는다.

근거: JSON의 `failure_details`, `first_hit_interpretation`, `robust_baseline_failure_matched_new_policy_results`. 첫 abort와 첫 침범은 시도별 trace에서 구분했으며, 최종 trigger 문자열을 최초 원인으로 대신 사용하지 않았다.

##### Recovery 완료 손실과 재접근

알려진 recovery parent 456개에서 `schedule_retry`는 기존 완료 37개를 잃고 3개를 새로 얻었다. 잃은 37개는 모두 두 번 접근한 뒤 `safe_abort`로 끝났고, 첫 abort 이유는 모두 `clearance_bound`였다. 첫 출발은 37개 모두 기준 정책보다 빨랐고, 시각 차이의 중앙값은 −0.84초다. 새 catalog와 wide는 각각 기존 완료 41개를 모두 잃었으며, 이 41개도 모두 두 번 접근한 후 중단했다. 출발 시점과 완료 손실 사이의 짝지어진 관계는 확인되지만, 이것만으로 조기 출발의 단독 인과효과가 입증되지는 않는다.

실제 재접근은 존재한다. 알려진 조건에서 `schedule_retry`는 1,545개 요청에서 다시 접근했지만 그중 완료는 15개다. Catalog는 1,776개, wide는 1,781개에서 다시 접근했으나 완료는 각각 0개다. 재접근 횟수를 늘린 것이 생산성 회복으로 이어지지 않았다. Stress에서는 catalog가 재접근 후 83개, wide가 5개를 완료했다. 재탐색에 들어간 횟수와 실제 다시 움직인 횟수는 아래 표에서 별도 집계한다.

근거: JSON의 `recovery_loss_diagnostics`, `paired_transitions`, `retry_utilization`. 다음 개선의 평가 대상은 현재의 무실패 선언을 완화하는 것이 아니라, 같은 물리 guard를 유지하면서 불필요한 첫 접근과 소모적인 재접근을 줄여 완료를 회복하는 전략이다. 이는 이번 고정 실험 이후의 연구 방향이며 현재 정책을 수정한 결과가 아니다.

#### 1. 전체 결과

| 영역 | 정책 | 요청 | 시작 | 완료 | 실패 | 평균 비용 |
|---|---|---:|---:|---:|---:|---:|
| out_of_bounds | always_defer | 600 | 0 | 0 | 0 | 1.000000 |
| out_of_bounds | learned_gp | 600 | 411 | 164 | 35 | 2.073918 |
| out_of_bounds | learned_hgb | 600 | 324 | 143 | 31 | 1.935858 |
| out_of_bounds | legacy_joint_adaptive | 600 | 600 | 23 | 43 | 2.504325 |
| out_of_bounds | legacy_joint_fixed | 600 | 600 | 11 | 30 | 2.108258 |
| out_of_bounds | legacy_robust_wait_retry | 600 | 249 | 45 | 3 | 1.289432 |
| out_of_bounds | legacy_speed_fixed | 600 | 600 | 8 | 28 | 1.999153 |
| out_of_bounds | legacy_wait_retry | 600 | 424 | 180 | 43 | 2.359652 |
| out_of_bounds | schedule_catalog | 600 | 600 | 83 | 0 | 1.162197 |
| out_of_bounds | schedule_retry | 600 | 600 | 193 | 41 | 2.281802 |
| out_of_bounds | schedule_wide | 600 | 600 | 5 | 0 | 1.252965 |
| out_of_bounds | speed_adaptive | 600 | 600 | 16 | 41 | 2.396947 |
| known | always_defer | 1800 | 0 | 0 | 0 | 1.000000 |
| known | learned_gp | 1800 | 797 | 112 | 0 | 1.091299 |
| known | learned_hgb | 1800 | 558 | 117 | 0 | 1.031175 |
| known | legacy_joint_adaptive | 1800 | 1800 | 87 | 0 | 1.143655 |
| known | legacy_joint_fixed | 1800 | 1800 | 52 | 0 | 1.157604 |
| known | legacy_robust_wait_retry | 1800 | 153 | 1 | 0 | 1.221683 |
| known | legacy_speed_fixed | 1800 | 1800 | 52 | 0 | 1.103046 |
| known | legacy_wait_retry | 1800 | 648 | 141 | 0 | 1.176162 |
| known | schedule_catalog | 1800 | 1800 | 0 | 0 | 1.267576 |
| known | schedule_retry | 1800 | 1800 | 101 | 0 | 1.229664 |
| known | schedule_wide | 1800 | 1800 | 0 | 0 | 1.263725 |
| known | speed_adaptive | 1800 | 1800 | 87 | 0 | 1.085080 |

#### 2. 물리 정책 실패와 선언 범위

| 정책 | 실패 | 관측된 가정 위반 건수 | 최초 침범 단계 |
|---|---:|---|---|
| legacy_wait_retry | 43 | {"speed_support": 43, "acceleration_support": 43, "actual_actuator_outside_catalog": 43} | {"retreat_after_abort_application": 41, "before_abort_application_or_uninterrupted_task": 2} |
| legacy_robust_wait_retry | 3 | {"speed_support": 3, "acceleration_support": 3} | {"retreat_after_abort_application": 3} |
| legacy_speed_fixed | 28 | {"speed_support": 26, "acceleration_support": 26, "actual_actuator_outside_catalog": 28} | {"retreat_after_abort_application": 28} |
| legacy_joint_fixed | 30 | {"speed_support": 28, "acceleration_support": 28, "actual_actuator_outside_catalog": 30} | {"retreat_after_abort_application": 28, "before_abort_application_or_uninterrupted_task": 2} |
| legacy_joint_adaptive | 43 | {"speed_support": 35, "acceleration_support": 35, "actual_actuator_outside_catalog": 43} | {"retreat_after_abort_application": 40, "before_abort_application_or_uninterrupted_task": 3} |
| speed_adaptive | 41 | {"speed_support": 33, "acceleration_support": 33, "actual_actuator_outside_catalog": 41} | {"retreat_after_abort_application": 41} |
| schedule_retry | 41 | {"speed_support": 37, "acceleration_support": 37, "actual_actuator_outside_catalog": 41} | {"retreat_after_abort_application": 41} |
| schedule_catalog | 0 | {} | {} |
| schedule_wide | 0 | {} | {} |

하나의 실패가 여러 가정을 동시에 위반할 수 있어 위반 항목의 건수를 더하면 실패 수와 다를 수 있다. 개별 원인의 반사실적 효과를 분리한 표가 아니다. 모든 실패의 최초 abort와 최초 침범 관련 접근·퇴피 시각, 실제 재접근, 센서·운동·장비 support, 마지막 승인 상태의 미래 포함은 동반 JSON에 보존했다.

Wide 정책의 최종 실패는 0건이다. 이 수치는 선언한 합성 운영 범위와 이번 고정 정책·평가에 대한 관측이며 임의의 분포 이동이나 실제 장비의 보장을 뜻하지 않는다.

#### 3. 알려진 조건 recovery의 완료 전이

| 정책 | 완료 획득 | 완료 상실 | 평균 비용 차이 |
|---|---:|---:|---:|
| schedule_retry | 3 | 37 | 0.066018 |
| schedule_catalog | 0 | 41 | 0.072217 |
| schedule_wide | 0 | 41 | 0.072217 |
| speed_adaptive | 0 | 41 | -0.061432 |
| learned_hgb | 0 | 17 | -0.130956 |
| learned_gp | 0 | 18 | -0.061105 |

비교 기준은 동일 parent의 `legacy_wait_retry`다. 다음은 새 물리 정책이 기준 정책의 recovery 완료를 잃은 사례에만 한정한 진단이다.

##### schedule_retry

완료 상실 37개. 결과: {"safe_abort": 37}. 최초 abort 이유: {"clearance_bound": 37}. 실제 접근 횟수: {"2": 37}.
양쪽 모두 시작한 사례의 첫 출발 시각 차이(새 정책 − 기준): {"n": 37, "median": -0.8400000000000004, "earlier_count": 37, "same_count": 0, "later_count": 0}. 출발 시점과 전체 정책 결과의 짝지어진 차이이며 한 구성요소의 단독 원인으로 해석하지 않는다.

##### schedule_catalog

완료 상실 41개. 결과: {"safe_abort": 41}. 최초 abort 이유: {"clearance_bound": 41}. 실제 접근 횟수: {"2": 41}.
양쪽 모두 시작한 사례의 첫 출발 시각 차이(새 정책 − 기준): {"n": 41, "median": -0.8400000000000002, "earlier_count": 41, "same_count": 0, "later_count": 0}. 출발 시점과 전체 정책 결과의 짝지어진 차이이며 한 구성요소의 단독 원인으로 해석하지 않는다.

##### schedule_wide

완료 상실 41개. 결과: {"safe_abort": 41}. 최초 abort 이유: {"clearance_bound": 41}. 실제 접근 횟수: {"2": 41}.
양쪽 모두 시작한 사례의 첫 출발 시각 차이(새 정책 − 기준): {"n": 41, "median": -0.8400000000000002, "earlier_count": 41, "same_count": 0, "later_count": 0}. 출발 시점과 전체 정책 결과의 짝지어진 차이이며 한 구성요소의 단독 원인으로 해석하지 않는다.

#### 4. 재탐색과 실제 재접근

| 영역 | 정책 | 재탐색에 들어간 요청 | 실제 재접근 요청 | 재접근 후 완료 | 재탐색만 수행 |
|---|---|---:|---:|---:|---:|
| out_of_bounds | legacy_robust_wait_retry | 38 | 26 | 11 | 12 |
| out_of_bounds | legacy_wait_retry | 36 | 23 | 17 | 13 |
| out_of_bounds | schedule_catalog | 566 | 558 | 83 | 8 |
| out_of_bounds | schedule_retry | 407 | 404 | 179 | 3 |
| out_of_bounds | schedule_wide | 586 | 586 | 5 | 0 |
| known | legacy_robust_wait_retry | 47 | 0 | 0 | 47 |
| known | legacy_wait_retry | 145 | 49 | 16 | 96 |
| known | schedule_catalog | 1776 | 1776 | 0 | 0 |
| known | schedule_retry | 1545 | 1545 | 15 | 0 |
| known | schedule_wide | 1781 | 1781 | 0 | 0 |

#### 5. 근거와 적용 범위

원본: 각 run의 `test_nominal_receipt.json`, `test_joint_shift_receipt.json`, `test_out_of_bounds_receipt.json`, `test_nominal.csv`, `test_joint_shift.csv`, `test_out_of_bounds.csv`, `test_nominal_traces.jsonl.gz`, `test_joint_shift_traces.jsonl.gz`, `test_out_of_bounds_traces.jsonl.gz`. 모든 receipt 파일 해시를 대조했다. 자세한 수치와 사례 ID는 `failure_interpretation.json`에 있다.
실패를 제거하면서 작업을 완료했는지와, 안전 중단으로 실패를 피했는지를 구분해야 한다. 기존 모드는 보존되며 새 정책의 보편적 우월성을 가정하지 않는다. 개별 trace에서 최종 trigger만으로 최초 중단 이유를 판단하지 않는다.

## 9. 실제 SLAM 연결부와 장애 복구 비교

### Workcell-R v0.10 SLAM 복구 처리 구현·검증

새로운 실제 RGB-D native 실행 8회를 완료했고 별도 원시 로그 검증 27,025개를 통과했다. 이전 두 SIGKILL 시도는 별도 보존했다. 같은 20초 clip과 같은 장애 onset에서 FIFO와 latest를 비교했다.

0.5초 장애에서는 latest가 두 반복 모두 신선한 자세를 약0.057초와0.059초 뒤 다시 제공했다. FIFO는 추적이 재개됐지만 신선한 자세의 복구는 관측 구간 끝까지 없었다. 2초 장애에서는 두 정책 모두 새 지도를 만들었고, latest의 최초 신선도 회복이 FIFO보다 빠르지 않았다. 전체 좌표 연속성의 손실은 약0.9m의 전역 ATE로 드러났다. 외부 작업 좌표 정합과 원자적 pose-map 생산자 증거가 없으므로 새 task-frame gate의 실제 작업 권한은 모든 실행에서0이었다.

#### 1. 완료한 구현과 검증 범위

contracts.py는 실제 online publication의 인과적 입력 검사, task-frame lifecycle, 명시적 외부 FrameBinding, 신선도와 복구 지표를 제공한다. 기본 gate는 다음 조건을 모두 요구한다.

1. Pose가 실제로 발행돼 현재 시각에 사용 가능함.
2. 최신 tracking 상태가 OK이고 원래 capture age가200ms 이하임.
3. Tracking 전후 map ID와 revision이 일치함.
4. Pose와 map을 원자적으로 연결한 생산자 계약이 있음.
5. 현재 map·revision·lifecycle epoch·참조 publication과 연결된 독립 외부 작업 좌표 정합이 있음.
6. 정합이 참조 pose 발행 이후 검증됐으며 현재 만료되지 않음.

Invalid, stale, 지도 변경, 정합 만료는 작업 권한을 취소한다. 새 OK pose가 이전 정합을 자동 복원하지 않는다. 지도 초기화 뒤 identity transform을 만들거나 평가용 GT를 정합 증거로 사용하지 않는다. 외부 정합을 제공하는 호출자는 그 측정 증거의 타당성을 책임져야 한다.

Native before/after counter는 원자적 pose-map 증거가 아니다. 현재 reader는 atomic_pose_map=False를 보존한다. 명시적인 require_atomic=False 모드는 snapshot-only 진단으로 표시되며 물리 동작의 허가나 안전 보장이 아니다.

| 검증 경로 | 결과 |
|---|---:|
|집중 동작 테스트|18개 통과|
|기존 v0.9 실측 stream 계약 재생|10개,15,150 publication|
|기존 측정 재생 검증|30,340개 통과|
|새 native 재시도|8회 완료,해당 재시도 실패0|
|새 native 원시 검증|27,025개 통과|
|저장 pose와 GT의 이동식 정확도 재계산|32개 metric block, 541개 검사 통과, 최대 수치 차이 0|
|이전 불완전 native 시도|SIGKILL2회,별도 보존|
|외부 정합 없이 허가된 실제 task pose|0개|

기존10개 stream의 계약 재생은 새로운 native 실행과 별도이다. 이전 측정을 새로 실행한 결과로 세지 않았다. 허가0개는 누락된 계약을 허용하지 않는 소프트웨어 동작이며 생산적인 통합 제어의 입증은 아니다.

#### 2. 고정한 새 native 실험

같은 freiburg2_desk 원본에서20초 제한 clip을 사용했다. 실제 마지막 RGB capture는19.973112초이고 각 실행의 입력은577쌍이다. Blackout onset은10초이며 길이는0.5초 또는2초다. 해당 구간의 RGB와 depth를 모두0으로 바꾸고 원래 timestamp를 유지했다. 원래 카메라 설정·ORB-SLAM3 binary·추정 및 매칭 임계값은 바꾸지 않았다.

각 길이에 FIFO/latest를 두 번 실행했다. 첫 반복은 짧은 장애부터 FIFO/latest 순서, 두 번째 반복은 긴 장애부터 latest/FIFO 순서다. Viewer를 열지 않았고 원래 영상은 읽기 전용으로 재사용했다. 실행 전 protocol과 source·input·binary 해시를 고정했다.

이 재시도 동안 부모의 streaming 주 연구가 함께 실행됐다. 전용 호스트나 동일 부하를 보장한 실험은 아니다. 반복 순서 반전으로 모든 부하 차이를 제거했다고 주장하지 않는다. 8회는 한 장면의 반복이며8개 독립 장면이 아니다.

| 장애·반복·큐 | 처리/입력 | 폐기 | 실제 처리한 blackout frame | OK publication |
|---|---:|---:|---:|---:|
|0.5초·r0·fifo|577/577|0|15|562|
|0.5초·r0·latest|501/577|76|15|486|
|2초·r0·fifo|577/577|0|60|485|
|2초·r0·latest|547/577|30|60|455|
|2초·r1·latest|480/577|97|53|420|
|2초·r1·fifo|577/577|0|60|485|
|0.5초·r1·latest|553/577|24|15|538|
|0.5초·r1·fifo|577/577|0|15|562|

입력 장애 구간은 정책 간 동일하지만 latest가 보존한 프레임은 다를 수 있다. 이 차이는 queue 정책의 일부다. 처리하지 않은 프레임을 tracking 성공으로 포함하지 않았다. 초기화 시간은 센서 replay 전에 별도로 발생하며5.008∼11.152초였다. 아래 freshness는 cold-start를 포함한 제품 지표가 아니다.

#### 3. 추적 재개, 신선도 회복, 작업 좌표 준비

복구 기준 시각은 원래 RGB clock에서10.5초 또는12초다. 복원 이후 capture를 가진 OK publication의 최초 발행 시각으로 tracking recovery를 계산한다. Fresh recovery는 그중 발행 시 capture age가200ms 이하인 첫 시각이다. 첫 회복은 지속 회복을 뜻하지 않는다.

| 장애·반복·큐 | 첫 OK 지연,초 | 첫 fresh 지연,초 | 첫 OK pose age,초 | map ID | 재지역화 로그 |
|---|---:|---:|---:|---|---:|
|0.5초·r0·fifo|0.949331|미관측|0.944714|0|1|
|0.5초·r0·latest|0.056571|0.056571|0.051954|0|1|
|2초·r0·fifo|1.089726|1.089726|0.021080|0, 1|0|
|2초·r0·latest|1.100725|1.100725|0.032079|0, 1|0|
|2초·r1·latest|1.319123|1.319123|0.050221|0, 1|0|
|2초·r1·fifo|1.090324|1.090324|0.021678|0, 1|0|
|0.5초·r1·latest|0.059360|0.059360|0.054743|0|1|
|0.5초·r1·fifo|1.667486|미관측|1.662869|0|1|

관측된 최초 fresh publication은 모두 before/after snapshot도 일치했다. 이 일치는 원자적 pose-map 연결이나 기존 task-frame 복원을 증명하지 않는다.

0.5초 FIFO의 복원 후 OK publication은 반복별285개지만 fresh publication은 둘 다0개다. 각각 마지막 발행22.757827초와22.612506초까지 회복이 관측되지 않아 first_fresh_delay=null, right_censored=true로 남겼다. Latest의 복원 후 fresh publication은208/213,261/261이다.

2초 장애에서는 네 실행 모두 map0에서map1로 바뀌고 재지역화 성공 로그는0이었다. Fresh pose가 다시 나오는 것은 새 지도에서의 추적 재개다. FIFO보다 latest의 최초 회복이 빠르다고 주장할 수 없다. 외부 작업 좌표 정합은 제공되지 않았으며 task-ready publication과 decision은 모두0이다.

| 장애·반복·큐 | Fresh-valid / 전체400 decision | Fresh+snapshot 일치 /400 | Task-ready |
|---|---:|---:|---:|
|0.5초·r0·fifo|9/400, 2.25%|9/400, 2.25%|0|
|0.5초·r0·latest|353/400, 88.25%|340/400, 85.00%|0|
|2초·r0·fifo|204/400, 51.00%|195/400, 48.75%|0|
|2초·r0·latest|336/400, 84.00%|323/400, 80.75%|0|
|2초·r1·latest|305/400, 76.25%|296/400, 74.00%|0|
|2초·r1·fifo|227/400, 56.75%|219/400, 54.75%|0|
|0.5초·r1·latest|387/400, 96.75%|370/400, 92.50%|0|
|0.5초·r1·fifo|14/400, 3.50%|14/400, 3.50%|0|

20Hz의400개 결정 시점은 각 정책에서 동일하다. 각 시점에 이미 발행된 최신 pose만 사용하고 최신 invalid를 과거 valid로 대체하지 않는다. Capture 이후200ms 한도는 위치·장비 안전의 충분조건이 아니며, 이 구현은 독립 객체 점유나 물리 액추에이터와 결합된 시스템을 아직 측정하지 않는다.

#### 4. 같은 capture 시점으로 비교한 정확도

FIFO/latest의 capture timestamp 교집합과 같은 GT 대응 집합을 사용했다. 각 trajectory를 별도의 SE(3) 변환으로 정렬하고 scale은1로 고정했다. 동일 global transform을 강제로 공유하는 비교가 아니다. Online은 당시 발행된 pose이고 final은 사후 최적화 결과이다.

| 장애·반복 | 공통 capture online/final | GT 대응 online/final | Online ATE FIFO/latest,mm | Final ATE FIFO/latest,mm |
|---|---:|---:|---:|---:|
|0.5초·r0|486/487|394/394|13.139/11.952|11.750/9.637|
|2초·r0|455/456|379/379|893.702/893.365|890.840/889.992|
|0.5초·r1|538/539|457/457|10.461/12.365|8.106/10.775|
|2초·r1|420/421|335/335|940.432/951.540|937.790/948.146|

2초 장애의 전역 ATE는 약0.9m다. 이는 새 지도에서 pose가 다시 OK가 되어도 원래 좌표 연속성이 복구되지 않았다는 문제를 포함한다. 단일 map 안의 국소 drift만 측정한 값으로 해석하면 안 된다. 짧은 장애에서는 online ATE의 우열이 반복에 따라 달랐다.

RPE는 기존 고정 evaluator의1초 최근접 endpoint,0.02초 허용 오차 규칙을 사용한다. 수학적 정의는 TUM RPE이지만 역사적 공식 CLI의 모든 pair-selection 기본값과 동일하다는 주장은 하지 않는다.

| 장애·반복 | 공통 RPE pair | Online RPE 위치 FIFO/latest,mm | Final RPE 위치 FIFO/latest,mm | Online RPE 회전 FIFO/latest,deg | Final RPE 회전 FIFO/latest,deg |
|---|---:|---:|---:|---:|---:|
|0.5초·r0|263|13.994/14.201|10.417/9.342|0.6019/0.6453|0.5841/0.5627|
|2초·r0|269|13.045/13.185|9.120/9.309|0.6140/0.5974|0.5422/0.5646|
|0.5초·r1|354|12.556/12.946|9.425/9.229|0.6192/0.5755|0.5822/0.5736|
|2초·r1|209|13.601/14.708|9.665/9.954|0.6396/0.6770|0.5922/0.6046|

Online translational RPE는 네 비교 모두 latest가 소폭 더 크다. 따라서 신선도 개선을 위치 정확도 개선으로 바꾸어 설명하지 않는다. 국소1초 RPE가 작아도 map reset에 따른 전역 좌표 단절은 남을 수 있다. 최종 궤적 개선도 온라인 제어 입력에 소급하지 않는다.

GT가 없는 구간은 제외했으며 오차0으로 세지 않았다. 공통 frame 재평가는 평가 시점의 차이를 줄이지만 이전 입력 프레임, background map 최적화, 실행별 호스트 부하 차이를 제거하지 않는다. 대응되는 no-fault 실행이 없으므로 blackout 자체의 절대 손실을 추정하는 인과 실험도 아니다.

#### 5. 보존한 실패와 자원 조건 변화

| 이전 시도 | 결과 |
|---|---|
|30초 clip 첫0.5초 FIFO|238.967초 후 SIGKILL,810개 완전한 online 행 보존, 완료 metadata와 final trajectory 없음|
|별도20초 clip 첫0.5초 FIFO|38.874초 후 SIGKILL, Vocabulary 이후 Atlas 초기화 중 종료, online 행 없음|

두 시도의 protocol·receipt·부분 원시 출력은 results와resource_results에 보존했다. 이 시도들을 완료된 stream의 회복 실패율이나 paired 성능에 합치지 않는다. 초기 SIGKILL 원인은 확정하지 못했다. OOM counter와 cgroup 한도는 노출되지 않았다.

이후 MemAvailable이 약1.34GB에서5GB 이상으로, load average가 약28∼33에서약5.8로 개선됐다. 관측 가능한 AS/DATA/CPU rlimit은unlimited였다. cgroup 제한이 없다는 사실까지 확인한 것은 아니다.

이 실질적인 자원 변화 후 새 resource_retry_results에 같은20초 physical/evaluation plan을 별도 등록했다. 변경은 새 output/provenance와 현재 부모 주 연구가 함께 실행된다는 runtime 설명이다. 알고리즘·센서 설정·입력 시간창·fault·순서·평가 지표는 유지했다.

매 실행 전 MemAvailable≥3.5GB를 확인했고 실행 중0.6GB 미만이면 중단하도록 했다.2초 간격으로 MemAvailable과 native RSS를 기록했다. 첫 native 오류 시 나머지를 중단하는 규칙을 고정했다.8회 모두 오류 없이 끝났으며 최소 관측 MemAvailable은약4.59GB, native sampled peak RSS는약0.58∼0.59GB였다. 실제 peak 전체를 연속 측정한 것은 아니다. 실행 wall은25.437∼31.360초였다.

#### 6. 재현과 검증의 범위

resource_retry_results/verification.json은27,025개 검사에서PASS이다. 원래 workspace의 고정 source·binary·입력 해시, 입력 처리/폐기 분할, 인과적 발행 시각, 보존된 capture age, first recovery, censoring, 결과 파일 해시를 확인했다. ATE/RPE는 별도 검증돼 있던 v0.9 evaluator를 그대로 사용했다.

verify_recovery_logs_portable.py는 이동한 패키지에서 원시 로그와 포함된 source·association을 검사한다. 결과 status는RAW_LOG_PASS이고 제외된 외부 binary·이미지·기타 prerequisite를 별도로 나열한다. 이 검증은 native 재실행이나 생략한 source 검사를 대신하지 않는다.

rescore_accuracy_portable.py는 포함된 online/final pose, 공식 GT와 고정 v0.9 evaluator만으로 ATE/RPE를 재계산한다. 이미지, native binary, 원래 절대 경로는 필요하지 않다. Per-run 16개와 공통 capture 비교 16개를 합한 32개 metric block에서 541개 검사를 통과했고 최대 수치 차이는 0이었다. 결과 status는 ACCURACY_RECOMPUTATION_PASS다. 같은 evaluator로 점수 재현성을 확인한 것이며 두 번째 독립 지표 구현으로 교차 검증했다는 뜻은 아니다. GT는 사후 평가에만 사용했고 작업 좌표 정합으로 전달하지 않았다.

패키지의 원래 검증 receipt는 그대로 보존한다. 이동식 감사와 재계산은 별도 압축 해제 사본에서 실행한다. 각 도구는 결과 receipt를 쓰므로 보존용 패키지에서 직접 실행하면 안 된다. 전체 native 해시 검증과 이동식 원시 로그 검증을 같은 PASS로 합치지 않는다.

실제로 목록에 기록한 일반 파일 171개만 새 임시 경로에 배치하고 테스트, 기존 stream 재생, 새 원시 로그 감사, 정확도 재계산을 모두 다시 실행했다. 네 명령 모두 통과했다. Native binary는 외부 미검증 항목으로 남았고 원본 RGB/depth 영상과 vocabulary는 복사하지 않았다. portable_validation/verification.json과 당시 input_manifest.json에 이 재배치 검증을 보존했다. 최종 입력 목록은 이 검증 receipt를 추가로 포함한다.

contracts/replay_contracts는v09/v10 sibling 구조에서 이동 가능하다. Native protocol과 command receipt의 절대 경로는 당시 provenance로 보존했다. 기존 protocol을 편집해 원래 경로 검사를 강제로 통과시키면 안 된다. 새로운 native 실행에는 원래 영상과 동일 binary·의존성, 새로운 등록과 출력 위치가 필요하다.

#### 7. 남은 통합 의존성

외부 작업 좌표 정합, 원자적 pose-map 발행, 실제 detector·객체 점유, 액추에이터 반응, 스마트폰 지연은 이 평가에 포함되지 않는다. 현재 성과는 실제 SLAM에서 queue 정책의 신선도 효과를 확인하고, 신선한 pose와 작업 좌표 유효성을 구분해 누락된 근거로 작업을 재개하지 않도록 만든 것이다.

보고서와 패키지는 다음 근거를 구분한다:18개 소프트웨어 테스트, 기존10개 측정 stream 재생, 새8개 native 실행, 앞선2개 불완전 실행. 독립 장면 수, 실행 수, publication 수를 같은 표본 수로 합치지 않는다.

#### 8. 근거 파일

- contracts.py, ../tests/test_slam_contracts.py.
- contract_replay/verification.json.
- native_execution_status.json, implementation_verification.json.
- resource_retry_results/protocol.json, summary.json, verification.json.
- resource_retry_results/각 실행의 online.csv, dropped.csv, run.json, run_receipt.json, resource_samples.json.
- results/failure_summary.json, resource_results/failure_summary.json.
- resource_retry.py, verify_recovery.py, verify_recovery_logs_portable.py.
- rescore_accuracy_portable.py, resource_retry_results/accuracy_recomputation.json.
- ../results/slam_portable_inputs.json과 함께 포함한 v0.9 reference_data·reference_tools.
- review의 재시도 전 문서와 검증 receipt.

SLAM 자체의 학술적 위치 추정 평가와 제어에 사용할 pose 발행 조건은 구별한다. [ORB-SLAM3 공식 저장소](https://github.com/UZ-SLAMLab/ORB_SLAM3)와 기존 실행에 포함된 TUM 평가 도구를 근거로 삼았다. 새 native 비교의 성능·복구 지표는 위 SLAM 보고서와 workcell_r_v10/real_slam/resource_retry_results/summary.json에 있고 원시 검증은 workcell_r_v10/real_slam/resource_retry_results/verification.json에 있다. 등록된 두 반복의 관측 결과를 임의의 장면·장치에 대한 일반 성능 보장으로 확대하지 않는다. 과거의 실제 로그를 새 계약 코드로 검사한 수치를 새 SLAM 실행 결과로 세지 않는다.

재실행에는 고정 binary·vocabulary·TUM RGB-D 데이터와 충분한 계산 자원이 필요하다. 보존한 첫 실패 실행의 810행은 완료 궤적이 아니다. 이전 두 차례 SIGKILL의 원인이 메모리 부족이라고 확정할 수 있는 카운터는 없었다. 재시도에서 바뀐 자원 상태와 완료 여부는 native_execution_status.json 및 해당 preflight·receipt로 구분한다.

## 10. PHT·ABC 전문성의 연결과 증거 수준

장비 건강 상태를 actuator catalog의 제안 집합으로 연결하는 API와, 통계적 잔여 오차를 관측 packet으로 전달하는 API를 구현했다. 두 연결부는 별도의 physical-support 근거가 있을 때만 물리 감독기에 반영한다. 현재 데이터는 고정된 합성 fixture다. 400개 calibration과 200개 test를 사용한 계약 예시를 실제 PHT LSTM이나 실제 detector ABC 학습 성과로 주장하지 않는다.

건강 상태 제안 집합의 관측 포함률은 98%였다. 별도 attestation이 없을 때는 전체 catalog를 유지한다. 합성 plant의 정확한 oracle attestation을 명시적으로 제공한 예시에서는 200개 모두 실제 actuator를 포함했고 196개에서 catalog가 줄었으며 평균 크기는 1.315였다. 이는 oracle 조건의 계약 검증이다. ABC 통계 잔차 구간의 test coverage는 99.5%였으나 통계 근거만 있는 packet은 모두 물리 guard 입력으로 거부했다. 별도로 선언한 물리 support를 가진 예시의 200개 packet은 그 support 안에 있었다.

근거: contracts.py, contracts_demo.py, results/contracts_fixture_v2/results.json과 protocol.json. 수정 전 fixture_v1은 같은 parent를 사용했으므로 두 버전을 합쳐 표본 수를 늘리지 않았다.

전문성을 더해 개선할 부분은 학습된 건강 상태를 실제 제동·지연 측정과 연결하는 단계와, 객체 검출의 calibrated residual을 카메라 외부 파라미터·시간 동기·SLAM 지도 lifecycle과 함께 전달하는 단계다. 지금 구현은 이 데이터가 안전 근거의 범위를 넘어 사용되지 않도록 연결 계약을 만든 상태다. 실측 건강 상태, 실제 객체 추적, 동기화된 phone·robot 데이터가 없으므로 그 부분의 성능 향상 수치를 제시하지 않는다.

## 11. 재검증, 버그 수정과 원본 보존

| 항목 | 결과 | 근거 |
| --- | --- | --- |
| 동작 테스트 | 50개 통과, 하위 테스트 4개 통과 | results/final_tests_v1.log |
| 본 실험 재계산 | PASS | results/locked_v10/verification.json |
| 재계산 최대 수치 차이 | 2.1760371282653068e-14 | 같은 verification.json |
| 선택 행동 재계산 | 18720 | 같은 verification.json |
| 보존 궤적 독립 재평가 | 2370 | 같은 verification.json |
| 도착 시각·인과성 trace 사건 | 22281 | 같은 verification.json |
| 확장 sensor support 확인 | 35256 | 같은 verification.json |
| 실제 SLAM 과거 로그 계약 재생 | 10 stream, 15,150 publication, 30,340 checks 통과 | real_slam/contract_replay/verification.json |
| 새 native SLAM 상태 | 새 native 비교 8개 완료와 원시 검증 통과, 실패 시도 2개 보존 | real_slam/native_execution_status.json |

첫 통합 시험은 저장한 HGB 모델을 재로딩한 뒤 whole-estimator fingerprint가 달라져 검증이 실패했다. 확인한 문제는 모델 전체를 대상으로 한 hash가 저장·복원 뒤 안정적으로 유지되지 않는다는 것이며, 어느 내부 필드 하나가 차이를 만들었는지는 별도 원인 분리 실험으로 확정하지 않았다. 예측에 영향을 주는 tree field와 GP posterior, 특징 변환, 고정 lambda를 논리적 순서로 해시하도록 수정했다. 구조화한 tree 배열은 field별로 읽어 padding byte에 의존하지 않는다. 수정 전 소스와 실패 receipt는 development_integration_v1/source_snapshot과 verification.json에 남겼다.

수정 후 실제 HGB·GP의 저장·복원에서 지문·선택·비용 상한을 보존하고 tree 값·GP posterior·lambda 변경을 거부하는 회귀 검증을 포함해 18개 집중 테스트를 통과했다. 같은 개발 parent를 사용한 v2 통합 시험에서도 재계산을 확인했다. 비용·완료 예측식과 목표를 이 수정으로 바꾸지 않았고, 재시험을 새로운 독립 표본으로 합산하지 않는다. 근거: results/decision_checks_v2.json, tests/test_decision.py, development_integration_v2/verification.json과 analysis.json.

원래 v0.9 코드와 결과의 hash를 baseline_preservation.json으로 고정했다. 저장공간 확보를 위해 이미 완전히 추출된 공식 데이터의 중복 압축 파일만 모든 파일 내용의 SHA256 일치를 확인한 뒤 제거했다. RGB·depth 원본과 실험 결과는 보존했다. 제거된 중복 archive의 hash, 파일 수, 용량은 results/redundant_archive_cleanup.json에 기록했다. 이는 결과나 실패 기록의 삭제가 아니다.

| 기존 동작 호환성 항목 | 결과 |
| --- | --- |
| 개발 parent | 8 |
| 짝지은 비교 | 16 |
| 물리 rollout | 32 |
| 대조한 scalar field | 22 |
| 정확히 대조한 궤적 배열 | knots, positions, velocities, accelerations |
| 검증 상태 | PASS |

이 호환성 검사는 같은 고정 clock·운동·actuator 설정에서 기존 joint_wait_retry와 joint_adaptive의 행동 보존을 확인했다. 새 scheduler·유효성 gate 또는 실제 CPU 시간의 동등성을 주장하는 검사는 아니다. 고정 개발 parent의 회귀 확인이며 모집단 성능 주장에 합산하지 않는다. 전체 비교 receipt와 source hash는 results/diagnostics_v1/compatibility_checks.json에 있다.

## 12. 남은 문제와 다음 개발의 통과 조건

| 우선순위 | 남은 문제 | 구체적인 변경·실험 | 통과 판단 |
| --- | --- | --- | --- |
| 1 | 복구 상황의 완료 손실 | 현재 정책의 후보별 예상 clearance, 실제 abort 지점, wait offset을 비교하고 대기·재접근 계획을 별도 버전에서 재설계 | 미리 고정한 새 test에서 기존 완료 손실을 계량하고 위험·완료 조건 모두 통과 |
| 2 | 넓은 물리 범위의 보수성 | 실제 장비의 제동·지연 측정으로 독립 actuator support 작성 | 근거 없이 catalog를 줄이지 않고 불필요 중단 감소 확인 |
| 3 | 실시간 처리 여유 | 배포 목표 장치에서 같은 episode와 deadline으로 처리시간·watchdog·물리 반응 측정 | 캐시 계산 개선과 제시간 작동을 각각 검증 |
| 4 | native SLAM의 실제 작업 통합 | 측정한 복구 로그를 실제 외부 작업 정합·원자적 pose-map 발행·제어 입력 계약과 연결 | 신선한 pose 복구와 독립 task frame binding을 구분해 측정 |
| 5 | 선택 비용 coverage와 모집단 변화 | 고정 선택 정책에 대해 새로운 calibration·test를 수집, started·domain별 진단 유지 | 교환가능성 적용 범위 명시; 작은 선택 표본의 무한 구간 방지 |
| 6 | PHT·ABC 실데이터 통합 | 실제 건강 상태·검출 residual·timestamp·외부 파라미터를 계약에 연결 | 합성 oracle과 구분한 독립 실측 검증 |

이번 버전은 위 항목에 대한 실행 코드와 평가 경로를 갖췄다. 미통과한 정책을 결과가 좋아 보이도록 사후 가중치·분모·비용 단가를 바꿔 승인하지 않았다. 주 실험 결과를 이용해 다음 버전을 바꾸면 그 결과는 개발 정보가 되며, 새 평가 parent와 고정 기준이 필요하다.

## 13. 재현과 산출물

압축 파일은 workcell_r_v08, workcell_r_v09, workcell_r_v10을 같은 상위 디렉터리에 배치한다. 합성 실험·검증에 필요한 기반 코드와 v0.9 parent 식별 자료, 실제 SLAM 과거 발행 로그를 포함한다. 대용량 원본 영상과 native build 환경은 중복 포함하지 않는다. 설치 의존성은 workcell_r_v10/requirements.txt, 명령은 README.md, portable 검증 결과는 별도 verification JSON을 따른다.

원시 결과, 코드 hash, 실패한 개발 검증, 미완료 native 실행 로그, 완료 단계 receipt를 함께 보존한다. 완료 stage의 재사용은 파일 hash와 protocol·정책 fingerprint가 일치할 때만 허용한다. 완성되지 않은 stage는 완료 표본에 합치지 않는다.

~~~bash
python -m pytest -q workcell_r_v10/tests
python -m workcell_r_v10.verify --out workcell_r_v10/results/locked_v10
python -m workcell_r_v10.analyze --out workcell_r_v10/results/locked_v10
~~~

검증과 분석을 실행하면 해당 verification·analysis 파생 파일이 다시 작성될 수 있다. 최초 전달한 결과를 보존하려면 압축 해제한 사본에서 실행한다. 새 전체 실험은 README의 reproduction 경로를 사용한다.

SLAM replay만 재현하는 데 필요한 파일과 명령은 results/slam_portable_inputs.json을 따른다. 실제 SLAM native 재실행은 외부 원본 데이터와 고정된 native 의존성이 필요하다.

## 14. 참고자료

1. [ORB-SLAM3 공식 구현](https://github.com/UZ-SLAMLab/ORB_SLAM3)
2. [TUM RGB-D 평가 도구](https://cvg.cit.tum.de/data/datasets/rgbd-dataset/tools). 이번 웹 재확인에서는 사이트 응답 시간이 초과돼 기존 다운로드 provenance와 포함된 도구를 근거로 사용했다.
3. [Angelopoulos·Bates, Conformal prediction](https://arxiv.org/abs/2107.07511)
4. [Angelopoulos 등, Learn then Test](https://arxiv.org/abs/2110.01052)
5. [Maurer·Pontil, Empirical Bernstein bounds](https://arxiv.org/abs/0907.3740)
6. [Wabersich·Zeilinger, Predictive safety filter](https://arxiv.org/abs/1812.05506)
7. [Marvel·Norcross, NIST speed and separation monitoring](https://www.nist.gov/publications/implementing-speed-and-separation-monitoring-collaborative-robot-workcells)

외부 문헌은 방법과 평가 배경의 근거다. 이 프로젝트의 성능 수치는 해당 문헌의 결과를 가져온 것이 아니라 함께 제공한 실행 결과에서 계산했다.
