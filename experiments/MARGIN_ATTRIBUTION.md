# 정식 G2의 최초 거리 거부 분석

개발 진단 `v0.12-g2-known-margin-attribution-v1`은 `v0.12-g2-global`의 nominal 200개와 joint_shift 200개를 사용했다. 동일한 400개 parent에 F0와 FEXP를 각각 재생했다. 동결 CSV의 모든 결과 열을 비교했고, 실수형 두 열은 절대 오차 1e-10 이내로 검사했다. 800개 행이 일치했다. 범위 밖 parent는 이 분석에서 제외했다.

## 거부가 발생한 위치

두 정책 모두 400개를 시작해 전부 안전 중단했다. 완료·실패·보류는 각각 0개였다. 전체 및 시작 parent 대비 실패율은 모두 0%였다. 최초 실제 거리 거부는 800개 행 모두 출발 후 감시 단계의 `clearance_bound`였다. 최초 거부 판단 시각 중앙값은 F0 0.5745초, FEXP 0.5753초였다. 원시 기록은 판단 시각과 중단 명령 시각, 액추에이터 적용 시각을 구분한다.

원래 거부를 결정한 액추에이터의 거리 여유 중앙값은 두 정책 모두 −4.723 mm였다. 같은 후보에서 네 모델을 전부 평가한 최솟값의 중앙값은 −94.010 mm였다. 허용 문턱은 +5 mm다. 이 여유는 0.4 m 이격거리를 뺀 계산 하한이다. 시뮬레이션에서 관측한 실제 침범 거리를 나타내지 않는다.

| 지연 / 후퇴 감속 | 해당 모델만 검사할 때 통과한 F0 / 400 | FEXP / 400 |
|---|---:|---:|
| 0.04 s / 8 m/s² | 122 | 126 |
| 0.10 s / 8 m/s² | 23 | 23 |
| 0.04 s / 4 m/s² | 20 | 24 |
| 0.10 s / 4 m/s² | 0 | 0 |

0.10 s / 4 m/s² 모델이 800개 최초 거부 모두에서 가장 낮은 여유를 보였다. 이 관찰의 범위는 해당 시각·궤적·관측이다. 정식 제어기는 계속해서 네 모델을 모두 고려한다.

## 같은 판단에서 바꾼 가정

각 행은 고정된 시각과 후보에서 최초 검사 한 번이 +5 mm를 넘거나 같아진 parent 수를 나타낸다. 괄호 안은 해당 정책의 정식 전체 카탈로그 최솟값 대비 대응 여유 차이의 중앙값이다. 모든 조합을 직접 계산했다. 단일 변경의 차이를 합산해 결합 조건의 효과를 추정하지 않았다.

| 진단 조건 | F0 / 400 (mm) | FEXP / 400 (mm) |
|---|---:|---:|
| 정식 조건 | 0 (0) | 0 (0) |
| M · 속도·가속도 상한 2.5 m/s, 8 m/s² | 72 (+3.74) | 75 (+3.74) |
| A · 0.04 s / 8 m/s² 모델 한 개 | 122 (+89.29) | 126 (+89.29) |
| T · 계획 5 ms, 감시 주기 50 ms | 34 (+66.80) | 40 (+66.80) |
| S · 추가 센서 반경 절반 | 0 (0) | 0 (0) |
| 동일한 지지집합에서 기하 하한 정밀화 확대 | 0 (0) | 0 (0) |
| 합성 지도 오차 항 제거 | 0 (0) | 0 (0) |
| M+A | 235 (+100.90) | 238 (+101.12) |
| M+A+T | 400 (+194.17) | 400 (+200.52) |
| M+A+S+T | 400 (+204.34) | 400 (+211.29) |

M+A+T는 이 첫 검사를 모든 사례에서 통과시켰다. 이 계산은 이후의 감시, 전체 체류, 후퇴 및 원위치 복귀를 진행하지 않는다. 동결 정식 완료는 두 정책 모두 0/400이다. 별도 parent에서 전 과정을 실행한 기존 개발 반사실 실험의 완료는 MA-T 72/400, MAST 76/400이었다. 여기서 물리 가정을 완화할 실측 자격이나 새 궤적의 성공 가능성은 판정할 수 없다.

## 재구성과 측정 범위

- 정식 속도·가속도 상한은 4 m/s·16 m/s², 액추에이터는 위 표의 네 모델, 추가 센서 반경은 0.0606217783 m다. 계획 예약 시간 20 ms, 감시 주기 100 ms, 기한 5 s, 전체 체류 및 원위치 복귀를 적용했다.
- 각 사건에는 원래 판단, 궤적 계수와 해시, 실제 사용된 관측의 ID·위치·포착 시각·도착 시각·지도 버전·불확실성 항을 저장했다. 과거 시각에 미래 관측을 추가하지 않았다. 분석은 원래 상태를 재구성해 원래 제어기의 반환값과 대조하고, 모든 모델의 후퇴 완료 경로를 다시 검사한다.
- 운동·센서·지도 가정을 바꿀 때는 같은 패킷에서 속도 불확실성과 관측 일관성을 다시 계산했다. 기하 조건은 물리 가정을 유지하고 공간 하한 정밀화 반복을 4회에서 12회로, 대상 점 상한을 32개에서 128개로 바꿨다. 지도 조건은 관측 위치·시각·잔여 센서 오차를 유지하고 합성 지도 오차와 그 상관 항을 0으로 둔 민감도 분석이다. 기준선에 없는 별도 실기 작업 좌표계 바인딩, 재계산 타임스탬프, 명시적 permit 만료 기록은 추정하지 않았다. 거부 판단은 새 permit을 발행하지 않는다.
- 타이밍 조건은 같은 판단 시각에서 후퇴 명령까지의 검사 창 `2 × 계획 시간 + 감시 주기`를 바꾼다. 반사실 판단은 원래 정책으로 전달되지 않는다. 원래 정책의 시계는 예약 시간 모델을 사용한다.

| Windows 재생 계측, 14개 워커 | F0 | FEXP |
|---|---:|---:|
| 참조 관측 수 합계 | 17,403 | 19,098 |
| 판단 기록 수 | 5,658 | 6,365 |
| 판단 소요 시간 p50 / p95 / p99 (ms) | 40.96 / 85.17 / 99.88 | 83.21 / 141.44 / 166.92 |
| 실측 20 ms 초과 횟수 | 4,726 | 5,615 |

관측 수는 parent 내부에서 서로 다른 capture ID를 센 뒤 정책별로 합산했다. 판단 기록 수에는 시작·대기·감시가 포함된다. 예약 시간 모델에서 강제된 watchdog 중단은 0회다. 위 시간은 14개 워커가 동시에 수행한 계측 재생의 경과 시간이다. 선택기는 실행하지 않아 선택기 시간 분위수와 마감 초과율은 해당하지 않는다.

## 결과 확인

원본은 [정식 행](../baselines/v0.12_g2_extended/results/g2_feasibility_formal/feasibility_rows.csv), 검증 기준은 [동결 바이트 해시](../baselines/v0.12_g2_extended/verification/portable_result_verification.json)다. [이번 검증 영수증](receipts/g2-known-margin-attribution-v1.json)에 결과 파일의 SHA-256, 분모, 정책별 계측치와 비교표를 기록했다. 재생 데이터와 대응 여유 표는 이 작업공간의 `experiment_runs/margin-attribution/`에 보관한다.

기존 결과는 아래 명령으로 검증한다. Python은 저장소의 등록된 가상환경을 사용한다.

```powershell
$run = 'experiment_runs/margin-attribution'
python experiments/verify_margin_rejections.py --replay "$run/known-replay.jsonl" --margins "$run/paired-margins.csv" --receipt experiments/receipts/g2-known-margin-attribution-v1.json
```

새 재생은 새 출력 디렉터리를 사용한다. 매번 측정 시간이 달라지므로 새 영수증을 발급한다.

```powershell
$run = 'experiment_runs/margin-attribution-repeat'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
python experiments/capture_margin_rejections.py --workers 14 --output "$run/known-replay.jsonl"
python experiments/analyze_margin_rejections.py --workers 14 --replay "$run/known-replay.jsonl" --output "$run/paired-margins.csv"
python experiments/verify_margin_rejections.py --replay "$run/known-replay.jsonl" --margins "$run/paired-margins.csv" --receipt "$run/verification.json" --write
```
