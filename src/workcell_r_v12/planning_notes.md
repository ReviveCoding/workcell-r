# Workcell-R v0.11 planning implementation

## 변경 범위

v0.10 코드와 결과는 수정하지 않았다. v0.11의 기본 설정은 새 계획 기능을 모두 끈 상태다. 이렇게 하면 기존 정책의 결정과 궤적을 대조할 수 있다. 실제 동작 승인은 기존 연속 시간 guard가 담당하고, 새 예측은 계획의 순위만 바꾼다.

| 설정 | 기본값 | 의미 |
|---|---:|---|
| enable_monitor_utility | false | 미래 네 단계에서 예상되는 monitor 여유를 utility에 포함 |
| enable_departure_windows | false | 현재 관측의 평균 운동으로 후보 출발 구간을 계산 |
| retain_departure_plan | false | 절대 출발 시각을 유지하고 의미 있는 utility 개선 때 교체 |
| conditional_retry | false | 새 관측과 개선된 기회가 함께 있을 때 재접근 허용 |
| phase_speed_profiles | empty | 하강과 복귀의 서로 다른 속도 상한 후보 |
| geometry_tightening | false | 같은 물리 support의 거리 하한을 더 정확하게 계산 |
| monitor_deficit_weight | 4.0 | 예상 monitor 여유 부족의 utility 비용 |
| departure_grid_s | 0.1 | 출발 구간 탐색의 시간 간격 상한 |
| plan_switch_improvement | 0.03 | 절대 출발 목표를 바꿀 utility 개선량 |
| retry_min_margin_improvement | 0.015 | 재접근 기회에 필요한 예측 여유 증가량 |
| max_schedule_candidates | 12 | 순위 계산 후 실제 guard로 검사할 후보 수 상한 |
| early_reject_catalog | false | 하나의 actuator model이 거절되면 나머지 거절 확인 계산을 생략 |

`max_schedule_candidates`는 실제 guard 검사 수를 제한한다. 모든 후보의 예측 순위를 계산하는 작업까지 제한하는 시간 보장은 아니다. 실제 decision 시간과 watchdog을 별도로 측정해야 한다.

## 미래 monitor 예측

하강 중간, 작업 위치 도착, dwell 중간, dwell 종료의 네 시점을 평가한다. 각 시점에서 선언된 모든 지연·감속 조합의 후퇴 경로를 고려한다. 명령 반영 전, 하강 제동, 상승 가속, 순항, 감속의 중요한 시각을 벡터 계산으로 샘플링한다.

예측 관측은 현재 도착한 packet의 age와 오차 반경, 관측에서 계산된 velocity radius를 보존하며, 중심만 현재 평균 속도 예측을 따라 이동시킨다. 실제 미래 packet의 위치, 도착 여부, 오류 또는 ground truth를 읽지 않는다. 이 가정은 향후 비슷한 품질의 관측이 들어온다는 효용 예측이며 실제 미래 관측을 보장하지 않는다.

샘플 간 충돌을 완전히 검사한 값이 아니므로 예측 monitor margin은 안전 하한이 아니다. 상승 속도가 커서 제동 후 home을 넘을 수 있는 예측이나 horizon 밖의 예상 후퇴에는 보수적인 utility 패널티를 준다. 실제 guard는 기존의 전체 연속 후퇴 검사로 그대로 판단한다.

벡터 계산의 경로 높이는 3개 속도 profile과 4개 actuator model의 1,023개 유효 샘플에서 실제 `retreat_robot`와 비교했다. 최대 차이는 8.88e-16 m였다. 이 검사는 샘플 위치 계산의 일치성을 확인하며, 미래 관측 모형의 정확성이나 연속 안전 인증을 확인한 결과는 아니다.

## 출발 구간과 유지

현재 평균 운동 예측으로 접근 후반 및 전체 dwell 노출 구간의 clearance를 계산한다. 예측이 양호한 시간 구간의 시작, 중간, 끝과 가장 늦은 완료 가능 시각을 후보에 넣는다. 양호한 구간이 없을 때도 가장 좋은 예측 시각을 후보로 유지한다. 이 구간은 물리적인 safe interval이 아니며 SIPP의 완전성·최적성 보장을 주장하지 않는다.

선택된 목표는 `release_at`이라는 절대 시각으로 저장된다. 다음 검사가 목표 시각에서 계산 예산을 뺀 시각에 일어나도록 대기를 짧게 조정할 수 있다. 따라서 반복적으로 상대 대기를 새로 더하며 출발이 밀리는 현상을 줄인다. 현재 도착한 증거로 다시 계산한 utility가 설정된 차이보다 좋아지면 다른 목표로 바꾼다.

유효하지 않은 실제 상태나 실제 guard 거절은 유지된 목표를 즉시 취소한다. Hysteresis가 안전 승인 철회를 지연시키지 않는다. 측정된 계산 시간이 예약 예산을 넘는 경우 실제 경과 시간을 부과하고 watchdog 규칙을 유지한다.

## 조건부 재시도

이전 접근 시작 때의 예측 거리/monitor 여유 중 작은 값을 기회 점수로 저장한다. 접근이 중단되면 중단 시점에 사용한 최신 capture 시각도 저장한다. 재접근 후보는 중단 이후의 새 capture가 도착했고, 새 기회 점수가 이전 시작 점수보다 최소 설정량만큼 좋아졌을 때 검토한다.

단지 시간이 남았다는 이유만으로 즉시 같은 접근을 반복하지 않는다. 다만 재탐색 중 home에서 새 관측을 기다리는 비용은 남는다. 조건부 재시도는 그 자체로 완료율이나 비용을 항상 개선한다고 보장하지 않는다. 재접근이 승인되면 전체 dwell을 처음부터 수행한다.

## 단계별 속도

기존 동일 속도 후보에 `(descent_speed, return_speed)` 후보를 추가한다. 동일한 home 높이, 작업 위치, dwell, deadline, nominal acceleration을 유지한다. 복귀 속도도 기존 backup speed capability를 넘을 수 없다. 예를 들어 `(0.8, 1.2)`는 하강 0.8 m/s, 복귀 1.2 m/s다.

높이나 dwell을 낮춰 과제를 쉽게 만들지 않았다. 가속·감속과 완전한 home 복귀 시간이 task 종료 시각에 포함된다. 실제 후퇴 정책과 actuator catalog는 별도이며 변경되지 않는다.

## 계측

결과에 state 구축, schedule 예측, 실제 guard의 누적 CPU 시간을 구분해 기록한다. 유지된 출발 결정 횟수, 출발 목표 교체 횟수, 조건부 재시도 후보 거절 횟수도 기록한다. 이 합계는 전체 시간의 모든 항을 포괄하는 profiler가 아니므로 전체 decision 시간은 기존 `compute_times_s`를 사용한다.

`early_reject_catalog`를 켜면 하나의 actuator model에서 clearance 조건이 깨진 순간 거절할 수 있다. 승인에는 여전히 모든 model의 통과가 필요하다. 일부 model만 검사한 거절에는 `exhaustive=false`, 검사한 수와 전체 수, `lower_margin_scope=decisive_checked_model_not_catalog_minimum`을 기록한다. 이때 기록된 margin은 전체 catalog의 최소값이라고 해석하면 안 된다. 예약 계산 모형에서 이 최적화는 승인 여부와 실제 경로를 바꾸지 않는다.

## 개발 검증

`python3 -m unittest workcell_r_v11.tests.test_planning -v`의 9개 test가 통과했다.

1. 새 기능을 모두 끈 상태에서 3개 domain, 3개 seed의 v0.10 결정·궤적이 동일했다.
2. 아직 도착하지 않은 packet의 위치를 크게 바꾸어도 현재 계획 순위가 바뀌지 않았다.
3. 서로 다른 하강·복귀 속도에서 전체 dwell, 가속 상한, 각 단계 속도 상한, home 복귀를 확인했다.
4. 검사 시각이 바뀌어도 유지된 목표가 같은 절대 시각으로 남았다.
5. 재시도는 새 관측과 점수 개선을 모두 요구했다.
6. 실제 관측이 invalid면 예측 기능을 켜도 출발하지 않았다.
7. 예측 호출은 실제 packet의 위치나 timestamp를 수정하지 않았다.
8. 벡터 후퇴 샘플과 실제 경로 계산을 1,000개 이상 샘플에서 대조했다.
9. 3개 domain, 3개 seed에서 catalog 조기 거절의 켜짐/꺼짐을 비교해 결정과 궤적이 동일했고, 모든 승인에서 전체 4개 model을 검사했음을 확인했다.

## 사전 개발 실험

`results/planning_development_v1`은 최종 검증과 분리한 개발 실험이다. 3개 domain마다 seed 9300~9319를 사용하여 60개 parent에 6개 정책을 적용했다. 전체 360개 rollout이 약 17.7초에 끝났다. 원래 정책과 같은 20 ms 예약 계산 모형을 사용했고 실제 CPU 시간은 따로 기록했다.

이 개발 실험 이후에는 catalog 조기 거절을 추가하고, monitor utility 단독 대조에서 대기 종료 조건까지 바뀌지 않도록 기존 조건을 보존했다. 초기 개발 소스는 `planning_development_v1/source_snapshot`에 당시 protocol의 해시와 일치하도록 보존했다. 아래 개발 수치는 그 초기 소스의 결과이며 수정된 최종 평가 결과를 대신하지 않는다.

| 정책 누적 기능 | Known 완료 / 40 | Stress 완료 / 20 | Known 실제 재접근 | Stress 실제 재접근 |
|---|---:|---:|---:|---:|
| 기존 schedule | 0 | 7 | 40 | 18 |
| 미래 monitor utility | 0 | 5 | 32 | 12 |
| 출발 구간 | 0 | 5 | 27 | 10 |
| 절대 출발 유지 | 1 | 6 | 27 | 10 |
| 조건부 재시도 | 2 | 6 | 11 | 6 |
| 단계별 속도 | 3 | 8 | 9 | 10 |

이 개발 표본에서는 실패가 관측되지 않았지만 표본이 작고 stress에서는 실제 actuator가 단일 선언 모델 밖에 있으므로 안전 보장의 증거로 사용하지 않는다. Monitor utility만 추가한 정책은 비용과 완료에서 일부 나빠졌다. 따라서 개별 기능의 성능 개선을 이미 입증한 것으로 해석하지 않는다.

단계별 속도 정책의 episode별 최대 decision 시간에 대한 p95는 nominal 약 17.0 ms, joint_shift 약 18.0 ms였다. 일부 판단은 20 ms를 넘었으며, 이 개발 실험의 결과는 실제 watchdog을 집행한 결과가 아니다. 별도 measured-runtime 평가가 필요하다.

## Catalog 조기 거절의 별도 개발 비교

`results/planning_early_reject_v1`에서는 6개 nominal parent를 각각 catalog 범위와 넓은 범위로 평가하여 12개 paired configuration 비교를 만들었다. 따라서 독립 parent 수는 12가 아닌 6이다. 실행 순서는 parent마다 반대로 바꾸었다. 각 쌍은 고정 예약 계산 모형에서 결과, 결정 횟수, 시작·중단 시각 및 전체 경로 배열이 모두 같았다.

조기 거절을 켰을 때 전체 decision 계산 시간 비율의 paired median은 0.7954, 실제 guard 계산 시간 비율의 paired median은 0.5863이었다. 기록된 20 ms 초과 decision은 12회에서 0회로 줄었고, 가장 오래 걸린 decision은 61.93 ms에서 18.67 ms로 줄었다. 이 수치는 작은 동일 환경 개발 비교의 측정값이며 CPU 부하와 입력이 바뀔 때의 최악 실행 시간 보장이 아니다. 고정 예약 시계로 물리 결과를 비교한 실험이므로 실제 watchdog을 실행한 물리 결과도 아니다.

## 관련 연구와 적용 범위

안전 감독기와 성능 계획기를 구분하는 설계의 참고자료는 Wabersich and Zeilinger의 predictive safety filter 연구다: https://arxiv.org/abs/1812.05506

출발 가능한 시간 구간과 가속 제약을 함께 고려하는 연구의 참고자료는 Kinodynamic SIPP다: https://arxiv.org/abs/2302.00776

본 구현은 위 논문의 알고리즘 또는 증명을 재현했다고 주장하지 않는다. 구현 사실과 수치의 직접 근거는 이 버전의 소스, 단위 검증, `planning_development_v1` 원시 결과다.
