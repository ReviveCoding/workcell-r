# Workcell-R v0.11: 거리 하한과 specialty 연결부

## 구현 범위와 결과 판정

v0.10의 물리 support와 원본 코드를 보존하고 v0.11에 두 경로를 추가했다. 첫째는 같은 관측 ball 교집합과 높이 slab에서 더 강한 거리 하한을 계산하는 선택 기능이다. 둘째는 사용자의 건강 상태·시간 표현과 위치 보정 연구를 실제 지연·감속 및 3차원 점유 모델에 연결할 수 있는 인과적 자료 계약이다. 실제 PHT LSTM, 실제 ABC detector, 로봇 브레이크 자료는 이번 실행에 포함되지 않았다.

거리 계산은 수학적 하한을 구현하고 독립 수치해 및 알려진 해로 검증했다. 그러나 점별 거리 하한의 향상을 작업 완료율 향상으로 바꾸어 주장하지 않는다. 작은 오차 하한 개선이 전체 계획에 어떤 영향을 주는지는 별도 제어 ablation의 결과로 판단한다.

## 1. 같은 support의 거리 하한

### 계산 문제

로봇 위치를 p, 각 관측으로 구성한 외부 ball을 B(c_i,r_i), 장애물 높이 범위를 |x_z| <= s라고 하면 목적은 다음과 같다.

\[
d^2=\min_x \|x-p\|^2,\quad
\|x-c_i\|^2\le r_i^2,\quad x_z\le s,\quad -x_z\le s.
\]

v0.10은 각 ball과 slab/cylinder 조합에서 구한 하한의 최댓값을 사용한다. v0.11은 그 값에 다음 dual 하한을 추가한다. 모든 lambda_i, mu_plus, mu_minus는 음수가 아니다.

\[
a=1+\sum_i\lambda_i,\qquad
b=p+\sum_i\lambda_i c_i-\frac{\mu_+-\mu_-}{2}e_z,
\]

\[
g=\|p\|^2+\sum_i\lambda_i(\|c_i\|^2-r_i^2)
 -s(\mu_++\mu_-)-\frac{\|b\|^2}{a}.
\]

Lagrange weak duality에 의해 어떤 음이 아닌 multiplier 조합도 g <= d²를 만족한다. 따라서 sqrt(max(0,g))는 최적화가 충분히 수렴하지 않아도 유효한 실수 연산 하한이다. 이 원리는 [Boyd와 Vandenberghe의 Convex Optimization](https://web.stanford.edu/~boyd/cvxbook/)의 Lagrange duality에 근거한다.

각 ball multiplier의 좌표 갱신은 나머지 multiplier를 고정한 정확한 1차원 최적해를 사용한다. a_i=a-lambda_i, b_i=b-lambda_i c_i라고 하면 다음 값을 사용한다.

\[
\lambda_i\leftarrow\max\left(0,\frac{\|b_i-a_i c_i\|}{r_i}-a_i\right).
\]

mu 좌표도 같은 방식의 폐형식 해를 사용한다. 반복 횟수는 기본 4회, 한 호출에서 거리 기준을 막는 점은 최대 32개로 제한한다. 제한은 해의 정밀도를 바꾸며 물리 support를 줄이지 않는다. 실제 값은 long double로 재계산하고 항의 절댓값에 비례한 binary64 오차 여유를 뺀다. 이는 통상적인 부동소수점 연산을 가정한 분석적 하한이며, directed rounding이나 정형 검증을 완료했다는 뜻은 아니다.

최적화 과정에서 얻는 primal 점은 거리의 상한이 될 수 있다. 이 점을 이동 허가에 사용하지 않는다. 반환값은 기존 v0.10 하한과 dual 값 중 큰 값이다.

### 빈 교집합과 검증하지 못한 교집합

서로 떨어진 두 ball, 또는 slab와 떨어진 ball은 교집합이 비었다는 충분조건으로 검출하며 거부한다. 일반적인 모든 빈 교집합을 판정하는 완전한 feasibility solver는 구현하지 않았다.

새로운 dual 개선은 모든 제약 내부에 놓인 점을 별도 계산으로 확인한 경우에만 적용한다. cyclic projection은 그 점을 찾는 절차이며, 성공 여부는 다시 계산한 모든 제약의 여유로 검사한다. 점을 찾지 못했어도 빈 교집합이라고 단정하지 않는다. 매우 얇은 교집합, 접하는 ball, 0인 오차 반경은 기존 하한을 그대로 사용한다. 새로운 허가는 생기지 않는다.

기준을 이미 만족하는 비차단 점에는 이 탐색을 수행하지 않는다. 해당 점은 v0.10 하한 그대로다. 현재 상태의 충분한 빈 교집합 검사는 상태 생성 후 별도로 유지한다. 미래 점의 미검출 불일치에 대해서는 기존 물리 support 가정 이상의 주장을 하지 않는다.

### 점별 진단 결과

`results/geometry_diagnostic_v2`는 36개의 새 합성 parent, 180개 상태, 3,600개 점을 사용한다. nominal, joint_shift, out_of_bounds에서 각각 12개 parent를 사용했다. 이는 제어 정책의 독립 final test와 다른 진단이다.

| 항목 | 결과 |
|---|---:|
| 전체 점 | 3,600 |
| 선택하여 refinement한 점 | 1,799 |
| 기존 하한 그대로인 비차단 점 | 1,801 |
| 하한이 1e-10m보다 커진 점 | 209 |
| 전체 유한 점의 평균 하한 증가 | 0.0001442304m |
| 최대 하한 증가 | 0.0345625591m |
| 실제 장애물이 선언 support 안에 있는 검증 점 | 3,580 |
| 그 점에서 하한이 실제 거리보다 큰 위반 | 0 |
| 호출 지연 p50 | 약 1.514ms |
| 호출 지연 p95 | 약 2.744ms |
| 호출 지연 p99 | 약 3.395ms |

선언 support 밖에 있던 20개 점을 하한 보장 검증의 분모에 포함하지 않았다. 시간 측정은 공유 CPU의 실행값이며 하드웨어 실시간 한계가 아니다. 비차단점 계산을 줄인 수정 전 진단도 `geometry_diagnostic_v1`에 보존했다. 두 실행의 거리 값은 같지만 지연 분산이 있으므로 그 수정의 속도 향상을 확정하지 않았다.

해가 알려진 반지름 1m의 두 ball, 중심 x=+-0.8m, 질의점 (0,1,0) 예제에서는 기존 하한 0.2806248475m가 0.3999999996m로 개선된다. 실제 거리는 0.4m이다. 실제 시나리오의 평균 개선은 이 구성 예제보다 훨씬 작았다.

## 2. PHT를 위한 실제 지연·감속 자료 계약

`BrakeMeasurement`는 session, parent, sample 식별자와 명령 시각, 제동 시작, 정지 완료, 측정 이용 가능 시각을 분리한다. 하중, 온도, 시작 속도, 사용량 counter를 기록한다. 현재 시점보다 늦게 이용 가능한 정지 결과는 특징에 포함하지 않는다. 각 학습 target에 대한 특징도 해당 명령 시점에 생성하므로 자기 target을 특징으로 읽지 않는다.

지연 target은 제동 시작 시각에서 명령 시각을 뺀 값이다. 감속 target은 제동 구간의 평균 속도 감소율이다. 평균 감속 추정은 정지 전체 구간에 적용되는 물리적 최소 감속과 다르다. 이 출력으로 물리 catalog를 좁힐 수 없다.

인과적 특징은 현재 하중·온도·속도, 사용량 counter, 세션 경과 시간, 최근 완료된 측정, EWMA, 변화율, 누적 관측 사용량을 포함한다. `HealthUtilitySurrogate`는 고정된 외부 predictor를 연결할 수 있으며 출력에 utility-only 범위를 명시한다. PHT 원 논문은 관측·운영 순서와 물리 건강 시간을 구분하고, 감각 자료에서 건강 시간 표현을 학습하여 RUL을 추정한다. 이번 사용량 특징과 ridge 모델은 그 LSTM의 재현이 아니다. 원 연구의 검증 대상은 배터리와 C-MAPSS이며 로봇 제동 성능으로 옮겨 쓰지 않는다. [Bae와 Xi, RESS 2022, 108717](https://doi.org/10.1016/j.ress.2022.108717).

학습·보정·검증 경계에서 session과 parent가 겹치면 오류를 낸다. 같은 장비 session의 연속 stop을 독립적인 수백 개 calibration 단위로 세지 않는다.

### 합성 자료 비교

`results/specialty_fixture_v1`에 26개 합성 session과 1,040개 stop을 저장했다. 학습은 16개 session/640개 stop, 보정은 4개/160개, 검증은 6개/240개다. 합성 사용량 counter는 관측 가능한 stop 번호이며 생성기의 잠재 건강 상태를 특징으로 공급하지 않는다.

| 예측기 | 지연 MAE | 평균 감속 MAE |
|---|---:|---:|
| 최근 측정 재사용 | 7.201ms | 0.5601m/s² |
| 과거 측정 EWMA | 6.346ms | 0.4988m/s² |
| 현재 하중·온도·속도 ridge | 4.029ms | 0.2777m/s² |
| 인과적 건강·이력 특징 ridge | 3.152ms | 0.2041m/s² |

이 숫자는 합성 생성기에서 시간·이력 특징을 연결할 수 있음을 확인한다. 실제 PHT나 브레이크의 성능 증가율로 사용하면 안 된다. 95% session 단위 split-conformal 보정은 독립 calibration session이 4개라서 필요한 순위가 5이며 비유한 결과를 반환한다. 160개 stop을 독립 표본으로 잘못 세어 유한 구간을 만들지 않았다.

## 3. ABC를 위한 방향별 3차원 점유

`calibrate_joint_directional_residuals`는 학습에서 미리 고정한 shape L에 대해 ||L^-1(y-x)|| 하나를 각 독립 parent의 score로 계산한다. 단일 다변량 score로 3차원 잔여 오차를 보정한다. 각 축의 개별 coverage를 곱해 joint coverage로 주장하지 않는다. shape fitting parent도 calibration과 분리한다.

`DirectionalOccupancy`는 다음의 Minkowski 합을 표현한다.

1. 방향이 있는 객체 extent box.
2. 물리적으로 별도 확인한 residual ellipsoid.
3. 깊이 축의 오차 segment.
4. 좌표 변환 오차와 관측 후 이동량을 포함한 ball.

질의 방향 n에서 support 함수를 계산하고, 질의점과 그 supporting plane 사이의 거리를 하한으로 사용한다. 로봇과 장애물의 전체 상대 위치가 필요한 제어 경로에 이 객체를 연결할 수 있다. 기존 sphere-only 관측을 위한 보수적 outer sphere 변환도 제공한다.

좌표 변환의 회전 오차는 중심까지의 거리뿐 아니라 객체 extent, residual support, 깊이 오차의 크기까지 포함해서 증가시킨다. map identity, revision, source frame, transform 시각, 전체 요구 horizon도 검사한다. 별도의 physical attestation이 없으면 통계적 q가 작아도 기존 Observation을 그대로 반환하고 `accepted=False`로 기록한다. 통계적 calibration은 물리 증거를 만들지 않는다. synthetic attestation은 기본 live 설정에서 거부된다.

독립된 합성 residual calibration 200개와 test 200개에서 joint 3D coverage는 192/200=96%였다. 목표는 95%였지만 이 한 번의 coverage가 실세계 coverage 또는 개별 장면의 물리 support를 증명하지 않는다. 별도 bounded Minkowski fixture의 방향별 하한과 outer sphere 하한을 비교한 결과는 summary의 `directional_same_physical_support_fixture`에 저장했다. 이 bounded fixture와 Gaussian residual calibration은 서로 다른 증거다.

## 검증과 재현

13개의 unittest 메서드에 80개 무작위 convex solver 비교, 해가 알려진 lens, tangent/0-error/작은 반경/큰 좌표/비유한 입력, 32개 점 계산 예산, dataclass invalidation, 미래 자료 변경 불변성, 자기 target 누출 방지, session 누출 거부, physical evidence 없는 shrink 거부, 시간 horizon, 5,000개 Minkowski 표본에 대한 40개 거리 질의를 포함한다.

~~~bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m unittest workcell_r_v11.tests.test_geometry_v11 workcell_r_v11.tests.test_specialty_v11 -v
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m workcell_r_v11.geometry --out workcell_r_v11/results/geometry_reproduction
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m workcell_r_v11.specialty --out workcell_r_v11/results/specialty_reproduction
~~~

실제 추가 증거가 필요한 부분은 measured braking session, 고정된 원 PHT 모델, 실제 ABC 교정 output과 독립 3D 정답, 그리고 전체 horizon에 유효한 physical support다. 자료가 없는 상태에서 그 부분을 구현 완료 또는 실증 완료로 표시하지 않는다.
