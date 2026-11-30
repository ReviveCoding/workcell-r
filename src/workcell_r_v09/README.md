# Workcell-R v0.9

2026-11-26 구현, 등록 실험, 실패 진단, 실제 영상 SLAM 및 재현 자료.

주요 결과와 채택 판단은 `Workcell_R_v09_Development_Report_KO_2026-11-26.md`에 있다. 실제 영상 SLAM의 별도 설명은 `real_slam/README.md`를 따른다. 합성 제어 결과, 공유 호스트에서 측정한 실행 시간, 실제 TUM 영상 결과는 서로 다른 평가 축이다.

## 1. 압축 해제 후 준비

패키지는 원본 `Workcell_R_v08_Experiments_2026-11-25.zip`을 그대로 포함한다. 중복 저장을 피하기 위해 그 안의 v0.8, v0.7, pilot 파일은 아래 명령으로 한 번 복원한다. 기존 파일이 다르면 중단하고 덮어쓰지 않는다. 아래 명령은 패키지를 푼 최상위 디렉터리에서 실행한다.

```bash
python3 workcell_r_v09/verify_package.py
python3 workcell_r_v09/prepare_baseline.py
python3 -m pip install -r workcell_r_v09/requirements.txt
```

실행에 사용한 Python은 3.12.14다. Python 패키지 버전은 requirements.txt에 고정했다. ORB-SLAM3의 C++ 의존성, 원 데이터 다운로드, 빌드 패치는 `real_slam` 설명과 manifest에 따로 기록했다. 큰 외부 소스와 빌드 바이너리, TUM 원 영상은 전달 ZIP에 중복 포함하지 않는다.

## 2. 저장된 결과 검증

```bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
python3 -m workcell_r_v09.verify_v09 \
  --out workcell_r_v09/results/locked_v09 \
  --diagnostics workcell_r_v09/results/locked_diagnostics \
  --runtime workcell_r_v09/results/measured_runtime \
  --slam workcell_r_v09/real_slam/results \
  --report verification_v09_rerun.json
```

위 검증은 결과를 다시 학습하거나 정책을 바꾸지 않는다. 소스와 모델 hash, 단계별 parent 분리, 원시 비용, 선택, 인증, 집계와 저장된 독립 기하 감사 자료를 대조한다. bootstrap 구간의 양 끝을 다시 생성하는 검증은 아니다. 검증 기록은 패키지 밖의 새 파일 verification_v09_rerun.json에 쓴다. 같은 경로의 기록이 이미 있으면 덮어쓰지 않고 중단하므로 다음 검증에는 다른 이름을 지정한다.

```bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
python3 -m unittest workcell_r_v09.test_controller \
  workcell_r_v09.test_diagnostics workcell_r_v09.test_observability
```

## 3. 별도 디렉터리에서 재실행

새 실행은 반드시 새 출력 디렉터리를 사용한다. 저장된 최종 평가를 보고 새로운 임계값을 맞춘 뒤 같은 평가 표본을 새 검증 자료라고 부르지 않는다. 아래는 전달한 고정 소스의 재현 명령이며, 새로운 과학적 holdout을 만드는 명령이 아니다.

```bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
python3 -m workcell_r_v09.study --out rerun_v09_main --workers 3

PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
python3 -m workcell_r_v09.diagnostic_study \
  --protocol rerun_v09_main/protocol.json --out rerun_v09_diagnostics

PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
python3 -m workcell_r_v09.runtime_study \
  --main-out rerun_v09_main --out rerun_v09_runtime --per-domain 40

PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
python3 -m workcell_r_v09.analyze_results \
  --main-out rerun_v09_main --out rerun_v09_analysis \
  --diagnostics rerun_v09_diagnostics --runtime rerun_v09_runtime \
  --slam workcell_r_v09/real_slam/results
```

공유 호스트에서 실측한 지연에 따라 행동을 바꾸는 runtime 연구는 다른 실행에서 같은 결과를 보장하지 않는다. 저장된 결정별 시간을 주입한 exact replay는 해당 기록의 재현이며, 새로운 실행 시간 측정과 구분한다. 실제 ORB-SLAM3도 멀티스레드 처리와 호스트 부하 때문에 모든 숫자가 비트 단위로 재현되는 것으로 가정하지 않는다.

## 4. 주요 파일

| 경로 | 내용 |
|---|---|
| `controller.py`, `state_bounds.py` | 공동 지도 오차, 속도·가속도 집합, 연속 감독, 대기·저속·재시도, 계산 시간과 퇴피 |
| `control_design.md` | 수학적 범위, 시간 순서, 구현 한계 |
| `selection.py` | HGB 및 GP 비용 기반 제어 구성 선택 |
| `certification_v09.py` | 모든 필수 위험·완료·비용 조건을 함께 검사하는 정책 인증 |
| `diagnostics.py`, `observability.py` | 응답 내용과 시간의 대조, 장비 개입, 동일 과거·다른 미래 구성 |
| `diagnostics_design.md` | 진단의 인과적 비교 범위와 인증 설계 |
| `results/locked_v09/protocol.json` | 최종 소스 10개, 표본, 비용, 후보군, 기준선과 시간 모형의 등록 |
| `results/locked_v09/run_*` | 분리된 학습·보정·선택·인증·평가 자료, 모델과 결정별 실측 시간 |
| `results/locked_v09/test_outcomes.csv` | 3,000개 최종 parent에 대한 36,000개 정책 결과 |
| `results/locked_v09/paired_comparisons.csv` | 같은 parent를 사용한 탐색적 차이와 구간 |
| `results/locked_diagnostics` | 별도로 등록한 원인 분리 연구 5종 |
| `results/measured_runtime` | 실제 계산 지연과 모형 watchdog을 연결한 연구 |
| `results/analysis_v09/report_data.json` | 원시 결과를 다시 읽고 입력 hash를 보존한 보고서 근거 |
| `real_slam/results` | 실제 영상 8회와 별도 가림 2회, 온라인 포즈 및 최종 궤적 |
| `development_separation.json` | 개발 자료와 최종 parent ID의 분리 |
| `results/development_*` | 보존한 개발 smoke 자료, 최종 성능 표본에 포함하지 않음 |
| `MANIFEST.json` | 전달 파일의 크기와 SHA256 |

## 5. 해석에 필요한 계약

본 실험은 매 결정마다 20 ms 계산 시간을 물리 시계에 예약하지만 실측 초과가 정책을 바꾸지는 않는 조건부 모형이다. 측정 시간에 따른 timeout 행동은 별도 runtime 연구에서만 평가한다. 실제 하드웨어 watchdog이나 휴대폰 배포를 구현했다는 뜻이 아니다.

모든 주 실험 정책은 reuse 관측을 사용한다. 학습기는 새 촬영 요청의 가치를 선택하는 것이 아니라 전체 제어 구성을 선택한다. GP의 비용 불확실성과 보정된 비용 상한은 물리적 안전 오차 경계가 아니다. 실제 detector ABC, PHT LSTM 및 GP-MILP 결합은 원래 방법 그대로 재현하지 않았다.

원시 CSV의 parent ID는 2의 53제곱보다 클 수 있다. 정수로 읽어야 한다. 다음처럼 사용하며, 식별자를 부동소수점으로 바꾸지 않는다.

```python
import pandas as pd
rows = pd.read_csv('workcell_r_v09/results/locked_v09/test_outcomes.csv',
                   dtype={'parent': 'int64'})
```

정책 행, 프레임, 감독 결정과 parent 에피소드의 분모는 다르다. 최종 연구의 독립 단위는 parent이고, 같은 parent의 정책 결과는 짝을 이룬다. 독립 난수로 생성된 합성 환경의 평가가 실제 작업장 모집단을 대표한다는 주장은 하지 않는다.
