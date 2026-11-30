# Specialty 단일 결정 연결 검증

## 범위

`specialty_bridge.py`는 기존 인터페이스를 실제 planner와 물리 guard 호출에 연결하는 별도 구현이다. 동결된 v0.11 본 실험은 이 bridge를 사용하지 않는다. 원 PHT LSTM이나 실제 ABC detector를 실행하지 않았고, 실제 장비 개선이나 전체 rollout 성능을 측정하지 않았다. 본 실험의 55개 동결 소스와 앞서 저장한 `specialty.py`는 변경하지 않았다.

## 건강 예측 경로

`plan_one_decision`은 현재까지 완료되어 도착한 제동 기록으로 `HealthUtilitySurrogate`를 호출하고, 그 지연·평균 감속 예측을 복사한 forecast 설정의 `actuator_models`에만 넣는다. `rank_schedules`의 sampled monitor utility가 이 예측을 사용한다. nominal acceleration, speed profile, 전체 dwell, home, deadline은 그대로다.

실제 `guard_one_candidate`는 원래 물리 설정 객체와 전체 catalog를 받는다. 이 함수에는 health hint를 전달하는 인자가 없다. 승인한 경우 선언된 모든 catalog 모델이 검사됐는지 다시 확인한다. 반환은 다음 감독 주기까지의 제한된 시작 허가이며 실제 명령을 보내지 않는다. 전체 함수의 측정 시간이 예산을 넘으면 measured-watchdog 설정에서 허가를 폐기한다.

24개의 새 합성 parent에 healthy/worn 가상 측정을 각각 넣은 48번의 단일 결정에서 순서가 달라진 parent는 22개, 선택 후보가 달라진 parent는 20개였다. 시작 허가는 25개였고 모두 원래 4개 actuator 모델을 검사했다. 후보별 출발 시각·하강 속도·귀환 속도 변경은 `results/specialty_bridge_v1/candidate_changes.json`에 있다. 단일 결정의 순서 변경 자체가 완료율 향상이라는 뜻은 아니다.

사용한 모델은 최근 완료된 측정을 반환하는 합성 utility baseline이다. 건강한 측정은 지연 0.025s와 평균 감속 8m/s², 마모된 측정은 0.15s와 3m/s²였다. 이 평균 감속 값은 물리적 최소 감속의 증거가 아니다.

## 방향별 중심 오차 경로

기존 StateBounds는 장애물 중심의 위치를 제한한다. 따라서 bridge는 `GeometryRole.OBSTACLE_CENTER`와 0인 객체 extent만 허용한다. whole-body 점유나 0이 아닌 extent를 중심 거리 하한과 섞지 않고 명시적으로 거부한다. 기존 `DirectionalOccupancy`가 표현할 수 있는 whole-object 기능은 이 bridge에서 사용하지 않는다.

추가 하한을 사용할 때는 다음이 필요하다.

1. 독립적인 directional physical-support attestation.
2. 현재 base state의 전체 support fingerprint, 동일 object, task frame, model, map identity/revision을 묶는 외부 binding.
3. 전체 요구 horizon에 유효한 시각·좌표 변환 근거.
4. 물리 guard가 선언한 속도를 넘지 않는 이동 support.
5. 현재 두 support에 공통으로 들어가는 점의 확인.

조건을 충족하면 두 하한이 같은 장애물 중심에 대한 것임을 명시한 wrapper에서 최댓값을 사용한다. 어느 조건이 부족해도 원래 state를 반환한다. 실제 guard의 radius나 actuator catalog를 바꾸지 않는다. 증거 객체의 구조 검사는 물리적 사실이나 동일 object 대응을 코드로 증명하지 않는다.

별도의 bounded center fixture에서 base sphere 표현의 guard margin은 -0.1712327510m였다. 독립적인 synthetic center attestation을 적용한 방향별 표현은 +0.0678541862m였으며, 거부가 승인으로 바뀌었다. 같은 fixture에서 physical attestation을 제거하거나 occupied-body 역할을 전달하면 원래 거부와 원래 margin을 그대로 유지한다. 이 결과는 명시한 합성 support의 표현 개선이다.

## 검사

8개 unittest 메서드를 통과했다.

- Health 예측이 실제 guard 설정 객체나 catalog를 바꾸지 않음.
- 미래의 완료 제동 기록을 추가해도 현재 순위와 guard 결과가 같음.
- 물리 증거 누락, body/center 역할 불일치, binding 오류, 만료는 base state를 유지함.
- 다른 중심 또는 더 큰 미등록 이동 범위는 결합하지 않음.
- 3개 시각, 시각당 3,000개 같은 중심 support 표본과 30개 질의에서 하한 검사.
- 4개 actuator 모델과 12개 연속 장애물 경로의 조합 48개에서 실제 retreat clearance 검사.
- 오래된 base state를 추가 방향별 정보로 구제하지 않음.
- 전체 계산 예산 초과가 물리 guard 승인을 폐기함.

~~~bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m unittest workcell_r_v11.tests.test_specialty_bridge -v
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m workcell_r_v11.specialty_bridge --out workcell_r_v11/results/specialty_bridge_reproduction
~~~

결과와 source hash는 `results/specialty_bridge_v1/receipt.json`, 단일 결정 원자료는 `decisions.json`, 모든 승인에 대한 catalog 검사는 `approved_catalog_checks.json`에 있다.
