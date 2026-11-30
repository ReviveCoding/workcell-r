# Workcell-R v0.12 개발 설계

작성일: 2026-11-27. 기준: v0.11 동결 결과 및 후속 상세 분석.

문서 상태: 구현을 위한 설계 제안. v0.12 구현, 학습, 정책 rollout, native SLAM 실행 또는 실장비 성능 결과가 아니다. 아래 목표와 표본 수는 후속 실행 전에 고정할 요구사항이며 달성 수치가 아니다. 기존 v0.11 코드·모델·결과는 보존한다.

## 1. 이번 버전의 목표와 핵심 결정

v0.12의 목표는 침입 가능성을 처음부터 포함한 물리 조건 아래에서, 실제로 완료 가능한 작업을 골라 실행하고, 불필요한 시작·재탐색·추가 관측 비용을 줄이는 것이다. 이를 실제 SLAM 입력, 시간 계약, PHT·ABC 연결까지 확장하되 각 단계에 필요한 증거를 분리한다.

우선 해결할 문제는 선택 모델의 복잡도가 아니다. v0.11의 넓은 물리 범위 정책은 known 1,200개 parent에서 완료 0개였다. 같은 정책 후보를 더 잘 선택하는 것만으로 완료 기회를 만들 수 없다. 따라서 안전하게 완료할 후보를 확보하는 feasibility 단계를 학습보다 앞에 둔다. 확보하지 못하면 그 이유를 결과로 남기며, 물리 범위를 줄이거나 작업 조건을 몰래 완화하지 않는다. [E01]

| 결정 | v0.12 설계 | 선택 이유 |
|---|---|---|
| 물리 판단 | 모든 정책이 같은 global envelope와 supervisor 사용 | 기존 실패의 전제 위반을 utility 모델로 가릴 수 없음 |
| 유용한 기존 동작 | phase별 속도, departure 유지, 조건부 retry, catalog 조기 거절 보존 | 기존 변화 중 효과 또는 비용 감소 근거가 있음 |
| 첫 개발 과제 | 같은 deadline·full dwell·home·actuation 조건에서 후보 확대 | wide의 0완료 병목을 먼저 해결해야 함 |
| 학습 비교 | F1 absolute HGB와 F2 factorized opportunity/VOI 두 계열 | 복잡한 모델이 단순 모델보다 이득을 주는지 직접 확인 |
| 관측 종료 | 보호 home에서 선택적 탐색만 종료 | 필수 감시·heartbeat·안전 비용은 계속 존재 |
| Geometry | 빠른 기본 하한이 불확실한 경우에만 제한적으로 강화 | v0.11 전체 task 완료에는 추가 효과가 없었음 |
| Query | 충분한 사전 자료가 있을 때만 조건부 허용 | v0.11에서는 관측 한 번의 추가 이익보다 proxy 비용이 컸음 |
| SLAM | 기존 wrapper와 설정을 이용한 실제 ORB 실행부터 | timing counterfactual을 실제 tracking 효과로 바꿔 확인해야 함 |
| Specialty | PHT는 utility hint, ABC는 역할·근거가 맞는 support 연결 | 합성 fixture를 실제 모델·물리 보장으로 승격하지 않음 |
| 휴대전화 | Android와 iPhone 모두 동일 capture 계약을 구현 | 공개 SLAM benchmark가 OS 선택을 강제하지 않음 |

## 2. v0.11의 어떤 결과가 설계를 결정했는가

### 2.1 효과와 병목

| 관찰된 결과 | 해석 | v0.12 대응 |
|---|---|---|
| known 완료: v10_schedule 61/1,200 → integrated 140/1,200 | 완료 개선은 있었음 | 효과가 있는 planning 기능 보존 |
| 같은 비교의 평균 loss: 1.232796 → 1.231430 | 관측·판단 비용이 대부분의 terminal 이득을 상쇄 | 시작 여부와 탐색 종료를 별도 결정 |
| recovery case가 v10 대비 완료 증가 79개 중 70개를 차지 | 개선이 특정 기회 구조에 집중됨 | case별 평가, runtime에서는 case 정답 금지 |
| stress integrated 실패 35/600, 모두 intrusion 165개 안에 위치 | 평균 실패율만으로 문제 위치를 놓칠 수 있음 | intrusion subgroup와 support 위반 시점을 별도 확인 |
| robust 실패 2/600, wide 실패 0/600 | 넓은 물리 조건이 해당 회귀에서 유효했음 | 모든 safety 단계에 공통 global 조건 |
| wide known 완료 0/1,200 | 안전한 중단과 작업 생산성은 다른 문제 | feasibility 미확보 시 selector 개발 중단 |
| known HGB 완료 91, loss 1.019842; paired 완료 94, loss 1.062700 | 더 많은 시작이 유용한 완료로 잘 전환되지 않음 | F2가 F1보다 이득이 없으면 F1 유지 |
| phase_profiles → integrated 완료 변화 0, geometry 강화 평균 이득 약 0.144mm | geometry 계산을 항상 수행할 근거가 약함 | 불확실한 판단에만 적용하는 refinement |
| 연구 release 통과 0/24 candidate-fit | 구현 검증 통과와 성능·위험 인증은 별개 | 표본 수·cost bound·희소 실행 cell을 설계에 반영 |
| 실제 native SLAM 새 실행 0회 | queue timing replay만으로 정확도·task-ready를 주장할 수 없음 | native 실행, producer, frame을 순서대로 검증 |

근거: [E01]~[E08]. `failed`는 합성 point-clearance 기준 위반이다. 실제 물체 충돌을 측정한 결과가 아니다. stress는 known과 다른 생성 분포이며, stress의 높은 완료율을 그 자체로 강건성 향상으로 해석하지 않는다.

두 robust 잔존 실패에서는 실제 actuator가 네 모델 catalog 안에 있었고 마지막 승인도 네 모델을 검사했다. 문제는 장애물 V/A가 선언 2.5m/s·8m/s²를 넘어 4m/s·16m/s²에 도달했다는 점이다. 늦게 모순을 감지하고 퇴피해도 이전 허가의 전제를 복구하지 못했다. 원인과 회귀 입력은 안전 상세 명세에 보존했다. [E09]

### 2.2 보존할 것과 이번에 바꿀 것

보존 대상은 v0.11 동결 자료 전체, 고정 실패 parent, failure 우선 outcome 규칙, full dwell, task deadline 5초, home 0.9m, 0.4m center-point clearance 의미, native queue·atomic publication 자산이다. 변경 대상은 v12 소유 모듈에 한정한다.

새 버전의 글로벌 guard는 v0.11 wide를 복사한 것만으로 완료되지 않는다. fallback 발행 시각 전체, 계산·통신 지연, deadline 이후의 complete backup, protected terminal까지 계약을 확장해야 한다. 이 변경의 정합성이 성능 실험의 선행 조건이다.

## 3. 전체 구조와 모듈 경계

| 모듈 | 입력 | 출력·권한 | 소유할 제안 파일 |
|---|---|---|---|
| Capture adapter | RGB, depth, sensor clock, calibration | 원 capture와 실제 arrival을 보존한 packet | `workcell_r_v12/adapters/` |
| Evidence gate | pose, map epoch, object, clock, physical 근거 | SafetyContext 또는 명시적 invalid 이유 | `contracts.py`, `evidence_gate.py` |
| Candidate library | 현재까지의 관측, 잔여 시간, actuation 계약 | 유한한 departure·phase 후보 | `candidate_library.py` |
| Utility model | causal feature와 후보 | 완료·중단·자원 예측, 순위 | `opportunity.py`, `value_model.py` |
| Action scheduler | utility, 보호 상태, 비용 원장 | START, WAIT, QUERY, STOP_OBSERVE 제안 | `admission.py` |
| Supervisor | SafetyContext, immutable proposal, 이전 lease | Permit 또는 Reject, backup deadline | `supervisor.py`, `backup_tube.py` |
| Command watchdog | 현재 lease, monotonic clock, heartbeat | 정해진 시각 안의 검증된 backup 발행 | `watchdog_adapter.py` |
| Evaluator | 독립 truth, 실제 로그, 등록 protocol | task·risk·cost·timing·coverage 보고 | `evaluation/` |

Utility 경로는 physical envelope, actuator catalog, map epoch 또는 lease를 수정할 권한이 없다. Evaluator의 truth와 domain/case 정답은 runtime import 경로에서 분리한다. 새로운 코드 경로는 설계상 이름이며 현재 구현됐다는 뜻이 아니다.

예정 호출은 다음과 같다.

```text
context = evidence_gate(packets, robot_state, physical_contract)
proposals = candidate_library(context, task_contract)
ranked = utility.rank(causal_features, proposals)
decision = scheduler.propose(ranked, resource_ledger)
permit_or_reject = supervisor.evaluate(context, decision, active_lease)
command_adapter.commit_if_valid(permit_or_reject)
```

모델 평가가 늦으면 새로운 실행 허가가 생기지 않는다. 이미 움직이는 경우 이전 lease가 규정한 backup 경로가 살아 있어야 한다. 보호 home에서 선택기 timeout이 나면 hold한다.

## 4. 물리 안전과 시간 계약

### 4.1 첫 합성 비교의 공통 envelope

| 항목 | 제안 값·범위 | 적용 범위 |
|---|---|---|
| obstacle maximum speed | 4m/s | 위치·속도 추정, 전파, 연속 bound 모두 |
| obstacle maximum acceleration | 16m/s² | nominal utility와 독립 |
| obstacle height | 기존 ±0.08m slab | 합성 point model |
| sensor radius | 기존 반경 + sqrt(3) × (0.025+0.01)m | 모든 domain에 동일 |
| actuator catalog | (0.04s,8), (0.10s,8), (0.04s,4), (0.10s,4) | 정확히 네 모델, 감속 단위 m/s² |
| clearance·required safety margin | 0.4m 및 0.005m | 기존 의미 보존, 부동소수점 오차 여유는 별도 |
| task | 각 parent의 full dwell, home 0.9m, deadline 5s | 성능 비교 중 변경 금지 |
| controller·selector 예산 | 각각 20ms를 초기 예약값으로 유지 | 전체 capture→actuation 시간과 구분 |

이 숫자는 합성 생성기와 비교를 위한 선언이다. 실제 장비·사람의 물리 한계로 복사하지 않는다. 네 actuator 점을 검사했다는 사실은 그 사이의 모든 연속 지연·감속 조합을 검사했다는 뜻이 아니다. [E10]

### 4.2 Permit은 만료되는 실행 lease다

Permit에는 plan hash, physical envelope hash, state/clock/map/frame epoch, 승인한 명령 prefix, release deadline, 다음 검사 deadline, fallback issue window, 전달·작동 지연, complete backup tube와 terminal 근거를 묶는다. `allowed=True` 값만 저장하는 interface는 사용하지 않는다.

검사 시작을 t, 현재 판단의 전체 직렬 경로 예산을 Btotal이라 둔다. Release r은 계산 시작 때 고정하며 r≤t+Btotal이어야 한다. Btotal에는 실제로 직렬 실행되는 selector·planner·guard가 모두 들어간다. 각각의 20ms 예약이 전체 경로도 20ms라는 뜻은 아니다.

다음 감독 간격 상한을 I, scheduling jitter를 Jm, 다음 판단의 전체 직렬 경로 예산을 Bm, dispatch jitter를 Jf라고 두면 다음 식으로 발행 deadline을 정의한다. 다음 판단이 guard만 실행하면 Bm은 그 예산이고, selector·planner를 직렬로 실행하면 그 지연도 포함한다.

\[
c_{max}=r+I+J_m+B_m+J_f.
\]

명령 전달, actuator 적용 지연, clock mapping uncertainty를 더해 실제 적용 상한을 얻는다. 센서 age는 현재 위치·속도 support를 만들 때 전파하며, 이 미래 지연을 대신하지 않는다. 겹치는 시간을 중복 합산하지 않도록 로그 필드를 대응시킨다.

별도 thread라는 사실만으로 계산 지연을 제거하지 않는다. 우선순위·자원 경합·독립 watchdog의 실제 deadline 계약이 있어야 한다. 새 결과가 fixed release까지 준비되지 않으면 늦은 허가를 버리고 기존 lease의 backup 경로를 사용한다.

움직이는 장애물에서는 더 빠른 퇴피가 항상 더 안전하지 않다. 즉시 fallback, watchdog, 다음 monitor의 늦은 fallback 등 허용된 발행 시각 전체를 검증해야 한다. 처음·끝 두 시각만 확인하는 구현은 통과할 수 없다.

### 4.3 연속 검증 kernel의 구현 방향

첫 구현은 finite actuator catalog를 유지하고, 시간 t와 fallback 발행 시각 σ의 셀을 분할하는 보수적 enclosure를 사용한다. 각 셀에서 committed prefix, nominal phase, braking, retreat, terminal 구간이 섞이는지 확인한다. Mode 경계는 대각선이나 곡선일 수 있으므로 축 분할만으로 반드시 분리된다고 가정하지 않는다. 경계를 넘는 셀에는 가능한 mode들의 union enclosure 또는 별도로 검증한 경계 처리를 사용한다. 로봇 reachable enclosure와 장애물 occupancy 사이의 유효한 거리 하한만 승인에 사용한다.

v0.11의 t 방향 Lipschitz 여유를 σ 방향으로 그대로 복사하지 않는다. σ 변화가 로봇의 제동 시작 상태에 미치는 민감도는 따로 도출해야 한다. interval enclosure 또는 증명된 민감도 bound가 없으면 해당 셀은 UNKNOWN이며 거절한다. Coarse-to-fine refinement가 시간 예산을 소진해도 미해결 셀을 승인으로 바꾸지 않는다.

분할·수치 근거 부족은 `KERNEL_UNRESOLVED`로 기록하며 물리적으로 완료가 불가능하다는 뜻으로 쓰지 않는다. G1에는 충분한 양의 clearance를 갖는 구성 fixture에서 유한 예산 안에 실제 Permit을 발행하는 시험도 포함한다. 모든 입력을 거절하는 구현만으로 다음 생산성 단계에 들어가지 않는다. 0.005m required safety margin과 별개로 수치 roundoff allowance와 enclosure 오차 근거를 기록한다.

승인에는 모든 셀·모델·terminal 조건 통과가 필요하다. 하나라도 결정적으로 실패하면 조기 거절할 수 있다. 캐시는 같은 state, evidence, plan, time interval, envelope, numeric version에 묶는다. 승인 결과를 재사용할 때 현재 상태가 승인 tube 안인지 확인한다. [W01, W02]

### 4.4 작업 종료와 안전 종료

deadline 5초는 작업 완료 기준이다. 안전 backup의 정지 완료를 5초에 잘라 버리지 않는다. 구현 단계에서 허용 robot state·delay·retreat dynamics에 대한 최장 backup 시간을 상한으로 도출하고, 그만큼의 safety evaluation horizon과 observation·guard count 상한을 먼저 고정한다.

원 생성기의 5초 뒤 trajectory를 임의로 정지 상태라고 외삽하지 않는다. 모든 비교 arm에 같은 등록된 물리 생성 규칙을 연장하거나, complete backup을 검증할 수 없는 admission을 거절해야 한다. 새로운 horizon을 썼다고 full dwell 또는 task deadline을 바꾸지는 않는다.

protected home은 정지·위치·mode·frame·외부 침입 조건이 포함된 terminal set이다. 합성 point model에서 home z=0.9m와 slab |z|≤0.08m는 수직 분리만으로 0.42m의 여유를 준다. body extent와 실제 pose 오차를 추가하면 이 근거를 다시 계산해야 한다.

## 5. 생산성 feasibility를 먼저 검증

### 5.1 후보 집합

F0는 기존 네 phase 쌍 (0.8,0.8), (0.6,0.6), (0.8,1.0), (0.6,1.0)m/s와 v0.11 planning 규칙을 유지하되 v12 공통 supervisor로 감싼 reference다.

개발 후보는 descent {0.6,0.8}와 return {0.6,0.8,1.0,1.2,1.6}의 조합을 포함하는 방향으로 확장한다. 새 nominal mode의 속도·가속·추종 계약이 없으면 해당 쌍은 활성화하지 않는다. 기존 backup speed cap이 nominal mode의 실장비 능력을 자동 증명하지 않는다. departure는 현재 earliest legal release부터 full dwell·귀환을 보장하는 latest release까지 0.1초 grid와 causal motion으로 얻은 window boundary를 포함한다.

오프라인 개발에서는 등록된 유한 라이브러리를 전수 평가한다. 온라인은 기존 max 12개 후보 예산을 초기 기준으로 유지하고, cheap kinematic check와 utility ranking으로 줄인 뒤 선택 후보를 새 context에서 재검증한다. 12개 후보를 시간 안에 검사할 수 있다는 뜻은 아니며 guard deadline이 우선한다.

### 5.2 세 종류의 수치를 분리

1. Kinematic possible: full dwell·이동·정지 귀환이 deadline 안에 가능한가.
2. Guarded causal rollout completion: 현재까지 도착한 관측과 동일 supervisor만 사용해 완료했는가.
3. Hindsight union: 같은 parent에서 등록된 후보 중 하나라도 완료했는가. 선택기가 미래를 안다는 가정의 진단 상한이다.

Hindsight union은 online 성능이 아니다. 후보 전체가 실패한 결과도 모든 가능한 제어의 불가능 증명이 아니다. 독립된 필요조건 위반이나 reachability 증명이 없으면 `NO_FEASIBLE_CANDIDATE_IN_REGISTERED_LIBRARY`로 기록한다.

### 5.3 첫 중단·진행 기준

개발 pilot은 새 parent 600개, domain별 200개로 제안한다. 이는 탐색 표본이며 인증 표본이 아니다. 알려진 두 실패 parent는 별도 회귀로만 사용한다.

학습 단계로 넘어가려면 실제 causal reference 또는 고정 candidate scheduler가 공통 guard 아래에서 완료 경로를 보여야 하고, horizon·support·time 계약 위반이 없어야 한다. 이 pilot의 진행 기준은 전체 600개와 기존 known에 대응하는 D_N/D_J 400개에서 각각 관측 완료율 5% 이상으로 제안한다. 즉 각각 최소 30개·20개 완료가 필요하다. 이는 개발용 투자 판단 기준이며 통계적 release 또는 미관측 자료의 5% 보장이 아니다. 단 한 번의 완료나 hindsight union만으로 통과시키지 않는다.

생산적인 후보가 없으면 이 단계에서 학습 투자를 멈추고, 실패 원인을 물리 범위, 초기 support, 모니터 지연, departure timing, 반환 속도 계약, dwell, terminal 등으로 기록한다. 다음 변경은 실제 정보·정합한 geometry·검증된 actuation·지연 개선 중 근거가 있는 항목으로 한정한다. 작업 정의를 바꾸는 경우에는 새 benchmark ID를 부여한다.

## 6. 학습 선택과 관측 비용

### 6.1 비교 정책

| 정책 | 역할 | 학습·행동 |
|---|---|---|
| F0 | 공통 global reference | 기존 planning, 학습 admission 없음 |
| F1 | 단순 release 후보 | action-conditioned absolute HGB 회귀 1개로 candidate·행동의 proxy cost 추정 |
| F2 | 확장 release 후보 | 완료·safe-abort·기타 outcome과 추가 자원을 분리해 예측, net VOI |
| DEFER_SAFE | 필수 comparator | 같은 초기 protected home·mandatory supervision·평가 시간 |
| ARCHIVE_V11 | 역사적 비교 | 원래 정책과 결과를 보존, v12 safety 주장 부여 금지 |

F1과 F2는 같은 후보 라이브러리, 관측 가용 시각, physical envelope, supervisor, query cap, resource ledger를 쓴다. F2가 F1에 비해 비용·완료 기준을 만족하지 못하면 F1을 유지한다. 두 모델을 모두 release 후보로 등록하므로 후보 선택에 대한 통계 보정을 적용한다.

F1에는 별도 completion classifier를 추가하지 않는다. 완료 기준은 독립 평가에서 검정한다. F1/F2의 query action set과 사용할 자료는 같게 하며, P03의 주 factorization ablation에서는 양쪽 query를 끈 비교도 수행한다. Query가 활성화된 비교에서 F1은 해당 branch의 절대 proxy cost를, F2는 net VOI를 사용한다.

### 6.2 사용할 feature와 금지할 feature

사용할 정보는 현재까지 도착한 위치·속도 support의 크기와 형상, age·skew·map 상태, 잔여 시간, kinematic feasibility, 유효한 후보 수, nominal opportunity, 지금까지 쓴 비용, 완료된 과거 제동 이력이다. 모든 feature는 available timestamp와 source digest를 추적한다.

미래 intrusion onset, simulator domain/case 정답, 실제 미래 장애물 경로, 아직 도착하지 않은 query 결과, 현재 제동의 미완료 target, hindsight 최적 후보는 online feature로 사용할 수 없다. 동일 parent의 여러 후보·관측 시점은 같은 split에 배정한다.

### 6.3 실패 0인 학습 자료의 처리

v0.11 train은 failure label이 없었고, 일부 risk/completion head가 상수 0이었다. 이를 학습된 위험 예측이라고 부르지 않는다. [E11]

F2는 operational surrogate를 다음처럼 정의한다.

\[
J_{op}=1-p_C+0.1p_A+0.005E[O]+0.001E[G].
\]

전체 loss와의 관계는 failure 항 19pF를 더한 것이다. failure 정보가 없으면 `p_failure=null`, `risk_status=unidentified`로 반환한다. Jop를 총 기대손실로 표시하지 않는다. Physical guard를 완화하거나 위험 순위를 정하는 데 쓰지 않는다. 전체 평가에는 failure가 포함된 실제 loss와 별도 risk gate를 사용한다.

### 6.4 WAIT, QUERY, STOP_OBSERVE

WAIT는 보호 home에서 정해진 다음 판단 시각까지 기다린다. 움직이는 중에 기다리기 위해 감독을 건너뛰는 action이 아니다. STOP_OBSERVE는 보호 home에서 선택적 task 탐색을 끝내는 action이며 mandatory watcher는 유지한다. 한 번도 task motion을 시작하지 않은 episode만 deferred가 된다. 이미 시작한 episode는 무위반·qualified terminal이면 safe_abort, 앞선 위반이 있으면 failed라는 기존 우선순위를 유지한다.

QUERY는 기본 비활성 상태다. 별도의 paired 자료에서 reuse, 같은 지연의 passive wait, 실제 fresh measurement, 같은 capture의 reinterpretation을 분리해 학습한다. 온라인 query target은 즉시 no-query branch P0와 실제 지연 뒤 query branch Qd의 `L0(P0)−Lq(Qd)`다. 기다리며 잃은 출발 기회와 그동안의 비용도 포함한다. 같은 지연을 적용한 passive branch Pd와 비교하는 `L0(Pd)−L0(Qd)`는 정보 자체의 효과를 해석하는 보조 지표다. 실제 미래 지연 d는 label에만 쓰며, online에는 현재 관측할 수 있는 지연 예측만 들어간다. Future query가 좋아질 것이라는 예상은 현재 safety support에 들어가지 않는다.

초기 episode query cap은 1회다. v0.11 query proxy 0.3은 비교를 위한 선택값이며 실제 비용·에너지·금액이 아니다. Net VOI는 proxy 기준인지 실제 unit cost 기준인지 field에 명시한다. 독립적인 value 자료가 없으면 reuse가 기본이다. [E06]

## 7. 비용·완료·위험의 측정 계약

### 7.1 Outcome과 분모

전체 episode에서 한 번이라도 clearance 기준을 위반하면 최종 outcome은 failed다. 이후 retry에서 full dwell을 마쳐도 앞선 실패를 지우지 않는다. Completed는 full dwell, deadline 안의 정지 home 복귀, 전체 episode 무위반을 모두 만족해야 한다. Safe-abort는 시작 후 미완료·무위반 상태로 검증된 terminal에 도달한 경우다. 미확인 terminal은 safe-abort로 기록하지 않는다.

거리 위반은 아직 확인되지 않았지만 terminal 또는 trace가 미확인인 경우 `UNCONFIRMED_TERMINAL` 또는 `INVALID_TRIAL`로 보존하고 loss는 null로 둔다. 그 parent를 삭제·재명명·complete-case 분석하지 않는다. 하나라도 해결되지 않으면 해당 candidate-fit의 release 계산은 `INVALID_EVALUATION`으로 차단한다. 이미 확인된 위반은 이 상태보다 failed가 우선하며, 부분 로그와 추가 미확인 상태를 함께 남긴다. 시작 전의 위반도 failed이며 protected-home 계약 오류로 release를 차단한다.

Primary completion은 completed/all parents다. Execution-conditional risk는 started parent 중 failed인 수를 started parent 수로 나눈 값이며, started는 실제 task motion이 시작된 경우다. 시작 전 위반은 이 조건부 비율에 넣지 않아도 앞서 정한 별도 release blocker와 전체 failure 집계에서 보존한다. 정책이 적게 실행한 집단은 작은 분모와 risk upper bound를 그대로 공개한다. 관측·후보·시뮬레이션 row를 독립 parent 수로 세지 않는다.

모든 cost와 paired completion 비교는 동일한 전체 parent에서 수행한다. 두 정책이 모두 시작한 parent로 제한하지 않는다. 실패·timeout·missing 때문에 생기는 미확인 결과는 별도 상태와 certification blocker로 보존하며 0 비용으로 채우지 않는다.

### 7.2 두 비용 원장과 query

| 원장 | 정의 | 목적 |
|---|---|---|
| L0 | terminal {0,1,1.1,20} + 0.005 O_fg + 0.001 G_fg | v0.11과 같은 foreground proxy |
| Lq | L0 + 0.3 Q | query 가격을 포함한 비교 proxy |
| Lall | terminal + 0.005 O_all + 0.001 G_all + 0.3 Q | 필수 supervisor와 foreground를 포함한 proxy |
| 실제 자원 | CPU 시간, deadline miss, unique acquisition, bytes, 측정 가능한 J | 실제 비용·성능 해석 |

O_fg는 controller가 실제 참조한 distinct capture ID 수다. 전체 센서 취득 수나 에너지와 같지 않다. O_all은 필수 감시와 foreground가 참조한 capture ID의 합집합이다. G_all은 전체 경로의 distinct decision event 수이며 서로 다른 계산 event를 하나로 합치지 않는다. 같은 event를 여러 trace에 적었다고 중복 청구하지 않는다.

모든 arm은 같은 평가 horizon에서 mandatory supervision을 집계한다. DEFER_SAFE도 같은 기본 watcher를 유지한다. 동일 image의 여러 처리 비용은 별도 CPU·model call 원장에 남긴다. Lall 역시 인위적인 proxy이므로 에너지 절감이라고 표현하지 않는다.

DEFER_SAFE의 sensor·supervisor schedule, 입력, 초기 상태와 horizon은 인증 전에 고정한다. 후보가 얼마나 잘 나왔는지 보고 comparator 감시 빈도를 바꾸지 않는다. Invalid·drop·timeout이 발생해도 실제 acquisition, packet 검사, guard, CPU 작업을 전체 원장에서 지우지 않는다. 안전에 채택된 evidence와 실제 발생한 자원 event를 구분한다.

선택적 관측을 줄였다는 이유만으로 watcher 비용이 사라지지 않는다. 실제 unit price를 결합한 Csystem은 측정·단위·가격표가 확보되고 사전 고정된 뒤 별도 평가로 활성화한다.

### 7.3 Loss support를 다시 증명

v0.11의 [0,21]을 자동 재사용하지 않는다. 각 proxy마다 안전 평가 horizon, 최소 scheduling 간격, capture 생성 빈도, history reference, decision count, query cap에서 hard count 상한을 도출한다.

\[
L_q^{max}=20+0.005O_{fg}^{max}+0.001G_{fg}^{max}+0.3,
\]

Lall도 전체 count 상한을 사용해 같은 방식으로 계산한다. 관측된 최대 count는 hard bound의 증거가 아니다. 기록 상한에 도달했다고 안전 감시를 끄거나 scoring을 잘라서는 안 된다. 상한 증명 실패 또는 실제 초과는 `INVALID_LOSS_SUPPORT`이며 비용 인증을 중단한다.

## 8. 평가·통계 설계

### 8.1 지원 범위와 domain

| domain | 생성 의미 | 결과 해석 |
|---|---|---|
| D_N | 기존 nominal 분포 | global 계약 안의 성능 |
| D_J | 기존 joint_shift 분포 | global 계약 안의 변화 |
| D_G | 기존 stress physics 중 새 global 계약에 포함되는 분포 | 과거 OOD라는 이름과 현재 support 상태를 구분 |
| D_X | 새 global V/A·지연·센서 등 전제를 실제로 넘는 별도 fault | 탐지·mitigation 평가, collision-free 보장 대상 아님 |

평가용 truth로 support 적용 여부를 검사하되, 이 정답으로 정책을 전환하지 않는다. D_G로 등록한 생성기가 전제를 벗어나면 그 행을 사후 삭제하거나 D_X로 옮겨 risk를 낮추지 않는다. Protocol 위반으로 해당 supported 평가를 무효 처리하고 원 결과를 보존한다.

Primary supported 모집단은 D_N/D_J/D_G를 각각 확률 1/3로 뽑는 IID parent mixture다. 각 domain 내부의 네 case 생성 확률은 generator와 함께 고정한다. 기존 known 두 domain 결과도 별도 보고하지만 새 mixture와 같은 수치인 것처럼 비교하지 않는다.

### 8.2 분할과 제안 표본 수

| 단계 | fit당 제안 parent 수 | 용도·제약 |
|---|---:|---|
| Feasibility pilot | 전체 600 | 개발 전용, 학습·인증과 분리 |
| Train | 1,200 | paired candidate 자료, parent 단위 split |
| Selection | 600 | feature·threshold·candidate shortlist 선택 |
| Calibration | 600 | 고정 정책의 조건부 비용 coverage 진단 |
| Sizing | 2,400 | 완전히 고정한 정책의 실행 cell·variance 추정 |
| Certification | 12,000부터 24,000까지 사전 결정 | 데이터 보기 전에 fit별 N 확정 |
| Supported final test | 2,000 | 개발·선택으로 환류하지 않는 최종 평가 |
| D_X final diagnostic | 600 | 지원 밖 fault의 탐지·mitigation |

독립 fit은 3개를 제안한다. 이는 필요한 데이터량의 계획이며 표본 수가 충분하다는 결론이 아니다. Sizing 전에 모델, policy threshold, query 규칙, 비용 정의를 고정한다. Sizing을 보고 정책을 수정하면 새로운 sizing namespace가 필요하다. Certification과 test를 미리 생성해 들여다보지 않는다.

같은 parent의 후보 간 비교는 paired로 수행하되 parent 간에는 독립으로 생성한다. 학습 fit은 하나의 배포 정책으로 합쳐 보증하지 않는다. 반복 clock run, 같은 SLAM scene의 frame, 같은 장비 session의 stop을 독립 환경 표본으로 늘려 세지 않는다.

### 8.3 Release gate

Release 후보는 F1·F2 × 3fit, 총 6개다. Family error budget은 0.05, candidate-fit별 수준은 0.05/6으로 제안한다. F0와 DEFER_SAFE는 비교 정책이며 추가 release 후보가 아니다.

각 candidate-fit은 아래 조건을 전부 통과해야 한다.

1. 구현·provenance·support·horizon 검증과 독립 safety 회귀 통과.
2. supported 모집단의 전체·3domain·4case·12domain×case에서 실행당 failure의 one-sided exact upper bound가 5% 이하.
3. 전체 supported 집단과 D_N∪D_J를 합친 기존 known 집단, 이 두 집단의 완료율 one-sided lower bound가 각각 5% 이상. N과 J 각각에 따로 적용하는 세 gate는 아니다.
4. F0 대비 paired completion 차이의 lower bound가 −1 percentage point 이상.
5. Lq 평균의 upper bound가 1 미만. 기존 zero-cost defer 기준을 유지하는 proxy 기준이다.
6. Lall의 DEFER_SAFE 대비 paired 평균 차이 upper bound가 0 미만.
7. Lall의 F0 대비 paired 평균 차이 upper bound가 0 미만.
8. F2는 추가로 같은 fit의 고정 F1 대비 completion 비열등성 1pp와 Lall 비용 개선을 모두 통과.

모든 조건을 동시에 요구하는 intersection-union release test를 사용한다. 각 조건·risk group에 같은 candidate-fit 수준을 쓸 수 있지만, 모든 보고용 신뢰구간이 동시에 그 수준으로 보장된다고 표현하지 않는다. 전체 family 보장은 등록된 6개 candidate-fit 중 잘못 release하는 사건에 대한 것이다. 후보나 fit을 추가하면 등록 전에 보정해야 한다. [W03, W09]

부분 통과 항목을 결과에 따라 골라 별도의 인증으로 발행하지 않는다. 여러 fit을 본 뒤 가장 유리한 F1을 F2 comparator로 선택하지 않는다. Release를 통과한 후보 중 하나를 택할 때는 selection split에서 미리 정한 순위를 쓰고, 최종 점추정 성능은 독립 final test에서 보고한다.

어떤 group도 실행이 없으면 risk gate는 미충족이다. 0 failure에서 필요한 최소 execution 수는 다음과 같다.

\[
n_0=\left\lceil\frac{\log(0.05/6)}{\log(0.95)}\right\rceil=94.
\]

이는 cell당 최소 숫자이며 실제 실패가 생겼을 때 충분한 숫자가 아니다. 12개 disjoint domain×case cell에 최소 94 executions가 필요하므로 총 실행의 산술적 하한은 1,128개다. 정책별 admission이 다르면 필요한 parent 수는 훨씬 커질 수 있다.

### 8.4 표본 수는 certificate를 보고 늘리지 않는다

Sizing에서는 각 후보·fit·cross cell의 `P(parent가 그 cell이며 started)`에 대한 보수적 lower bound를 구한다. 총 sizing 실패 예산 0.01을 6×12개 cell에 분할한다. 그 lower bound로 Binomial(N,q)에서 94 미만이 될 확률을 별도 계획 예산 0.01/(6×12) 아래로 낮추는 N을 계산한다.

Cost planning도 sizing variance와 사전 지정한 관심 효과 0.05 proxy 단위를 사용해 empirical Bernstein bound의 예상 slack을 점검한다. 각 cost endpoint의 계획식은 `EB_radius(N, sizing_variance, proven_range, α)≤0.05`다. Paired completion NI에는 계획상 실제 차이 0을 가정하고 range 2에서 `EB_radius≤0.01`을 요구한다. 이 대안 가정·variance는 검정력 보장이 아니다. 실제 N은 각 fit의 F1/F2에서 필요한 cell·cost·NI 계획값과 최소 12,000의 최댓값을 1,200 단위로 올린다. 24,000을 넘거나 q의 유효 lower bound가 0이면 `BLOCKED_SAMPLE_SIZE`로 남긴다. Certification outcome을 본 뒤 추가로 모아 통과시키지 않는다.

94는 failure 0일 때의 최소 분모다. 현재 sizing은 그 최소 분모 확보를 계획하며 실제 risk가 5%에 가까울 때 높은 통과 확률을 보장하지 않는다. Sizing lower bound의 실패 예산 0.01과 그 lower bound 아래 count 부족 계획 예산 0.01은 별개다. 두 계획 단계를 합친 오류 예산은 union bound로 최대 0.02이며, release 검정의 0.05 오류 예산과도 목적이 다르다. Absolute Lq<1에 필요한 항등식 `p_completed > 0.1p_safe_abort + 19p_failed + E[resource proxy]`를 먼저 확인해, 구조적으로 비용이 높은 정책에 표본만 추가하지 않는다.

### 8.5 Cost bound와 paired 분석

독립 parent의 bounded cost에 대해 미리 고정한 empirical Bernstein upper bound를 사용한다. 표본분산 s², range width R, 수준 α일 때 구현 기준식은 다음과 같다. [W04]

\[
U=\bar x+\sqrt{\frac{2s^2\log(2/\alpha)}n}
+\frac{7R\log(2/\alpha)}{3(n-1)}.
\]

Paired 차이는 parent별 차이를 먼저 만든 뒤 계산한다. 두 arm의 손실 범위가 각각 [0,B]이면 차이의 range width는 2B다. Completion 차이도 {−1,0,1}의 bounded paired 변수로 계산한다. 빈 표본·n<2·support 불일치·NaN은 합격이 아니다.

Lq, Lall−DEFER_SAFE, Lall−F0, F2−같은 fit의 F1에 각각 별도 support interval을 등록한다. 공통 mandatory 비용이 구조적으로 정확히 상쇄된다는 사전 증명이 있으면 그 signed difference의 더 좁은 support를 사용할 수 있다. 관측된 min/max나 failure 0을 근거로 줄이지 않는다. Completion NI도 위 EB를 직접 쓰는 것으로 고정하며, 두 CP bound를 사후 결합하는 다른 방법과 결과를 골라 쓰지 않는다.

계획 산술 예시로 α=0.05/6, R=21이면 n=12,000에서 마지막 range 항은 약 0.02238이며, paired R=42이면 0.04476이다. 이는 새 성능 결과가 아니고, v12의 실제 support가 21이라는 뜻도 아니다. 새 upper bound를 도출한 뒤 다시 계산한다. 비용 통과가 안 되면 관측 평균 개선만 보고하고 인증 성공이라고 쓰지 않는다.

## 9. 성능 개선의 원인을 확인하는 실험

| ID | 비교 | 확인할 질문 | 진입 조건 |
|---|---|---|---|
| P00 | 기존 실패 parent의 v11·v12 회귀 | global 전제와 backup timing이 잔존 실패를 다루는가 | supervisor kernel 준비 |
| P01 | F0 후보 vs 확장 후보의 고정 causal scheduler | 실제 완료 기회가 생기는가 | support·horizon 증명 |
| P02 | F1 admission 없음/있음 | 불필요한 시작과 safe-abort가 감소하는가 | P01 생산성 확보 |
| P03 | F1 vs F2 | factorization의 순이익이 있는가 | 동일 data·guard·candidate |
| P04 | 선택적 탐색 종료 없음/있음 | foreground 절감과 전체 비용 효과가 일치하는가 | 보호 home·전체 원장 |
| P05 | geometry off/always/triggered | 같은 승인 정확도에서 계산을 줄이는가 | 독립 lower-bound 검증 |
| P06 | reuse/passive wait/fresh/reinterpretation | query 정보와 단순 대기 효과를 분리할 수 있는가 | causal query 자료 |
| P07 | full catalog vs early reject·cache | 동일 승인에서 tail latency가 줄어드는가 | 결정 parity와 invalidation |
| P08 | reserved clock vs measured clock | timeout이 실제 완료를 얼마나 줄이는가 | 목표 host·동일 parent |
| P09 | native queue 60회 행렬 | replay 이득이 실제 tracking에서도 유지되는가 | native assets·build |
| P10 | specialty off/utility-only/qualified support | specialty의 역할별 추가 가치가 있는가 | 각 증거 단계 충족 |

Development ablation의 순서 효과를 독립적인 단일 원인 효과로 일반화하지 않는다. Bundle을 선택한 뒤 새 certification/test에서 고정 정책을 평가한다. Native와 specialty 데이터를 준비하지 못한 상태에서도 합성 정책 개발은 진행할 수 있지만 전체 프로젝트 통합 완료로 기록하지 않는다.

## 10. Runtime, native SLAM, 모바일 연결

### 10.1 Runtime 우선순위

v0.11 wide full scan의 p95 31.963ms는 early reject에서 16.247ms로 줄었지만, 측정 run 완료는 2/120에서 1/120으로 줄었다. Hybrid selector 자체도 p95 20.289ms로 별도 20ms 예산을 넘었다. 관찰된 tail 개선과 task 결과를 함께 보아야 한다. [E04]

첫 최적화는 같은 tick의 geometry·trajectory 준비 재사용, catalog의 거절 순서, allocation 감소, 작은 고정 selector다. GPU나 새 대형 모델 도입은 이 병목의 선행 해법으로 두지 않는다. 최적화는 같은 입력의 승인 결과, safety 하한, context invalidation을 보존해야 한다.

평가에는 controller 단독, selector+첫 guard, supervisor background, native와 동시 부하, 실제 command 경로를 나누어 기록한다. P95/P99는 관찰값이며 WCET가 아니다. 독립 watchdog은 실제 명령 발행 시점으로 검증한다.

### 10.2 최초 native 행렬

기존 pinned ORB-SLAM3 source, wrapper, atomic patch, 공식 TUM1/TUM2 설정, timestamp association builder를 재사용한다. 필요한 실제 source·vocabulary·RGB-D 입력·binary가 아직 준비되지 않은 상태는 `BLOCKED_NATIVE_ASSETS`로 유지한다. 새 결과를 만들어 채우지 않는다. [E07]

| 축 | 제안 조건 |
|---|---|
| 장면 | fr1_xyz, fr2_desk |
| 입력 | 각 장면 첫 20초 |
| fault | no-fault, capture 10초에서 0.5초·2초 zero-image blackout |
| queue | sync FIFO, sync latest, async FIFO, async latest, async fresh-gap |
| 반복 | 2회, 반대 실행 순서 |
| 합계 | 2 × 3 × 5 × 2 = 60 native 호출 |

60회는 60개 독립 장면이 아니다. Scene/fault/repeat별 raw paired 결과를 보존한다. 성공한 호출만 남겨 분모를 줄이지 않는다. Zero image fault는 frame 미도착이나 실제 camera 장애와 구분한다.

ATE와 1초 RPE는 TUM의 공식 정의에 맞추고, causal online pose를 사용한다. Offline 평가 정렬과 실제 task frame 등록을 분리한다. 정확도와 함께 common capture 수, drop·invalid·미처리 수, age, gap, reset, 회복 실패를 보고한다. RGB age≤200ms라는 freshness 기준은 실장비 안전 지연 인증이 아니다. [W05]

### 10.3 Task-ready 연결

Native tracking 성공 뒤에도 producer qualification, 실제 독립 workcell anchor, pose·registration·depth·clock 오차 지원이 필요하다. 이 증거가 없는 TUM pose는 task-ready가 아니다. TUM GT는 offline 평가에만 쓰고 online transform이나 feature로 가져오지 않는다.

Capture, pair release, decode, tracking, snapshot publication, consumer arrival, gate, command, actuation 시각을 각각 기록한다. Map revision·reset이 바뀌면 이전 frame binding과 cache를 무효화한다. 현재 pose가 invalid인 경우 이전 lease의 pinned backup이 어느 근거 아래 계속 가능한지 확인해야 한다.

### 10.4 Android와 iPhone

두 OS 모두 adapter 후보로 유지한다. 선택 기준은 원 RGB/depth timestamp, 실제 depth의 새 측정 여부, calibration, clock mapping, 연속 실행과 자원 측정이다. Google ARCore는 이전 depth 또는 raw depth reprojection이 반환될 수 있으므로 원 timestamp를 확인해야 한다. Apple도 frame capture timestamp와 depth의 의미를 해당 mode·장치에서 확인해야 한다. [W06, W07]

첫 단계는 휴대전화에서 저장한 실제 RGB-D·metadata를 같은 desktop core로 replay하는 것이다. On-device와 remote 실행은 서로 다른 latency arm으로 나눈다. Vendor pose는 비교 입력으로 기록할 수 있지만 ORB pose 또는 독립 GT로 대체하지 않는다.

## 11. Specialty를 넣을 위치

### 11.1 PHT·건강 이력

사용자의 health/history 전문성을 활용할 첫 지점은 완료 가능성과 퇴피 비용의 예측이다. 완료된 과거 제동 이력, 하중·온도·사용 이력으로 expected delay·평균 감속·후보 순위를 예측한다. 실장비 제동 한계를 바꾸려면 full response trajectory에 대한 별도 물리 qualification이 필요하다.

v0.11 history Ridge의 오차 감소는 synthetic fixture에서 얻은 결과다. 원 PHT LSTM의 재현이나 실제 braking 성능으로 표현하지 않는다. 원 연구의 RUL 자료·목적과 robot 제동 target의 차이를 유지한다. [E08, W08]

### 11.2 ABC·방향성 geometry

첫 연결은 같은 obstacle center, extent 0, 같은 frame·map·capture·시간 범위에 한정한다. Joint 3D calibration은 통계적 coverage다. Independent physical support가 없으면 deterministic occupancy를 줄이지 않는다. Body로 확장할 때는 center residual, body extent, depth, transform, motion support와 충돌 모델을 함께 바꾼다.

### 11.3 증거 단계

| 단계 | 목표 | 다음 단계 조건 |
|---|---|---|
| E0 | causal adapter·역할·invalidation fixture | 계약 검증 |
| E1 | 원 PHT/ABC 모델·전처리·benchmark 재현 | 원 artifact와 실제 실행 receipt |
| E2 | 장비·scene·session 단위 실제 자료 | 독립 target·split·calibration |
| E3 | 기존 global guard를 유지한 shadow 전체 rollout | 변화가 utility인지 support인지 구분 |
| E4 | 독립 physical attestation 연결 | 적용 조건·유효 기간·full response 근거 |
| E5 | 실제 작업의 완료·중단·위험·자원 평가 | 독립 episode·전체 command 계측 |

현재는 E0의 일부와 synthetic fixture다. E1~E5 개선율은 미측정이다. PHT의 작아진 오차나 ABC의 높은 coverage가 단독으로 task 성능을 높인다고 예상값을 넣지 않는다.

## 12. 실행 순서와 종료 조건

| 단계 | 수행 범위 | 완료 산출물 | 중단 조건 |
|---|---|---|---|
| G0 | 기존 결과·계약 고정 | source closure, outcome·metric schema | 기준선 불일치 |
| G1 | supervisor·backup·시간 계약 | 22개 안전 회귀와 독립 tube 검증 | 미해결 셀 승인, horizon clamp, watchdog 미정 |
| G2 | 생산성 후보 탐색 | finite-library 진단과 causal 완료 결과 | 생산적 후보 미확보 |
| G3 | F1 구현 및 전체 원장 | admission·관측 종료 비교 | 실제 전체 비용 악화 또는 누출 |
| G4 | F2·geometry trigger·query | F1 상대 ablation·측정 runtime | 추가 복잡도의 이익 미확보 |
| G5 | 선택·보정·표본 계획 고정 | frozen model·support certificate·N | 필요 N 초과 또는 support 미확보 |
| G6 | 독립 certification·final test | 모든 parent 결과와 gate | 일부 gate 미충족은 release 실패 |
| N1 | native 실제 build·60회 | 정확도·freshness·회복 보고 | assets·build·input blocker |
| N2 | producer·task frame·shadow | 독립 anchor·clock·command trace | task-ready 근거 부족 |
| S1 | specialty E1~E3 | 원 모델 재현·실제자료·shadow 결과 | artifact 또는 target 자료 부재 |
| H1 | 모바일·물리 연결 | 장치별 capture 및 전체 경로 평가 | 실제 동역학·시간 support 부족 |

N1의 입력 준비는 G1~G4와 병렬로 할 수 있다. Native·specialty 준비가 늦다고 합성 결과의 의미를 확대하지 않는다. 실제 작업 실행은 supervisor, frame, physical support, watchdog 경로가 모두 준비된 별도 단계다.

일정은 달력 날짜를 임의로 약속하지 않는다. 각 단계 첫 작은 batch로 실제 seconds/parent, 후보 수, 저장 bytes를 측정하고 `총 계획 rollout 수 × 실제 단위 비용 ÷ 검증된 처리량`으로 소요량을 갱신한다. 병렬화를 적용한 뒤 wall time과 재현성을 다시 확인한다. 실행 숫자를 줄여 결과를 고르는 방식은 쓰지 않는다.

## 13. 인수 기준과 읽는 순서

이 설계의 인수 기준은 v12 수치 향상이 아니라 다음 개발자가 무엇을 구현하고, 어떤 조건에서 진행하며, 어떤 결과를 실패로 남겨야 하는지가 명확한 것이다.

묶음에는 이 문서 외에 machine-readable protocol proposal, interface contracts, metric 정의, experiment matrix, 근거 hash, 설계 검토 결과, 세 상세 section을 포함한다. Machine-readable 파일의 `execution_enabled=false`와 `PROPOSED_NOT_REGISTERED`는 아직 실행 protocol을 등록하거나 결과를 만든 상태가 아님을 뜻한다. 개발 중 확정해야 할 horizon·count support·qualification은 null과 blocker로 명시한다.

상세 section은 다음 역할을 갖는다.

- `sections/safety_design_KO.md`: 물리 전제, lease, fallback timing, 22개 safety 회귀.
- `sections/utility_learning_design_KO.md`: candidate·admission·학습·VOI 설계.
- `sections/native_runtime_design_KO.md`: 60회 native 행렬, timestamp, frame, PHT·ABC, mobile adapter.

평가 수치·정책 family·비용·표본 수의 충돌이 있으면 이 문서와 `protocol_proposal.json`, `metrics_definitions.json`을 우선하며, 실제 구현 전에 section을 같은 값으로 정합화한다. 전체 결과를 통과시키기 위해 기준을 뒤늦게 바꾸지 않는다.

## 14. 근거

프로젝트 근거는 함께 제공한 `evidence_manifest.json`에 상대 경로와 SHA256을 기록한다. 기존 동결 package의 hash와 직접 대조할 수 있다.

| ID | 파일·용도 |
|---|---|
| E01 | `workcell_r_v11/results/analysis_v1/pooled_policy_metrics.csv`: 완료·실패·평균 비용 |
| E02 | `workcell_r_v11/results/analysis_v1/case_policy_metrics.csv`: case별 집중 |
| E03 | `workcell_r_v11/results/analysis_v1/certificate_policy_gates.csv`: release gate |
| E04 | `workcell_r_v11/results/measured_runtime_v1/summary.json`: 실제 계산 시간 |
| E05 | `workcell_r_v11/results/geometry_diagnostic_v2/summary.json`: geometry 범위·latency |
| E06 | `workcell_r_v11/results/query_diagnostics_v1/summary.json`: query 분해 |
| E07 | `workcell_r_v11/real_slam/results/native_preflight_v4/execution.json`: native blocker |
| E08 | `workcell_r_v11/results/specialty_fixture_v1/summary.json`, `specialty_bridge_v1/summary.json`: synthetic specialty |
| E09 | `workcell_r_v11/results/locked_v11/run_3203/test_out_of_bounds_traces.jsonl.gz`, `run_3301/test_out_of_bounds_traces.jsonl.gz`: 잔존 실패 |
| E10 | `workcell_r_v11/study.py`, `controller.py`, `planning.py`, `workcell_r_v08/environment.py`: 조건과 생성기 |
| E11 | `workcell_r_v11/selection.py`, 동결 run별 `train.csv`: 학습 target와 zero-failure 한계 |
| E12 | `Workcell_R_v11_Verification.json`, `Workcell_R_v11_Manifest.json`: 검증·원본 보존 |

외부 문헌은 설계 원칙과 공식 평가 정의의 근거다. 해당 논문의 정리가 이 프로젝트에 이미 적용되었다는 뜻은 아니다. 조회 기준은 2026-11-27이다.

- W01. Wabersich and Zeilinger, A predictive safety filter for learning-based control of constrained nonlinear dynamical systems. [원 논문](https://arxiv.org/abs/1812.05506).
- W02. van Wijk et al., Disturbance-Robust Backup Control Barrier Functions: Safety Under Uncertain Dynamics. [원 논문](https://arxiv.org/abs/2409.07700v2).
- W03. Angelopoulos et al., Learn then Test: Calibrating Predictive Algorithms to Achieve Risk Control. [원 논문](https://arxiv.org/abs/2110.01052).
- W04. Maurer and Pontil, Empirical Bernstein Bounds and Sample Variance Penalization. [원 논문](https://arxiv.org/abs/0907.3740).
- W05. Sturm et al., A Benchmark for the Evaluation of RGB-D SLAM Systems, IROS 2012. [저자 기관 원문](https://cvg.cit.tum.de/_media/spezial/bib/sturm12iros.pdf).
- W06. Google ARCore Frame, depth timestamp와 reprojection. [공식 API](https://developers.google.com/ar/reference/java/com/google/ar/core/Frame).
- W07. Apple ARFrame timestamp와 sceneDepth. [Timestamp](https://developer.apple.com/documentation/arkit/arframe/timestamp), [Scene depth](https://developer.apple.com/documentation/arkit/arframe/scenedepth).
- W08. Bae and Xi, Learning of physical health timestep using the LSTM network for remaining useful life estimation, 2022. [원 논문 DOI](https://doi.org/10.1016/j.ress.2022.108717), [저자 기관 기록](https://www.researchwithrutgers.org/en/publications/learning-of-physical-health-timestep-using-the-lstm-network-for-r/).
- W09. Berger and Hsu, Bioequivalence Trials, Intersection-Union Tests and Equivalence Confidence Sets, Statistical Science, 1996. [저자 제공 원문](https://www.public.asu.edu/~rlberge1/papers/statsci96.pdf).
