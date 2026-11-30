# Workcell-R v0.11

성능 개선을 구현하고, 고정한 v0.10과 같은 새 parent에서 비교하는 연구 버전이다. v0.8, v0.9, v0.10 소스와 원시 결과를 보존한다. 실제 장비 배포 승인을 나타내는 버전 번호가 아니다.

## 구현 범위

| 부분 | 추가한 기능 | 실제 동작 승인 조건 |
| --- | --- | --- |
| 계획 | 미래 monitor utility, 출발 구간, 절대 목표 유지, 조건부 재시도, 별도 복귀 속도 | 도착한 관측으로 실제 guard를 통과해야 함 |
| 거리 | 같은 support 교집합의 dual 거리 하한, 차단점만 refinement | 기존 물리 support 유지, 새 하한의 feasible witness와 수치 여유 필요 |
| 계산 | actuator catalog의 확정 거절 이후 계산 생략, 단계별 시간 기록 | 승인에는 전체 catalog 검사가 필요함 |
| 선택기 | baseline 대비 paired 차이, outcome과 일관된 비용, 보수적 결합 방식 | utility 예측으로 물리 support를 바꾸지 않음 |
| Query | deadline, passive stream, 새 내용, 비용을 반영하는 질의 gate | 별도 causal 가치 모델이 없으면 reuse |
| Specialty | 완료된 제동 기록의 이력 특징, 외부 고정 PHT 모델 adapter, ABC 방향별 support | 독립 물리 근거 없이 catalog나 점유 범위를 줄이지 않음 |
| SLAM | bounded decode worker, 불변 publication, 외부 anchor 등록 | 실제 producer qualification과 별도 좌표 오차 support 필요 |

새 controller 옵션은 기본적으로 꺼져 있다. `study.SPECS`에 실험할 조합을 명시했다. baseline 대비 단일 기능을 추가하는 ablation과 모든 기능을 합친 후보를 모두 보존한다. 학습 정책의 threshold는 selection 데이터에서 고정하고 calibration 이후 바꾸지 않는다.

## 재현 환경

Python 3.12와 `requirements.txt`의 NumPy, SciPy, pandas, scikit-learn, joblib, pytest 버전을 사용한다. 세 이전 package와 v11을 동일한 상위 디렉터리에 둔 다음 그 상위 디렉터리에서 실행한다.

```bash
python3 -m pip install -r workcell_r_v11/requirements.txt
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m pytest -q workcell_r_v11/tests
```

작은 통합 실행은 다음과 같다. 본 실험과 다른 seed namespace를 사용한다.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m workcell_r_v11.reproduce --out workcell_r_v11/results/new_smoke --smoke --workers 1
```

전체 재현은 먼저 본 protocol과 인증 표본 추가 protocol을 모두 등록한다. 이어 학습, selection, calibration, 초기 인증, test, 추가 인증을 수행한다. 별도 CPU 시간 실험은 병렬 실험이 끝난 후 실행한다.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python3 -m workcell_r_v11.reproduce --out workcell_r_v11/results/new_full --workers 3
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -m workcell_r_v11.verify --main workcell_r_v11/results/new_full/main --extension workcell_r_v11/results/new_full/certification_extension --out workcell_r_v11/results/new_full/verification --workers 3
```

기존 output을 덮어쓰지 않고 새 경로를 지정한다. 모델 직렬화나 통계 검사를 다시 실행하는 것과 새로운 독립 실험은 구분한다. 같은 seed로 재현한 결과는 새로운 독립 표본이 아니다.

## 평가 규칙

본 연구의 controller 시계는 20ms 예약을 조건으로 한다. 저장된 CPU 실행 시간을 실제 device의 deadline 보장으로 해석하지 않는다. `runtime_study.py`는 별도 측정 시계로 watchdog을 적용하고, 기록한 시계를 다시 주입했을 때 결정과 궤적이 같은지 확인한다.

손실은 이전과 동일하게 완료 0, defer 1, 안전한 중단 1.1, 실패 20에 사용 관측 수의 0.005배와 guard 횟수의 0.001배를 더한다. 사용 관측 참조 수는 실제 센서 취득 가격이 아니다. Query의 취득 비용은 별도 진단 열로만 더한다.

독립 단위는 parent다. 같은 parent의 여러 정책, runtime 반복, SLAM frame과 결정 grid를 독립 장면으로 세지 않는다. 보정은 선택된 비-defer population에 관한 통계적 비용 진단이다. completion, 물리 support 또는 개별 입력에 대한 안전 보장으로 사용하지 않는다.

인증의 정식 endpoint는 각 fit의 1,600개 결합 표본이다. 초기 800개 표본은 8개 서로 다른 domain와 case 집단에 필요한 최소 실행 수를 동시에 충족할 수 없어 진단 결과로만 남겼다. 추가 표본 800개는 초기 인증이나 최종 test 결과가 저장되기 전에 표본 수 산술만으로 고정했다. 세 fit과 8개 후보에 family delta 0.05를 배분하며, 결과를 본 뒤 추가로 표본 수를 선택하지 않는다.

## 실제 측정이 필요한 부분

실제 로봇 제동 데이터, 원 PHT LSTM 학습 및 추론, 실제 ABC detector 결과, workcell anchor 측정, 휴대전화 실행은 포함하지 않는다. Specialty fixture의 합성 결과를 실제 장비 성능으로 표시하지 않는다.

SLAM의 C++ queue는 컴파일하여 시험했다. 실제 ORB source에 맞춘 producer patch와 native runner를 제공하지만 전체 native 빌드, vocabulary, 원본 RGB-D 이미지가 현재 패키지에 없어서 새 native 실행은 수행하지 않았다. 기존 두 TUM 장면의 service-time 기록을 이용한 큐 가상 실험은 새로운 ATE/RPE 측정이 아니다. 자세한 상태와 재현 명령은 `real_slam/README.md`에 있다.

## 주요 결과 경로

| 경로 | 내용 |
| --- | --- |
| `results/locked_v11` | 동결 본 실험, 모델, 원시 결과, 모든 test 궤적 |
| `results/certification_extension_v1` | 사전 고정 추가 인증 및 결합 endpoint |
| `results/measured_runtime_v1` | 측정 watchdog, 반복, 같은 시계 재현 |
| `results/query_diagnostics_v1` | 대기·단일 fresh packet·cache revision 효과 분리 |
| `results/geometry_diagnostic_v2` | 기존 support와 동일한 거리 하한 진단 |
| `results/specialty_fixture_v1` | session 분리 건강 이력과 joint 3D fixture |
| `results/verification_v2` | 독립 궤적 재계산과 출처·분리·선택 검증 |
| `results/analysis_v1` | 표본 단위를 유지한 결과 표와 paired 차이 |
| `real_slam/results/implementation_verification.json` | SLAM 구현 검증과 미완료 native 상태 |

개발 중의 실패, 수정 전 결과, 불완전한 preflight도 보존한다. 권위 있는 최종 결과와 개발 기록의 구분은 최상위 한국어 보고서에 명시한다.
