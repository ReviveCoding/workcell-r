# Workcell-R v0.11 결과 분석 사용법

`analyze.py`는 완료된 결과를 읽고 통계와 표를 만드는 독립 분석 코드다. Controller, selector, protocol 또는 모델을 수정하거나 다시 학습하지 않는다. 숫자 실험의 source freeze에 포함되지 않으며, 분석에 사용한 입력 파일과 자신의 SHA256을 결과의 `sources.json`에 기록한다.

## 실행

```bash
python3 -m workcell_r_v11.analyze \
  --main workcell_r_v11/results/locked_v11 \
  --extension workcell_r_v11/results/certification_extension_v1 \
  --runtime workcell_r_v11/results/measured_runtime_v1 \
  --query workcell_r_v11/results/query_diagnostics_v1 \
  --out workcell_r_v11/results/analysis_v1
```

Extension, runtime, query 인자는 생략할 수 있다. 이미 내용이 있는 출력 경로는 덮어쓰지 않는다. 아직 완료되지 않은 입력은 거절한다. 보존된 smoke 결과도 읽을 수 있으며 현재 controller의 source hash를 다시 요구하지 않는다.

## 원자료와 산출 표

| 분석 | 직접 근거 | 주요 산출물 |
|---|---|---|
| 정책별 완료·실패·비용·재접근 | main/test_outcomes.csv, main/protocol.json, main/completion.json | pooled_policy_metrics.csv, domain_policy_metrics.csv, case_policy_metrics.csv, domain_case_policy_metrics.csv, run_policy_metrics.csv |
| 누적 ablation과 선택기 비교 | 같은 parent의 정책별 원시 행 | paired_comparisons.csv, paired_by_domain.csv, paired_by_case.csv, paired_by_run.csv |
| 고정 후보군의 사후 완료 합집합 | protocol의 core_arms와 같은 test 행 | fixed_core_headroom.csv |
| 선택된 비용 보정과 coverage | main/run_ID/calibration.json, model_freeze.json, test_DOMAIN_coverage.json | calibration_status.csv, coverage_per_run_domain.csv, coverage_pooled.csv |
| 독립 selection 선택 | main/run_ID/selection_freeze.json | selection_choices.csv |
| 연구 release 조건 | 초기 certificate.json, extension/run_ID/combined_certificate.json 및 각각의 certification.csv | certificate_policy_gates.csv, certificate_group_gates.csv |
| 실제 계산 시간과 반복 변동 | runtime/outcomes.csv, decision_times.csv, protocol.json, verification.json | runtime_policy.csv, runtime_domain.csv, runtime_repeat.csv, runtime_variability.csv |
| 대기·fresh packet·cache revision | query/outcomes.csv, paired_contrasts.csv, protocol.json, verification.json | query_paired_rows.csv, query_contrasts.csv, query_contrasts_by_domain.csv |

`analysis.json`에는 모든 표와 해석 범위를 함께 보존한다. 실제 경로는 CLI 인자가 결정하며 `sources.json`이 이번 실행의 정확한 입력 경로와 해시를 제공한다.

## 비교와 불확실성

기본 비교는 protocol의 ablation chain, integrated 대 legacy 및 v10 schedule, actuator catalog와 넓은 support의 단계적 비교, 세 paired selector 대 legacy·absolute HGB·absolute GP다. 후보에서 기준을 뺀 차이를 기록한다. 완료 차이는 양수가 개선이며, 실패 차이는 양수가 악화이고, 비용 차이는 음수가 감소다.

부모 단위로 두 정책을 정확히 연결하고 완료를 새로 얻은 수와 잃은 수, 실패가 새로 생긴 수와 사라진 수를 따로 계산한다. 비용은 completed 0, deferred 1, safe_abort 1.1, failed 20에 관측 참조 0.005와 controller 판단 0.001을 더하는 기존 정의를 재계산해 검증한다.

기본 bootstrap은 2,000회다. 각 run × domain에서 같은 수의 부모를 복원 추출하며 두 정책의 결과를 함께 이동시킨다. 2.5%와 97.5% 분위수를 탐색적 구간으로 제시한다. 저장된 세 학습 결과를 고정한 조건부 비교이므로 재학습 불확실성을 포함하지 않고, 여러 비교에 대한 multiplicity 보정도 하지 않는다. 이 구간으로 release를 승인하지 않는다. 관측 실패가 모두 0이면 bootstrap 실패율 구간이 0으로 퇴화할 수 있으므로 이를 모집단 위험의 상한으로 해석하지 않는다.

고정 core 후보의 완료 합집합은 사후 관측 가능한 범위다. 어떤 후보를 미리 알 수 있는 causal selector나 실제 안전하게 달성 가능한 성능을 의미하지 않는다. 여러 fit의 pooled 표도 하나의 학습 모델에 대한 인증 결과가 아니다.

## Coverage와 인증

Coverage는 실제 non-defer 선택 수를 분모로 합산한다. Non-defer는 physical start와 다르다. Calibration이 수치로 유한한 것과 실질적인 finite-sample 보정을 제공하는 것은 다르므로 `numeric_finite_quantile`과 `nonvacuous_finite`를 구분한다. Calibration의 fingerprint가 저장된 모델과 같고 정책을 바꾸지 않았는지 확인한다.

초기 800-parent 인증은 진단용이다. 사전 등록된 extension의 1,600-parent 합산 결과만 release endpoint에 반영한다. Extension이 없으면 초기 인증이 통과했더라도 release 통과로 표시하지 않는다. 부모 수, subgroup별 실행·실패 수를 원시 certification 행과 대조한다. 실제 로봇 안전 인증을 의미하지 않는다.

## Runtime과 query

Runtime은 같은 main test 부모를 다시 실행한 측정이다. 반복 행은 독립 표본으로 늘려 세지 않는다. 독립 부모 수, 반복 정책 행 수, controller decision 수를 구분하고 p50/p95/p99를 실제 decision 시간에서 계산한다. 이 분위수는 부모와 반복 내 상관관계를 가진 계산 시간의 기술 통계다.

Query는 다음 세 차이를 따로 분석한다.

1. delayed_passive 대 immediate_reuse: 대기 효과.
2. delayed_onefresh 대 delayed_passive: 같은 대기에서 새 packet 하나의 내용 효과.
3. delayed_fresh_revised 대 delayed_onefresh: 같은 fresh packet과 대기에서 cache revision의 추가 효과.

기존 controller loss와 query 획득 비용 0.3을 별도 열로 유지한다. 같은 부모의 네 조건과 여러 arm을 독립 부모로 중복 계산하지 않는다. 이 분석은 adaptive query 정책을 학습하거나 검증한 결과가 아니다.

## 분석 자체의 점검

보존된 smoke 결과 408개 정책 행, 24개 test 부모를 대상으로 실행했다. 17개 정책, known/stress 각각의 19개 paired comparison, domain/case/run 표, coverage 및 초기 진단 인증을 생성했다. 비용 재계산의 최대 차이는 3.55e-15였다.

별도의 일시적인 synthetic schema fixture로 runtime 반복 분모와 query의 세 대비, 추가 획득 비용, duplicate 또는 missing pair의 거절을 확인했다. 이 fixture는 분석 코드의 입력 처리를 검사하기 위한 것이며 실험 성능 증거가 아니다. 최종 결과를 읽어 정책을 변경하지 않는다.
