# Workcell-R v0.12 G0-G2 실행 보고서

작성일: 2026-11-27

## 판정

v0.12 설계의 G0, G1 및 G2 개발 단계를 실제로 실행했다. G2에서 공통 global physical envelope 아래 생산성 feasibility가 확보되지 않아, 설계 규칙에 따라 F1/F2 학습과 release certification 단계는 시작하지 않았다. 이는 실행 오류가 아니라 사전에 정한 중단 조건의 발동이다.

## G0. 기준 보존

- v0.11 코드·결과 패키지에서 `workcell_r_v11` 파일 679개의 SHA-256 manifest를 작성했다.
- v0.12는 별도 작업공간에서 구현했다.
- 기존 v0.11 테스트를 포함한 회귀 테스트는 유지했다.

근거: `workcell_r_v12/results/g0_baseline_manifest.json`.

## G1. 안전 계약과 회귀

추가 구현:

- `PhysicalEnvelope`, `EvidenceContext`, `PermitLease`, `Reject`
- plan/envelope/provenance hash 검사
- evidence expiry와 fallback issue deadline 계약
- PHT `UtilityHint`가 physical envelope를 축소하지 않는 계약
- ABC/geometry 통계 support가 physical attestation 없이 deterministic support를 축소하지 않는 계약
- finite actuator catalog 밖 조건의 assumption breach 구분
- 확장 후보 라이브러리 interface
- 관측 이력에서 증명 가능한 속도 상한을 사용하는 보수적 cell bound helper

테스트 결과:

- v0.12 전체 테스트: 84 passed
- 추가 subtests: 9 passed
- v0.11의 두 잔존 실패 parent 회귀:
  - `8981388653760083548`: `safe_abort`, minimum margin `+0.192050 m`
  - `8174562516622292000`: `safe_abort`, minimum margin `+0.479588 m`
  - 두 parent 모두 새 거리 위반 0

두 parent는 development regression이며 새로운 독립 성능 표본으로 세지 않는다.

근거: `workcell_r_v12/tests/`, `workcell_r_v12/results/g1_s01_regression/s01_regression.json`.

## G2. 생산성 feasibility

### 공통 선언

- obstacle maximum speed: 4 m/s
- obstacle maximum acceleration: 16 m/s²
- actuator catalog: `(0.04s,8)`, `(0.10s,8)`, `(0.04s,4)`, `(0.10s,4)`
- sensor support inflation: `sqrt(3)*(0.025+0.01)` m
- task deadline: 5 s
- full dwell와 home 복귀 의미 유지
- descent speed 후보: 0.6, 0.8 m/s
- return speed 후보: 0.6, 0.8, 1.0, 1.2, 1.6 m/s
- selector는 사용하지 않음

### 180-parent quick feasibility

전체 600 parent 실험은 계산량 때문에 실행 제한 안에 완료되지 않았다. 조건을 변경하지 않고 확장 후보 정책 하나를 180개의 독립 development parent, domain별 60개에서 먼저 실행했다.

| Domain | Parent | Started | Completed | Failed | Safe abort | Completion |
|---|---:|---:|---:|---:|---:|---:|
| nominal | 60 | 60 | 0 | 0 | 60 | 0.00% |
| joint_shift | 60 | 60 | 0 | 0 | 60 | 0.00% |
| out_of_bounds / D_G 후보 | 60 | 60 | 3 | 0 | 57 | 5.00% |

nominal+joint_shift에서는 120개 중 완료가 0개였다. 이는 v0.12 설계가 제시한 학습 진입 기준인 known 범위 5%에 미달한다. 0/120이라는 quick diagnostic에 대한 단측 95% 이항 상한은 약 2.47%이나, 이 값은 원래 600-parent pilot을 대체하는 release 통계가 아니다.

근거: `workcell_r_v12/results/g2_quick/`.

### 중단 원인 진단

별도 60-parent 진단, domain별 20개에서:

- nominal 20/20: 첫 abort reason `clearance_bound`
- joint_shift 20/20: 첫 abort reason `clearance_bound`
- out_of_bounds 19/20: `clearance_bound`, 1/20: `backup_exceeds_defined_horizon`
- nominal/joint_shift median first-abort time: 약 0.57 s
- median start lower margin: `+0.154197 m`
- median first rejected monitor margin: `-0.004723 m`

즉, 후보가 아예 시작하지 못하는 문제보다 출발 후 global support 아래 다음 monitor의 complete-backup 조건을 계속 만족하지 못하는 문제가 주된 blocker였다.

근거: `workcell_r_v12/results/g2_diagnostic/`.

## 추가 개선 시도

global V=4 m/s, A=16 m/s²를 낮추지 않으면서 arrived history로 증명 가능한 local velocity upper bound를 연속 cell 계산에 사용하도록 개선했다. 합성 생성기에서 그 upper bound가 실제 속도를 포함하는 회귀 테스트를 추가했다.

그러나 quick feasibility의 nominal/joint_shift 완료율은 여전히 0%였다. 실제 velocity-ball uncertainty가 큰 경우 global cap 4 m/s로 포화되기 때문이다. 따라서 이 수정만으로 생산성 blocker는 해결되지 않았다.

## 현재 해석

1. Global envelope는 과거 stress 실패를 막는 방향으로 작동했다.
2. 같은 envelope를 모든 정상 상황에 무조건 적용하면 현재 관측 정확도, robot motion capability 및 5 s deadline 아래에서 생산성이 사실상 사라졌다.
3. return speed 후보를 1.6 m/s까지 확대해도 known quick pilot에서 완료가 나오지 않았다.
4. 따라서 더 복잡한 F1/F2 selector를 학습해도 현재 candidate/supervisor 조합에 없는 완료 경로를 만들 수 없다.
5. 다음 변경은 selector 복잡도보다 실제 support를 정당하게 좁힐 새로운 독립 정보, 검증된 actuator/obstacle contract, 또는 안전하게 완료 가능한 다른 control candidate가 먼저 필요하다.

## 다음 단계 blocker

v0.12 설계에 따라 다음 중 하나가 실제 근거와 함께 확보되기 전에는 G3 이후를 release 연구로 진행하지 않는다.

- 실측·독립적으로 qualification된 obstacle motion class 또는 workcell access contract
- 실제 object/SLAM geometry가 현재 synthetic spherical support보다 더 좁은 deterministic support를 제공한다는 증거
- 실제 actuator qualification으로 더 빠른 안전 복귀 또는 다른 verified motion mode를 허용하는 근거
- global support를 유지하면서 완료 가능한 새로운 control trajectory와 complete-backup 증명
- sensor/processing latency를 실제 측정해 current support와 backup timing을 유의미하게 줄이는 결과

통계적 PHT/ABC score, learned confidence, future query expectation만으로 global envelope를 축소하지 않는다.

## 상태

- G0: COMPLETE
- G1 contract/regression implementation: COMPLETE for current software contract scope
- G2 quick feasibility: FAILED / BLOCKED_PRODUCTIVITY
- G3-G6: NOT STARTED BY DESIGN
- N1 native SLAM v0.12 new execution: NOT STARTED in this execution turn
- S1 original PHT/ABC live integration: NOT STARTED; synthetic contract only

