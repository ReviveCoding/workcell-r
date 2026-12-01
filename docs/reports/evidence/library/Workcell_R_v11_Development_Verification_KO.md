# Workcell-R v0.11 개발·성능 평가·독립 검증

작성 기준일: 2026-11-27. 이 보고서는 완료된 실험과 코드 상태를 설명한다. 본문 표의 수치는 동봉된 원시 CSV와 JSON에서 계산했다.

## 1. 이번 개발의 결과

출발 계획, 재시도, 복귀 속도, 거리 하한, 학습 선택기, query 판단, specialty 연결부, SLAM 처리 경로를 구현했다. 기존 v0.8부터 v0.10까지의 587개 파일은 해시가 동일하다. 수정 전 개발 결과도 보존했다.

정상 범위 평가 1,200개 parent에서 통합 계획은 기존 v0.10 schedule의 완료 61건을 140건으로 늘렸다. 기존 연구 비교 기준인 legacy_wait_retry의 완료는 87건이다. 통합 계획의 평균 대리비용은 1.231430, v0.10 schedule은 1.232796, legacy 비교 기준은 1.182685다. 완료 증가와 비용 변화를 함께 평가해야 한다.

Stress 600개 parent에서 통합 계획의 완료는 185건, 실패는 35건이었다. 같은 표본의 v0.10 schedule은 완료 175건, 실패 39건이다. 단일 actuator 모델과 정상 범위의 운동 가정을 벗어난 stress이므로 이 정책을 배포 가능한 안전 정책으로 표시하지 않는다.

8개 후보와 3개 fit의 최종 결합 인증에서 전체 기준을 통과한 수는 0 / 24다. 완료, 위험, 비열등성, 비용을 함께 요구하는 연구 gate를 유지했다. 새 native SLAM 영상 실행은 0회이며, 실제 로봇과 휴대전화 성능도 측정하지 않았다.

근거: 최종 원시 결과 (Original archive path: `workcell_r_v11/results/locked_v11/test_outcomes.csv`), 집계와 paired 분석 (Original archive path: `workcell_r_v11/results/analysis_v1/analysis.json`), 최종 독립 검증 (Original archive path: `workcell_r_v11/results/verification_v2/verification.json`).

## 2. 구현한 변경과 적용 범위

| 부분 | 구현 | 현재 근거 |
| --- | --- | --- |
| 미래 monitor utility | 도착한 관측의 age·오차·속도 추정으로 네 단계의 후퇴 가능성을 예상해 순위를 계산 | 합성 전체 rollout 및 미래 packet 불변성 검사 |
| 출발과 재시도 | 출발 구간 경계·중간·마지막 가능 시각, 절대 목표 유지, 새 관측과 기회 개선을 요구하는 재접근 | 단계별 ablation과 같은 parent 비교 |
| 속도 | 하강과 복귀 속도 상한 분리, 전체 dwell과 원래 home·deadline 유지 | 가속도·속도·연속 dwell 및 궤적 재계산 |
| 거리 | 같은 ball 교집합과 slab에서 dual 하한 계산, 차단점만 refinement | 알려진 해, 독립 최적화, 실제 support 내부 표본 검사 |
| 계산 | catalog의 한 모델이 확정 거절하면 후속 검사를 생략 | 기록된 시계와 실제 측정 watchdog 비교 |
| 선택기 | 같은 parent에서 baseline 대비 차이 학습, outcome과 일관된 비용, 두 예측의 보수적 결합 | 서로 다른 학습·선택·보정·인증·test parent |
| Query | 응답 deadline, 실제 새 내용, passive stream 중복, 예상 순가치를 검사 | 대기, 단일 fresh packet, cache revision을 분리한 720행 재실행 |
| PHT·ABC 연결 | causal 제동 이력 adapter와 중심 전용 물리 support bridge | 합성 session·단일 결정 검증. 원 PHT/ABC 모델 실행은 없음 |
| SLAM | bounded decode queue, producer 내부 snapshot, 외부 anchor 등록, native 실행 준비 도구 | C++ harness와 기존 측정 service-time 기록. 새 native 정확도 결과는 없음 |

새 controller 옵션은 기본적으로 꺼져 있으며, 평가 조합은 `study.SPECS`에 명시했다. 실제 이동 승인은 도착한 evidence와 원래 물리 guard가 담당한다. 이 설계는 제안한 행동과 제약 검사 경로를 분리하는 predictive safety filter의 일반적 접근과 연결되지만, 해당 논문의 보장을 이 구현에 자동으로 적용하지 않는다. [방법 배경](https://arxiv.org/abs/1812.05506).

## 3. 데이터, 분리, 고정 시점

| 단계 | fit당 독립 parent | 3개 fit 합계 | 역할 |
| --- | --- | --- | --- |
| Train | 160 | 480 | 동일한 관측 feature로 상대 및 절대 예측기 학습 |
| Selection | 120 | 360 | 유한 threshold·가중치 집합에서 정책 고정 |
| Calibration | 160 | 480 | 고정한 비-defer 선택의 비용 보정, 정책 피드백 없음 |
| 초기 certification | 800 | 2400 | 소표본 진단으로 보존 |
| 추가 certification | 800 | 2400 | 결과 확인 전에 수학적 표본 수 부족을 확인해 고정 |
| 최종 test | 600 | 1800 | nominal 200, joint_shift 200, stress 200 |
| 중복 없는 전체 | 2640 | 7920 | runtime 반복 및 별도 fixture를 합산하지 않음 |

로봇은 고정된 XY 위치에서 수직 접근·작업·복귀를 하는 점 경로로 모델링했고, 장애물 위치는 3차원이다. 실패는 연속 경로에서 두 점 사이 거리가 0.4m 기준을 침범한 경우다. 실제 다관절 로봇의 전체 body collision 검증이 아니다. 기본 task horizon은 5초이며, 실제 복귀가 그 밖으로 이어지는 경우 기록된 일정속도 연장 규칙으로 추가 경로를 채점한다. 이 외삽도 합성 모델의 일부다. Actuator catalog는 네 개의 명시적 delay·감속 조합이며 두 끝점 사이의 모든 연속 값에 대한 보장을 뜻하지 않는다.

본 실험과 추가 인증은 총 50,400개의 controller simulation을 포함한다. 여러 정책을 같은 parent에 적용했으므로 50,400개를 독립 환경 표본으로 세지 않는다. 최종 test의 30,600개 정책 행은 1,800개 독립 parent에서 나온다. Known은 nominal과 joint_shift를 같은 비중으로 합친 1,200개이고, stress는 별도 600개다.

초기 800개 certification만으로는 8개 domain와 case의 교차 집단 모두가 최소 표본 수를 충족할 수 없었다. 정책별 수준 0.05 / (8 × 3)에서 실패 0건으로 위험 5% 상한을 통과하려면 집단마다 적어도 121회 실행이 필요하다. 8 × 121은 800보다 크다. 이 산술에 따라 결과 파일이 생기기 전에 fit마다 800개를 추가하도록 등록했고, 결합 1,600개만 최종 release endpoint로 사용했다. 결과를 보고 유리할 때 표본 수를 늘리는 절차는 사용하지 않았다. 현재 파일과 등록 guard의 시점 검증을 제공하며, 이를 외부의 서명된 사전 등록으로 표시하지 않는다.

근거: 본 protocol (Original archive path: `workcell_r_v11/results/locked_v11/protocol.json`), 표본 추가 protocol (Original archive path: `workcell_r_v11/results/certification_extension_v1/protocol.json`), 검증기 (Original archive path: `workcell_r_v11/verify.py`). 위험 검사의 배경은 [Learn then Test](https://arxiv.org/abs/2110.01052)이며, 이 구현의 세부 gate와 적용 조건은 저장된 protocol이 정한다.

## 4. 같은 새 parent에서의 전체 성능

### 4.1 정상 선언 범위: 1,200개 parent

| 정책 | 시작 | 완료 | 완료율 | 실패 | 평균 대리비용 | 실제 재접근 |
| --- | --- | --- | --- | --- | --- | --- |
| always_defer | 0 | 0 | 0.00% | 0 | 1.000000 | 0 |
| legacy_wait_retry | 448 | 87 | 7.25% | 0 | 1.182685 | 44 |
| speed_adaptive | 1200 | 52 | 4.33% | 0 | 1.089653 | 0 |
| v10_schedule | 1200 | 61 | 5.08% | 0 | 1.232796 | 1029 |
| monitor_only | 1200 | 73 | 6.08% | 0 | 1.250683 | 742 |
| departure_windows | 1081 | 79 | 6.58% | 0 | 1.234147 | 610 |
| retained_plan | 1149 | 118 | 9.83% | 0 | 1.227094 | 637 |
| conditional_retry | 1149 | 116 | 9.67% | 0 | 1.228012 | 277 |
| phase_profiles | 1194 | 140 | 11.67% | 0 | 1.231426 | 359 |
| integrated | 1194 | 140 | 11.67% | 0 | 1.231430 | 359 |
| robust_integrated | 1200 | 5 | 0.42% | 0 | 1.333475 | 353 |
| wide_integrated | 1200 | 0 | 0.00% | 0 | 1.330385 | 268 |
| absolute_hgb | 369 | 91 | 7.58% | 0 | 1.019842 | 41 |
| absolute_gp | 617 | 100 | 8.33% | 0 | 1.087923 | 106 |
| selected_paired | 537 | 94 | 7.83% | 0 | 1.062700 | 42 |
| selected_consistent | 522 | 90 | 7.50% | 0 | 1.071918 | 57 |
| selected_hybrid | 430 | 86 | 7.17% | 0 | 1.074872 | 43 |

### 4.2 Stress: 600개 parent

| 정책 | 시작 | 완료 | 완료율 | 실패 | 평균 대리비용 | 실제 재접근 |
| --- | --- | --- | --- | --- | --- | --- |
| always_defer | 0 | 0 | 0.00% | 0 | 1.000000 | 0 |
| legacy_wait_retry | 419 | 152 | 25.33% | 43 | 2.400257 | 41 |
| speed_adaptive | 600 | 16 | 2.67% | 45 | 2.522167 | 0 |
| v10_schedule | 600 | 175 | 29.17% | 39 | 2.245355 | 424 |
| monitor_only | 600 | 92 | 15.33% | 37 | 2.302765 | 212 |
| departure_windows | 578 | 109 | 18.17% | 36 | 2.245027 | 172 |
| retained_plan | 582 | 168 | 28.00% | 36 | 2.174917 | 160 |
| conditional_retry | 582 | 168 | 28.00% | 36 | 2.172912 | 110 |
| phase_profiles | 596 | 185 | 30.83% | 35 | 2.125262 | 154 |
| integrated | 596 | 185 | 30.83% | 35 | 2.125333 | 154 |
| robust_integrated | 599 | 99 | 16.50% | 2 | 1.240237 | 148 |
| wide_integrated | 599 | 16 | 2.67% | 0 | 1.289293 | 163 |
| absolute_hgb | 352 | 119 | 19.83% | 30 | 1.919228 | 59 |
| absolute_gp | 460 | 154 | 25.67% | 35 | 2.087028 | 92 |
| selected_paired | 388 | 134 | 22.33% | 35 | 2.085000 | 56 |
| selected_consistent | 401 | 114 | 19.00% | 37 | 2.172058 | 57 |
| selected_hybrid | 347 | 127 | 21.17% | 38 | 2.190675 | 51 |

`legacy_wait_retry`는 이전 연구의 비교 기준이고 `v10_schedule`은 이전 schedule 구현이다. `robust_integrated`는 네 actuator 모델을 모두 선언하지만 장애물 운동은 정상 범위다. `wide_integrated`는 모든 domain에 동일하게 더 넓은 속도·가속도·센서 범위와 네 모델을 적용한다. Stress의 latent domain은 simulated plant 설정과 평가에만 쓰며, 선택 feature나 계획 기준에 넣지 않는다.

비용은 완료 0, defer 1, 안전 중단 1.1, 실패 20에 사용 관측 참조 수의 0.005배와 guard 횟수의 0.001배를 더한다. 기존 비용 정의를 유지했으며, cached 관측 참조 수를 실제 센서 취득 가격으로 해석하지 않는다. 평균 비용이 1보다 높으면 이 지표에서는 항상 defer보다 비싸다. 항상 defer는 완료율이 0이므로 전체 release gate를 통과할 수 없다. 근거: 정책별 세부 표 (Original archive path: `workcell_r_v11/results/analysis_v1/pooled_policy_metrics.csv`).

## 5. 어떤 변경이 실제 차이를 만들었는가

### 정상 범위의 순차 ablation

| 추가한 변경 | 새 완료 | 잃은 완료 | 완료 순증 | 비용 차이 | 새 실패 | 해결된 실패 |
| --- | --- | --- | --- | --- | --- | --- |
| v10_schedule → monitor_only | 15 | 3 | 12 | +0.017888 | 0 | 0 |
| monitor_only → departure_windows | 10 | 4 | 6 | -0.016536 | 0 | 0 |
| departure_windows → retained_plan | 44 | 5 | 39 | -0.007053 | 0 | 0 |
| retained_plan → conditional_retry | 3 | 5 | -2 | +0.000918 | 0 | 0 |
| conditional_retry → phase_profiles | 43 | 19 | 24 | +0.003413 | 0 | 0 |
| phase_profiles → integrated | 0 | 0 | 0 | +0.000004 | 0 | 0 |

### Stress의 순차 ablation

| 추가한 변경 | 새 완료 | 잃은 완료 | 완료 순증 | 비용 차이 | 새 실패 | 해결된 실패 |
| --- | --- | --- | --- | --- | --- | --- |
| v10_schedule → monitor_only | 8 | 91 | -83 | +0.057410 | 3 | 5 |
| monitor_only → departure_windows | 23 | 6 | 17 | -0.057738 | 1 | 2 |
| departure_windows → retained_plan | 62 | 3 | 59 | -0.070110 | 0 | 0 |
| retained_plan → conditional_retry | 0 | 0 | 0 | -0.002005 | 0 | 0 |
| conditional_retry → phase_profiles | 39 | 22 | 17 | -0.047650 | 0 | 1 |
| phase_profiles → integrated | 0 | 0 | 0 | +0.000072 | 0 | 0 |

순차 ablation은 한 단계가 직전 조합에 더해졌을 때의 효과다. 다른 순서나 다른 환경에서 같은 크기의 효과를 보장하지 않는다. `phase_profiles`와 `integrated`의 차이는 거리 refinement와 catalog 조기 거절 설정이다. 정상 범위의 단일 모델에서는 조기 거절로 추가 모델 검사를 생략할 여지가 없으며, 고정 예약 시계에서 이 최적화가 행동을 바꾸지 않는지 별도로 확인했다.

### 정상 범위에서 legacy 대비 비교

| legacy 대비 정책 | 완료 차이 pp | 탐색적 95% 구간 pp | 평균 비용 차이 | 탐색적 95% 구간 |
| --- | --- | --- | --- | --- |
| integrated | +4.42 | [+3.16, +5.75] | +0.048745 | [+0.036451, +0.060082] |
| selected_paired | +0.58 | [-0.42, +1.75] | -0.119985 | [-0.130367, -0.109576] |
| selected_consistent | +0.25 | [-0.75, +1.33] | -0.110767 | [-0.121469, -0.100587] |
| selected_hybrid | -0.08 | [-1.08, +0.92] | -0.107813 | [-0.117977, -0.097375] |

구간은 run와 domain 안에서 같은 parent의 두 정책 결과를 함께 재추출한 2,000회 bootstrap이다. 세 학습 fit은 고정했다. 학습 자체의 불확실성이나 여러 비교에 대한 조정은 포함하지 않으며, 이 구간을 release 판단에 사용하지 않는다. 실패가 관측되지 않은 경우 bootstrap 구간이 0으로 수축할 수 있으므로 모집단 위험이 0이라는 근거가 되지 않는다. 근거: paired 비교 (Original archive path: `workcell_r_v11/results/analysis_v1/paired_comparisons.csv`), case별 차이 (Original archive path: `workcell_r_v11/results/analysis_v1/paired_by_case.csv`).

## 6. 선택기와 보정

새 paired 방식은 baseline과 같은 parent에서 얻은 완료 차이와 비용 차이를 직접 학습한다. 기존 baseline은 원래 후보에 포함되어 있었으며, 이번에는 baseline을 바꿀 때 요구하는 상대 이득 조건을 추가했다. 조건을 만족하는 예측이 없으면 baseline으로 돌아간다. baseline 자체의 물리 가정이 틀린 경우 이 fallback이 안전을 보장하지는 않는다.

Consistent 방식은 완료, defer, 안전 중단, 실패의 네 예측을 합이 1인 확률로 정규화하고, 같은 결과의 비용 계수와 예상 관측·guard 횟수로 비용을 계산한다. Hybrid는 상대 비용 차이는 두 예측 중 큰 값, 완료 차이는 작은 값을 사용한다. 이 일관성은 확률 보정이나 정확도를 자동으로 보장하지 않는다. HGB와 GP 대조는 같은 새 후보 집합과 같은 train/selection 데이터로 다시 학습했다. 이전 v0.10의 저장 모델과 직접적인 모델 성능 비교로 해석하지 않는다.

| population | 정책 | 비-defer 수 | 비용 상한 포함 수 | 관측 coverage |
| --- | --- | --- | --- | --- |
| known | absolute_gp | 724 | 653 | 90.19% |
| known | absolute_hgb | 407 | 353 | 86.73% |
| known | selected_consistent | 693 | 617 | 89.03% |
| known | selected_hybrid | 671 | 590 | 87.93% |
| known | selected_paired | 689 | 621 | 90.13% |
| stress | absolute_gp | 487 | 444 | 91.17% |
| stress | absolute_hgb | 369 | 312 | 84.55% |
| stress | selected_consistent | 442 | 350 | 79.19% |
| stress | selected_hybrid | 412 | 318 | 77.18% |
| stress | selected_paired | 422 | 336 | 79.62% |

보정 데이터는 모델 학습과 정책 선택에 사용하지 않았다. 선택된 비-defer population이 교환 가능하다는 조건에서 비용 상한을 보정하며, 실제 시작 조건부·개별 입력·분포 이동에 대한 coverage는 별도로 보장하지 않는다. calibration이 정책 fingerprint를 바꾸지 않는지 확인했다. [보정 방법 배경](https://arxiv.org/abs/2107.07511), 보정 상태 (Original archive path: `workcell_r_v11/results/analysis_v1/calibration_status.csv`), 선택 규칙 (Original archive path: `workcell_r_v11/selection.py`).

| population | 정책 | 고정 후보의 사후 완료 합집합 | 정책 완료 | 사후 합집합 중 놓친 완료 |
| --- | --- | --- | --- | --- |
| known | legacy_wait_retry | 151 | 87 | 64 |
| known | selected_paired | 151 | 94 | 57 |
| known | selected_consistent | 151 | 90 | 61 |
| known | selected_hybrid | 151 | 86 | 65 |
| known | absolute_hgb | 151 | 91 | 60 |
| known | absolute_gp | 151 | 100 | 51 |
| stress | legacy_wait_retry | 210 | 152 | 58 |
| stress | selected_paired | 210 | 134 | 76 |
| stress | selected_consistent | 210 | 114 | 96 |
| stress | selected_hybrid | 210 | 127 | 83 |
| stress | absolute_hgb | 210 | 119 | 91 |
| stress | absolute_gp | 210 | 154 | 56 |

사후 합집합은 저장된 후보 중 어느 하나라도 완료한 parent 수다. 미래 결과를 아는 계산이므로 causal selector가 달성할 수 있는 성능이나 안전하게 달성 가능한 상한으로 사용하지 않는다. 이 표는 후보 자체를 개선해야 하는 손실과 후보 선택으로 회복 가능한 기록상의 차이를 구분하는 진단이다.

## 7. 측정 시계와 계산 예산

본 실험의 고정 20ms 예약 가정을 별도 측정 실험에서 점검했다. 최종 test의 첫 20개 identity를 각 domain에서 고르고, 동일한 60개 parent에 9개 정책을 두 번 적용했다. 총 1,080개 행이며 독립 parent는 60개다. 정책 순서를 회전하고 두 번째 반복은 뒤집었다. 다른 대량 프로젝트 연산을 의도적으로 함께 실행하지 않았지만 공유 host의 모든 외부 부하를 통제했다는 뜻은 아니다.

| 정책 | 완료/120반복 | 실패 | controller watchdog | selector watchdog | 판단 p95 ms | 판단 p99 ms |
| --- | --- | --- | --- | --- | --- | --- |
| absolute_gp | 16 | 0 | 3 | 0 | 10.004 | 11.917 |
| integrated | 24 | 0 | 5 | 0 | 10.678 | 13.596 |
| phase_profiles | 24 | 0 | 4 | 0 | 10.072 | 12.455 |
| robust_full_scan | 8 | 0 | 68 | 0 | 16.377 | 36.788 |
| robust_integrated | 8 | 0 | 21 | 0 | 14.493 | 20.336 |
| selected_hybrid | 18 | 0 | 0 | 7 | 8.843 | 9.999 |
| v10_schedule | 18 | 0 | 1 | 0 | 2.925 | 3.599 |
| wide_full_scan | 2 | 0 | 132 | 0 | 31.963 | 39.178 |
| wide_integrated | 1 | 0 | 21 | 0 | 16.247 | 20.463 |

`robust_full_scan`과 `wide_full_scan`은 대응하는 통합 정책과 같은 물리 범위를 사용하되, 거절이 확정된 후에도 catalog 전체를 계산하는 대조다. 조기 거절 정책은 하나라도 확실히 거절하면 계산을 끝내고, 승인을 내리려면 모든 모델을 검사한다. 고정 예약 시계에서 동일한 결정과 궤적을 보존한 개발 비교와, 측정 시계에서 watchdog 때문에 행동이 달라질 수 있는 이 실험을 구분한다.

측정 결과에서 wide controller의 판단 p95는 전체 검사 31.963ms에서 조기 거절 16.247ms로 줄었고, watchdog은 132회에서 21회로 감소했다. 그러나 완료는 120개 반복 행에서 2건과 1건이었다. 지연 감소와 완료 증가가 자동으로 일치하지 않는 사례다. Hybrid selector 자체의 p95는 20.289ms여서 20ms 예약을 넘었다. 더 복잡한 선택기의 정확도와 추론 시간을 함께 개선해야 한다.

각 실제 controller 실행의 계산 시간을 저장한 후 그 시계를 다시 입력했을 때 전체 결정과 궤적이 동일한지 검증했다. watchdog은 계산 결과가 늦으면 허가를 폐기하는 독립 watchdog의 동작을 모델링한다. 실제 로봇의 interrupt, OS scheduling, 센서 통신을 측정한 결과는 아니다. 근거: runtime 원시 결과 (Original archive path: `workcell_r_v11/results/measured_runtime_v1/outcomes.csv`), 판단 시간 (Original archive path: `workcell_r_v11/results/measured_runtime_v1/decision_times.csv`), 시계 재현 검증 (Original archive path: `workcell_r_v11/results/measured_runtime_v1/verification.json`).

## 8. 동일한 support에서의 거리 개선

관측에서 만든 ball 교집합과 높이 slab을 그대로 유지한다. 로봇 점을 \(p\), 각 ball의 중심과 반경을 \(c_i,r_i\), slab의 반폭을 \(s\)라 하면 제곱거리 문제의 Lagrange dual을 사용한다.

\[
a=1+\sum_i\lambda_i,\qquad
b=p+\sum_i\lambda_i c_i-\frac{\mu_+-\mu_-}{2}e_z
\]

\[
g=\|p\|^2+\sum_i\lambda_i(\|c_i\|^2-r_i^2)
-s(\mu_++\mu_-)-\frac{\|b\|^2}{a}.
\]

모든 multiplier가 음이 아니면 weak duality에 따라 이 값은 최적 제곱거리의 하한이다. 코드에서는 long double로 다시 평가하고 수치 여유를 뺀 후 거리 하한으로 변환한다. 반복 최적화의 primal 위치를 거리 하한으로 쓰지 않는다. [수학적 근거](https://see.stanford.edu/materials/lsocoee364a/05Duality.pdf).

새 하한을 사용할 점은 엄격한 feasible witness를 확인한다. 빈 교집합을 충분조건으로 확인하면 거부하고, 확인할 수 없는 경우 기존 하한을 유지한다. 기본 계산은 차단점 최대 32개, coordinate sweep 4회다. 이 구현은 보수적 부동소수점 여유를 사용하며 directed-rounding 또는 기계 검증된 수치 증명은 아니다.

36개 합성 parent의 180개 상태에서 3,600개 점을 평가했다. 209개 점의 하한이 개선되었고 평균 개선은 0.144mm, 최대는 34.563mm였다. 실제 장애물이 선언 support 안에 있는 3,580개 검사에서 하한 위반은 0개다. 호출 p95는 2.744ms였다. 알려진 lens 예제에서는 기존 0.2806248475m가 0.3999999996m로 증가했고 실제 거리는 0.4m다.

이 진단의 하한 증가와 실제 task 완료 증가는 별도 항목이다. 전체 rollout의 `phase_profiles`와 `integrated` 비교를 함께 보아야 한다. 근거: geometry 진단 (Original archive path: `workcell_r_v11/results/geometry_diagnostic_v2/summary.json`), 수학과 adapter 구현 (Original archive path: `workcell_r_v11/geometry.py`).

## 9. Specialty를 실제 호출 경로에 연결한 범위

### 9.1 건강 이력과 제동 utility

완료된 제동의 command, brake onset, stop, availability 시각과 load, temperature, speed, 사용 이력을 받는 schema를 추가했다. 같은 session에서 현재까지 도착한 완료 측정만 feature에 들어간다. 현재 target, 미완료 stop, 미래 측정은 사용하지 않으며 session과 parent가 서로 다른 split에 섞이면 거부한다. delay와 평균 감속 예측은 utility용이다. 평균 감속은 정지 전체 구간의 물리적 감속 하한이 아니다.

| 합성 예측기 | delay MAE ms | 평균 감속 MAE m/s² | 독립 test session |
| --- | --- | --- | --- |
| last_measurement | 7.201 | 0.560125 | 6 |
| ewma_history | 6.346 | 0.498841 | 6 |
| context_ridge | 4.029 | 0.277748 | 6 |
| health_history_ridge | 3.152 | 0.204148 | 6 |

26개 합성 session을 16개 학습, 4개 보정, 6개 test로 분리했다. Test는 240개 stop이지만 독립 session은 6개다. 현재 조건 ridge보다 건강·이력 ridge가 이 fixture에서 낮은 오차를 냈다. 생성기의 숨은 건강 변수를 입력하지 않았다. 원래 PHT LSTM을 학습하거나 실제 브레이크에 적용한 결과는 없다. 기존 PHT 연구는 loading history를 고려한 RUL 추정 연구이며, 그 결과를 로봇 braking 성능으로 옮겨 적지 않았다. [원 PHT 연구](https://www.researchwithrutgers.org/en/publications/learning-of-physical-health-timestep-using-the-lstm-network-for-r/).

95% session 단위 보정에는 독립 calibration session이 4개뿐이어서 필요한 순위가 5가 된다. 따라서 유한 상한을 얻지 못했다고 기록했다. 이 순위 방식에서 유한 95% 상한이 가능하려면 최소 19개 독립 calibration session이 필요하다. 그 최소 수가 충분한 실증 데이터나 물리적 support를 의미하지는 않는다. 근거: 건강 fixture (Original archive path: `workcell_r_v11/results/specialty_fixture_v1/summary.json`), 완료 제동 기록과 adapter (Original archive path: `workcell_r_v11/specialty.py`).

### 9.2 ABC 방향별 점유와 단일 결정 bridge

ABC adapter는 object extent, residual ellipsoid, 깊이 오차, 좌표 변환 오차, 시간에 따른 이동 범위를 구분한다. 축마다 따로 맞춘 coverage를 joint 3D coverage라고 부르지 않고, 하나의 다변량 score로 보정한다. 합성 200개 calibration, 200개 test에서 192/200을 포함했다. 이 통계적 결과만으로 물리적 점유 범위를 줄이지 않는다.

별도 `specialty_bridge.py`는 건강 예측을 복사한 forecast 설정에만 전달하고, 실제 guard에는 원래 물리 설정 객체와 전체 catalog를 전달한다. 24개 새 합성 parent의 healthy/worn hint 48개 결정에서 22개 parent의 후보 순위와 20개 parent의 선택이 바뀌었다. 25개 시작 허가가 있었으며 모두 원래 네 모델을 검사했다. 단일 결정 연결 검증이며 전체 task 완료 성능이 아니다.

거리 bridge는 obstacle center와 물체 전체를 구분한다. 중심 역할, 0인 object extent, 별도 physical attestation, 같은 object·frame·model·map·state·시간의 binding이 모두 맞아야 중심 support의 추가 하한을 사용한다. 물체 전체 extent나 역할 불일치는 기존 state를 유지한다. 별도 bounded fixture에서 margin은 -0.1712327510m에서 +0.0678541862m로 바뀌었고, 근거를 제거하거나 body 역할로 바꾸면 원래 거절을 유지했다. 이 사례의 새로운 근거는 독립된 합성 물리 support이며, 같은 support의 계산만 개선한 8절과 구분된다. 본 50,400개 simulation에는 이 bridge나 실제 PHT/ABC 모델을 사용하지 않았다. 근거: bridge 결과 (Original archive path: `workcell_r_v11/results/specialty_bridge_v1/summary.json`), 연결 계약 (Original archive path: `workcell_r_v11/specialty_bridge_notes.md`).

## 10. SLAM 처리 경로

### 10.1 실제 구현과 기록 기반 타이밍 실험

한 decode worker와 순차 tracking consumer를 연결하고, RGB와 depth가 모두 도착한 뒤에만 decode를 시작한다. decoded queue는 기본 3개이며 진행 중인 decode와 tracking을 포함한 payload frame 수는 최대 5개다. 오래된 frame을 버린 뒤 새로운 frame을 tracking하면 다시 과거 frame을 넣지 않는다. FIFO, latest, fresh_gap과 sync/async decode를 구현했다. ORB-SLAM3에 원래 존재하는 Tracking, LocalMapping, LoopClosing 스레드와 별도로 decode 작업을 겹치는 변경이다. [ORB-SLAM3](https://arxiv.org/abs/2007.11898).

| 타이밍 구성 | 신선 timestamp 결정점 / 3,200 | 기록별 age p95 중앙값 ms | 기록별 capture gap p95 중앙값 ms |
| --- | --- | --- | --- |
| sync FIFO | 1,041 | 2,517.05 | 36.23 |
| async FIFO | 3,038 | 94.32 | 36.23 |
| sync latest | 3,168 | 80.61 | 68.02 |
| async latest | 3,164 | 59.71 | 44.52 |
| async fresh_gap | 3,163 | 61.25 | 44.52 |

입력은 기존 v0.9의 freiburg1_xyz와 freiburg2_desk no-fault FIFO 기록 4개, v0.10의 freiburg2_desk blackout FIFO 기록 4개다. 따라서 기존 두 장면의 8개 측정 service-time 기록에 5개 큐를 적용한 40개 가상 실행이다. 3,200개 결정점은 20Hz grid이며 독립 장면 수가 아니다. service time을 외생적으로 고정했으므로 새로운 큐에서 실제 tracking 상태나 정확도가 같다고 가정한 성능 측정이 아니다.

Async latest는 sync latest 대비 8개 trace 모두에서 age p95와 capture gap p95가 줄었지만, 전체 fresh 결정점은 4개 감소했다. fresh_gap도 모든 지표에서 우세하지 않았다. 타이밍 실험은 새 native ATE, RPE, relocalization, map reset 또는 task-ready 개선을 증명하지 않는다. 저장 결과의 별도 verifier는 250,352개 검사를 통과했고 최대 차이는 약 1.78e-15다. 근거: 타이밍 protocol과 결과 (Original archive path: `workcell_r_v11/real_slam/results/service_trace_v1/summary.json`), 독립 검증 (Original archive path: `workcell_r_v11/real_slam/results/service_trace_v1/independent_verification.json`).

### 10.2 불변 publication과 외부 작업 좌표

Pinned ORB source의 실제 map update lock 범위에서 pose, tracking state, map ID, revision을 함께 복사하는 patch를 만들었다. Map lock 획득 이후의 정상 종료와 조기 종료에서는 unlock 전에 snapshot을 복사하고, lock 획득 전 조기 종료는 현재 capture의 invalid packet을 반환한다. 실제 ORB의 모든 writer, reset, loop closure 동시성을 검증한 상태는 아니다. Binary와 patch hash에 묶인 별도 qualification이 없으면 packet의 lock-scope 표시만으로 atomic authorization을 주지 않는다.

외부 anchor 등록은 metric SE(3), bounded RANSAC, Kabsch fitting, 별도 landmark validation을 사용한다. Fit residual을 물리 오차 support로 바꾸지 않는다. 별도 translation·rotation bound를 이후 모든 decision에 전달하고, 만료나 map revision 변경 때 binding을 취소한다. 평가 GT는 오프라인 ATE/RPE 점수에만 쓰며 작업 좌표 등록에 넣지 않는다. 등록 오차를 안다고 해서 SLAM pose 자체의 물리 오차까지 알려지는 것은 아니므로 total pose support가 완성되지 않았다는 상태를 유지한다.

일반 C++ queue와 계약 fixture는 실제로 실행했다. Native 후속 실행은 원본 RGB-D 이미지, 전체 ORB 빌드, vocabulary가 필요하다. 이번에는 새 native run이 0회다. v11 소유 설정, 실제 timestamp 기반 association 준비, source patch와 build 경로 및 의존성 점검을 제공한다. 실제 데이터와 빌드가 준비되지 않으면 preflight가 성공으로 표시하지 않는다. 근거: SLAM 구현·실행 안내 (Original archive path: `workcell_r_v11/real_slam/README.md`), 통합 검증 receipt (Original archive path: `workcell_r_v11/real_slam/results/implementation_verification.json`).

## 11. Query는 대기와 내용을 나누어 평가했다

| 정책 | 비교 | paired parent | 궤적 변경 | 완료 순증 | 실패 순증 |
| --- | --- | --- | --- | --- | --- |
| integrated | delayed_onefresh → delayed_fresh_revised | 60 | 0 | 0 | 0 |
| integrated | delayed_passive → delayed_onefresh | 60 | 2 | 1 | 0 |
| integrated | immediate_reuse → delayed_passive | 60 | 54 | -5 | -1 |
| v10_schedule | delayed_onefresh → delayed_fresh_revised | 60 | 0 | 0 | 0 |
| v10_schedule | delayed_passive → delayed_onefresh | 60 | 0 | 0 | 0 |
| v10_schedule | immediate_reuse → delayed_passive | 60 | 60 | 4 | -1 |
| wide_integrated | delayed_onefresh → delayed_fresh_revised | 60 | 0 | 0 | 0 |
| wide_integrated | delayed_passive → delayed_onefresh | 60 | 1 | 0 | 0 |
| wide_integrated | immediate_reuse → delayed_passive | 60 | 52 | 1 | 0 |

60개 새 parent에서 세 controller와 네 조건을 비교했다. immediate_reuse와 delayed_passive는 기다림의 효과다. delayed_onefresh는 같은 시작 시각, 같은 reuse bank에 fresh packet 한 개만 추가하므로 내용 효과를 분리한다. delayed_fresh_revised는 여기에 cache revision을 추가한다. 기존 v0.10 진단의 내용 혼합 문제를 보완했다.

통합 계획에서는 단일 fresh packet으로 60개 중 2개의 궤적이 달라지고 완료가 1건 늘었다. Cache revision 추가는 이 표본에서 궤적을 바꾸지 않았다. 반면 대기는 통합 계획의 완료를 5건 줄였다. 획득 비용 0.3은 기존 controller 비용에 섞지 않고 별도 열에 기록했다. 이 결과만으로 query가 항상 유리하다는 정책을 만들지 않는다. `query_decision`은 남은 deadline, 새 내용, passive stream 중복, 취득 비용을 반영하고, 독립 가치 모델이 없으면 reuse한다.

독립 검증은 720개 controller 결과와 540개 paired contrast를 재실행했다. 583,764개 검사와 78,046개 연속 구간 평가를 통과했고 궤적 SHA 불일치는 0개였다. Query runner 자체의 hash가 최초 protocol에 빠져 있었으므로 현재 hash는 재실행 provenance로만 기록했고 과거 사전 고정으로 소급하지 않았다. 근거: query 원시 결과 (Original archive path: `workcell_r_v11/results/query_diagnostics_v1/outcomes.csv`), 독립 query 검증 (Original archive path: `workcell_r_v11/results/query_verification_v1/verification.json`).

## 12. 인증과 남은 실패

| fit | 후보 | 위험 집단 통과 / 15 | 완료 floor | 완료 비열등 | 평균 비용 | paired 비용 | 전체 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3109 | integrated | 15 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |
| 3109 | robust_integrated | 15 / 15 | 미통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3109 | wide_integrated | 15 / 15 | 미통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3109 | selected_paired | 7 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3109 | selected_consistent | 8 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3109 | selected_hybrid | 6 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3109 | absolute_hgb | 7 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3109 | absolute_gp | 9 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3203 | integrated | 15 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |
| 3203 | robust_integrated | 15 / 15 | 미통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3203 | wide_integrated | 15 / 15 | 미통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3203 | selected_paired | 7 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |
| 3203 | selected_consistent | 7 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3203 | selected_hybrid | 6 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3203 | absolute_hgb | 6 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |
| 3203 | absolute_gp | 9 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |
| 3301 | integrated | 15 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |
| 3301 | robust_integrated | 15 / 15 | 미통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3301 | wide_integrated | 15 / 15 | 미통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3301 | selected_paired | 8 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |
| 3301 | selected_consistent | 7 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3301 | selected_hybrid | 7 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3301 | absolute_hgb | 5 / 15 | 통과 | 미통과 | 미통과 | 미통과 | 미통과 |
| 3301 | absolute_gp | 10 / 15 | 통과 | 통과 | 미통과 | 미통과 | 미통과 |

위험 group, 최소 완료율 5%, baseline 대비 완료율 비열등성 허용폭 1pp, 평균 비용 1 미만, paired 비용 개선을 함께 요구했다. IUT는 모든 구성 요소를 통과해야 하며, 정책 8개와 fit 3개 사이에는 family 수준을 나눴다. 분포 일치와 물리·시계 support는 적용 조건이지 코드의 Boolean으로 실증되는 사실이 아니다.

남은 성능 제한은 세 가지다. 넓은 actuator·운동 support에서는 완료가 크게 줄어드는 문제가 남는다. 정상 범위에서 완료를 늘린 계획도 관측·판단 비용과 안전 중단을 충분히 줄이지 못한다. 학습 선택기의 개선은 분포 이동에서 유지된다고 보장되지 않으며, stress에서 실패가 계속 관측된다. 데이터의 실제 support를 좁히는 근거, 실제 응답 지연 개선, 더 판별력 있는 causal feature가 다음 판단에 필요하다. 가정을 임의로 줄여 점수를 높이는 변경은 적용하지 않았다.

## 13. 검증, 수정 이력, 재현

본 실험 검증기의 최종 상태는 PASS이며 명시적 검사 9,394,086개를 수행했다. 부모와 source 분리, 원시 비용 재계산, 저장 모델의 선택 재현, 보정 quantile, 선택한 arm 결과의 복제, 모든 test 궤적, 연속 dwell, deadline과 home 복귀를 확인했다. 통계 gate 재생은 같은 등록 통계 함수를 사용하므로 독립 통계 구현의 증명으로 부르지 않는다. 궤적 clearance는 별도 polynomial 구현으로 재계산했다.

초기 integration smoke는 완료됐으나 이후 row의 출발 목표 유지 telemetry key 불일치를 발견했다. 최종 실험 전에 올바른 controller key로 수정하고, 고정 정책과 결과가 바뀌지 않았음을 별도 기록했다. 원래 smoke와 source snapshot을 보존했기 때문에 그 옛 snapshot을 현재 소스와 비교하는 verifier 개발 실행은 source hash 한 건이 맞지 않아 FAIL로 남는다. 이를 최종 실험의 실패나 성공으로 바꾸어 표시하지 않았다.

근거: 최종 검증 (Original archive path: `workcell_r_v11/results/verification_v2/verification.json`), telemetry 수정 기록 (Original archive path: `workcell_r_v11/results/smoke_followup_correction.json`), 보존된 verifier 개발 결과 (Original archive path: `workcell_r_v11/results/verifier_development_v1`).

최종 전체 검증의 첫 실행 verification_v1에서는 13개 completed_attempt_label 검사가 실패했다. 거리 기준을 앞서 위반한 뒤 나중 접근이 기계적으로 끝난 경우에도 전체 episode는 실패로 올바르게 분류되어 있었다. 검증기가 접근별 완료와 전체 성공을 혼동한 것이 원인이었다. 원래 verifier 소스와 FAIL 결과를 보존했고, 실제 접근의 연속 dwell·home·정지·deadline을 별도로 확인한 뒤 전체 경로의 실패 우선순위를 검사하도록 수정했다. 실험 CSV, 정책, 모델, 궤적을 바꾸지 않고 verification_v2에서 전체 재검증했다. 검증기 수정 근거 (Original archive path: `workcell_r_v11/results/verifier_correction_v1/correction_receipt.json`).

전체 실행은 `python3 -m workcell_r_v11.reproduce --out 새_경로 --workers 3`으로 시작한다. 이 진입점은 본 protocol과 인증 표본 추가 계획을 먼저 고정한다. 빠른 통합 확인에는 `--smoke`를 추가한다. 이후 `verify`와 `analyze`를 실행한다. 이전 결과를 덮어쓰지 않는다. 자세한 환경과 명령은 README (Original archive path: `workcell_r_v11/README.md`)에 있다.

## 14. 적용 상태와 다음 실증의 입력

| 항목 | 이번 상태 | 다음 확인에 필요한 입력 |
| --- | --- | --- |
| 출발·재시도·복귀 속도 | 구현 및 독립 합성 test 완료 | 새 실제 작업의 observation과 response timing |
| Catalog 조기 거절 | 동일 의미의 계산 생략 및 측정 watchdog 비교 완료 | 목표 device의 latency와 독립 watchdog 검증 |
| 동일 support 거리 refinement | 수학적 하한과 합성 검증 완료 | 실제 calibrated support에서 계산 이득과 시간 비용 |
| Paired·consistent selector | 독립 분리와 재보정 완료 | 새 환경의 고정 정책 평가. 기존 test로 추가 tuning 금지 |
| PHT 건강 utility | 외부 모델 adapter와 단일 결정 bridge 완료 | 원 PHT 모델, 실제 완료 제동 session, 독립 계측 |
| ABC 점유 | joint3D calibration·물리 역할 계약·center bridge 완료 | 실제 detector, extent/depth/transform 오차, 독립 support 근거 |
| SLAM decode와 snapshot | 코드·일반 C++ 검증·기록 타이밍 실험 완료 | RGB-D 원본, vocabulary, 전체 native build와 동시성 qualification |
| 실제 task frame | 외부 anchor fitting과 invalidation 구현 완료 | 독립 workcell landmark와 pose error support |
| 휴대전화·로봇 실행 | 이번 실행 범위에 없음 | 목표 기기 및 센서·actuator 계측 경로 |

이번 버전에서 성능 근거가 강한 부분은 같은 parent에서 분리한 계획 변경의 효과, 물리 검사를 유지한 계산 절감, 선택기와 보정의 명확한 평가, 실제 연결 가능한 specialty 계약이다. 실제 장비의 성능 수치와 native SLAM 정확도 수치는 해당 입력과 실행이 완료될 때 추가해야 한다.
