# Workcell-R 후속 연구 결과

기준일: 2026년 11월 30일, America/New_York.
출발 소스: `4212a6c87674e5a82e7d34fdf6619f095f94f29e`.
통합 브랜치: `checkpoint/continuation-20261130`.
최종 커밋과 파일 해시는 체크포인트의 `checkpoint_receipt.json`을 기준으로 한다.

## 1. 판정

| 작업 | 이번 결과 | 남은 자격 조건 |
|---|---|---|
| Native SLAM | capture identity 수정, 실제 지도 전환 회귀와 60/60 비교 실행·원시 감사 완료 | 전체 ORB map writer 동시성 검증과 물리 작업 좌표 연결 |
| 작업 진입·복귀 제어 | 인과적 brake/hold/resume 구현·평가, known pilot 0/16 완료 | 알려진 조건에서 생산성을 확보한 전 구간 허가 후보 |
| 계산 최적화·시간 검증 | 동일한 결정에서 제어 p95 216.536ms → 143.768ms | 20ms 조건과 실제 전달·제동 시간 근거 |
| 재현 체크포인트 | 소스·등록·원시 결과·실패 기록·검증·복구 절차 통합 | 실험별 등록 커밋 및 외부 입력 조건을 지켜 재현 |

현재 후보는 정식 global G2 통과 후보가 아니다. 새 제어의 정식 후속
평가와 F1/F2 선택기 작업은 실행하지 않았고 final-test 데이터도 사용하지
않았다. 기존 기준 결과인 F0 0/400, FEXP 0/400은 그대로 유지된다.

## 2. 유지한 물리·평가 계약

장애물 속도 4m/s, 가속도 16m/s², 전체 센서 팽창, 0.4m clearance와
0.005m 추가 여유, 전체 dwell, 5초 이내 정지 상태의 home 복귀를 유지했다.
작동기 지연·감속도 조합은 `(0.04,8)`, `(0.10,8)`, `(0.04,4)`,
`(0.10,4)` 네 가지를 모두 사용했다. 학습 점수나 실제 미래 궤적을 온라인
허가의 물리 범위 축소 근거로 사용하지 않았다.

새 결과의 분모는 서로 다르다. 제어 pilot은 known 16개와 범위 밖 4개,
계산 시간 평가는 별도 12개 parent, Native는 독립 장면 2개에 대한 반복
실행이다. 정책 행, 결정 시점, 반복 실행을 독립 환경 수로 합산하지 않는다.

## 3. Native SLAM

### 원인과 수정

기존 `Tracking::Track`의 종료 시 publication이 `mCurrentFrame`의 ID와
timestamp를 다시 읽었다. 지도 전환 시 `CreateMapInAtlas`가 이 객체를
기본 `Frame()`으로 교체하므로, 입력 요청과 publication의 capture identity가
달라질 수 있었다. 기본 프레임의 초기화되지 않은 identity를 읽는 문제도
있었다.

수정은 Track 진입 시 입력 ID와 timestamp를 보존한다. 프레임 교체 후에는
현재 프레임의 identity를 읽지 않고 pose를 무효로 기록한다. 유효 pose는
입력 identity, 현재 map, source map lock과 reference keyframe 조건을 함께
만족해야 한다. 기존 capture mismatch 검사를 제거하지 않았고, sequence와
유효 pose의 map 일관성 검사도 추가했다.

이전에 실패한 `fr2_desk`, 2초 blackout, synchronous FIFO 회귀에서는
577/577 입력, 유효 pose 485개, 프레임 교체 1회와 map 전환 1회를 기록하고
return code 0으로 종료했다. CSV와 immutable packet의 capture, frame,
sequence, pose, clock, 파일 해시를 재검산했다.

### 전체 비교 결과

독립 장면 2개, blackout 0·0.5·2초, queue/decode 구성 5개, 반복 2회의
전체 60개 실행이 return code 0으로 종료했다. 이전에 중단됐던 26번째
조건도 포함된다. 60개 원시 감사와 GT scoring을 마쳤으며 등록 소스와
runtime 해시가 모두 일치했다.

| FIFO 비교 | Synchronous decode | Asynchronous decode |
|---|---:|---:|
| 비교 실행 수 | 12 | 12 |
| 처리 입력 / 전체 입력 | 7,026 / 7,026 | 7,026 / 7,026 |
| 버린 입력 | 0 | 0 |
| 평균 fresh-valid decision 비율 | 64.2708% | 94.3125% |
| 실행별 publication age p95의 중앙값 | 404.240ms | 49.472ms |

평균 fresh-valid 비율 차이는 30.0417%p다. Async latest와 async fresh_gap의
평균은 각각 94.5208%, 94.6042%였다. 이 작은 차이만으로 보편적인 최적
정책을 선정하지 않았다. 해당 수치는 장면·장애·반복별 기술 통계이며, 독립
환경 60개의 성능 추정으로 해석하지 않는다. 전체 queue/decode 구성의
정확도·drop·복구 비교는 Native 상세 보고서와 JSON에 보존했다.

지도 전환 전후의 좌표를 하나의 좌표계처럼 합쳐 오차를 계산하지 않는다.
ATE와 RPE는 관측된 map segment별로 평가하고, RPE 쌍은 map segment를
넘지 않는다. segment별 정렬은 실제 지도 간 translation·rotation drift를
숨길 수 있으므로 reset 수, segment 수, coverage를 함께 확인해야 한다.
정확도 평가용 사후 SE(3) 정렬은 물리 작업 좌표 연결이 아니다.

모든 원시 파일과 성공·실패 이력은 보존했다. 이전 binary의 25회 완료
결과를 수정 binary의 비교 결과에 섞지 않았다. Native replay는 공유
host에서 실행됐으며 짧은 제어 진단·검증과 겹친 시각을 별도 기록했다.
이는 실제 작업 장비의 실시간 자격 근거가 아니다.

상세 근거: [Native 보고서](NATIVE_CONTINUATION_20261130.md),
`experiment_runs/native-regression-20261130/`,
`experiment_runs/native-matrix-20261130/`.

## 4. 전체 작업 허가를 위한 제어 연구

### 구현과 등록된 평가

새 controller는 이미 실행된 prefix의 위치·속도를 유지하면서 이후 경로를
다시 계획한다. 즉시 작업 진입이 거절되면 실제 감속과 0.36초 hold를 포함한
경로를 검사한다. 다음 시점에 다시 허가를 얻으면 작업을 재개할 수 있다.
작업면에 도달한 뒤에는 전체 연속 dwell과 복귀 경로를 유지한다.

후보 순위는 도착한 관측의 선형 예측으로 정하지만 허가는 기존의 전체
작동기 catalog supervisor만 발급한다. 실행 시점에는 최신 관측·map 정보를
다시 확인하며, 새 허가가 없으면 이전에 증명한 정확한 만료 시점에 fallback을
명령한다.

측정 소스는 `6d47fcd37e43be99fa1cd5868ae2c9a8190aa80a`로 고정했다.
Smoke 3개와 pilot 20개를 사용했으며, 각 parent에서 기준 방식과 새 방식을
짝지어 평가했다. 정식 평가용 parent는 예약했지만 gate가 닫혀 실행하지
않았다.

| Pilot | 기준 rolling_joint | 새 brake_resume |
|---|---:|---:|
| Known 독립 parent | 16 | 16 |
| Known 완료 | 0 | 0 |
| Known 실현 실패 | 0 | 0 |
| Known safe_abort | 16 | 16 |
| Known brake-hold 허가 | 0 | 241 |
| 범위 밖 독립 parent | 4 | 4 |
| 범위 밖 완료 | 0 | 1 |
| 범위 밖 실현 실패 | 0 | 0 |

시뮬레이션 궤적에서 추가 동작이 실행됐지만 known 생산성 개선은 없었다. 범위 밖 완료
1건은 진입 조건이나 강건성 개선 근거로 채택하지 않았다. Known 후보의
1,412개 lease별 백업 경로를 실현된 장애물 궤적에 대해 확인했으며 위반은
관찰되지 않았다. 관찰된 실패가 0이라는 결과가 보편적 위험 0을 뜻하지는
않는다.

저장 결과의 독립 재검산은 23개 parent, 46개 정책 궤적, 1,143개 inspection,
1,094개 permit, 534개 실행 prefix, 45개 fallback 시점을 확인했다. 최대
lease 시각 차이는 약 `8.88e-16`초였다.

### 거절된 작업 진입의 구체적 반례

Known 16개 궤적은 모두 최소 높이 0.53m인 staging plane에 머물렀다.
별도 사후 진단에서는 각 parent의 첫·중간·마지막 brake-hold 시점, 총 48개를
선택했다. 각 시점에서 가장 빠른 전체 작업 경로와 고정된 fallback을 대상으로,
과거의 실제 위치·속도를 정확히 유지하고 모든 도착 관측과 4/16 물리 범위를
만족하는 장애물의 이후 움직임을 구성했다.

| 지연·감속도 | 충돌 반례가 있는 선택 시점 |
|---|---:|
| 0.04초, 8m/s² | 21/48 |
| 0.10초, 8m/s² | 48/48 |
| 0.04초, 4m/s² | 48/48 |
| 0.10초, 4m/s² | 48/48 |
| 전체 모델 경로 | 165/192 |

48개 시점 모두 최소 한 가지 catalog 모델에서 충돌 반례를 가졌다.
저장된 궤적을 별도 verifier가 읽어 실제 과거와의 차이 0, 관측 support 위반 0,
구성 제외 0을 확인했고, 해당 작업 경로는 실제 인과적 supervisor에서도 모두
거절됐다. 각 모델의 최소 clearance, 그 시각, 최초 위반 시각, fallback 적용과
home 복귀 시각을 보존했다.

이 결과는 선택한 작업·백업 경로를 계산 경계의 보수성만 줄여 안전하게
승인할 수 없다는 근거다. 다른 제어 법칙, 속도, 진입 상태, 작업 형상 전체가
불가능하다는 증명은 아니다. 이 반례 진단은 사후의 실제 궤적을 사용했으며,
실제 궤적이나 미래 관측을 온라인 controller에 전달하지 않았다.

상세 근거: [제어 보고서](CONTINUATION_CONTROL_20261130.md),
`experiments/receipts/continuation-control-1841-*.json`,
`experiments/receipts/continuation-control-1841-obstruction.json.gz`.

## 5. 계산 최적화와 실시간 자격

Numba 0.63.1과 llvmlite 0.46.0으로 좌표 갱신과 예측 utility의 일부 계산을
직렬 컴파일했다. fastmath와 병렬 kernel은 사용하지 않았다. 원래의 feasible
witness, empty-set 거절, long-double 보수적 certificate 계산은 유지했다.
Cache는 도착한 snapshot 하나에만 속하며 다음 snapshot으로 허가를 넘기지
않는다.

독립 시간 평가는 2026-11-30 09:45:27부터 09:46:35까지 미국 동부 시각에
실행했다. 이 구간에는 다른 연구 worker를 중지했다. 등록 소스는
`7177b3810d9f0de5f4e0bd7218d2a9c6b27ec1ba`이며, 별도 12개 parent에서
311개의 결정 쌍을 비교했다. 구조적 결정 차이와 관찰된 최대 margin 차이는
모두 0이었다.

| 측정값 | Prepared 기준 | 최적화 |
|---|---:|---:|
| 제어 계산 p50 | 149.498ms | 92.596ms |
| 제어 계산 p95 | 216.536ms | 143.768ms |
| 제어 계산 p99 | 252.823ms | 165.697ms |
| 제어 계산 최대 | 260.724ms | 196.828ms |
| 20ms 초과 결정 | 250/311 | 230/311 |
| 새 관측부터 소프트웨어 dispatch까지 p95 | 98.263ms | 65.041ms |
| 해당 dispatch 계산의 20ms 초과 | 12/12 | 12/12 |
| 시간 내 modeled permit | 0/12 | 0/12 |

제어 계산 p95는 약 33.61% 줄었다. 명시적 JIT warmup은 0.824923초였으며,
이 값에는 Python process 시작과 import 시간이 포함되지 않는다. Warm
성능과 cold 비용을 합쳐 같은 수치로 보고하지 않았다.

독립 watchdog은 실제 느린 계산 12/12회와 강제 45ms stall 6/6회에서
fallback을 표시했다. 빠른 3ms 작업 6회에서는 불필요한 fallback이 없었다.
실제 계산 시험의 deadline 후 신호 지연은 p95 10.428ms, 최대 11.737ms였다.
따라서 신호 누락 0회만으로 시간 계약을 통과했다고 판정하지 않았다.

최종 판정은 `TIMING_NOT_PHYSICALLY_QUALIFIED`다. 이 최적화는 별도
reference controller의 수치·시간 평가이며, 새 brake_resume controller에
이 개선률을 그대로 적용했다고 주장하지 않는다.

### 실제 장비 측정 상태

독립적인 command issue, controller receipt, brake onset 측정은 공급되지
않았다. 결과는 0개 physical trial, null latency, 0개 physical authorization의
`BLOCKED_PHYSICAL_DISPATCH_DATA`다.

측정 파일을 받을 경로는 구현했다. `scripts/inspect_physical_timing.py`는
trial ID, clock·calibration ID, 원시 파일 SHA-256, timestamp 일치와 시간
순서를 확인한다. 통과한 파일도 `MEASURED_OFFLINE_ONLY`로 취급한다.
파일 형식과 해시 검사 자체가 장비의 물리적 provenance나 최악 지연 한계를
증명하지는 않는다. 실제 작동기 명령이나 측정값 생성은 수행하지 않았다.

상세 근거: [시간 평가 보고서](../experiments/CONTINUATION_TIMING.md),
`experiments/receipts/continuation-timing-v2.json`.

## 6. 독립 검토와 최종 검증

검토와 복구 검사에서 확인한 네 가지 보완사항을 반영했다. C++ 큐 self-test의 Release
assertion 활성화, 향후 정식 제어 평가가 실행될 경우 전체 phase를 대상으로
하는 독립 readback, 검증 전후 Git HEAD·index·status와 소스 bytes 고정,
Windows의 긴 경로를 처리하는 복구 코드다.
측정 완료 후의 감사 보완은 기존 등록 소스와 구분해 기록했다.

통합 v0.12 전체 테스트 230개와 하위 검사 9개가 통과했다. 고정된 Numba·
llvmlite runtime 확인, `verify-baseline`, `preflight`도 모두 return code 0으로
종료했다. 검증 중 모든 추적 소스의 bytes와 Git HEAD·index·status가
유지됐고, 기준 결과 44개 파일의 내용과 수정 시각도 그대로였다.

검증은 최종 커밋 전에 통합 index tree
`14173b20d4c30cb247b963974c0a13ffed7fd530`의 복사본에서 수행했다.
검증 후에는 결과를 기록하는 Markdown 문서만 갱신한다. 최종 봉인 절차는
코드·구성·기준 결과를 포함한 모든 비문서 파일의 목록과 bytes가 검증본과
같은지 다시 확인하고, 달라진 문서는 개별 해시로 기록한다.

상세 근거: [독립 검토 기록](CONTINUATION_20261130_REVIEW.md),
체크포인트의 `validation/validation_receipt.json`,
`before/before_evidence_manifest.json`, `after/after_evidence_manifest.json`.

## 7. 보존과 재현

체크포인트 위치는
`E:\Project11\Workcell_R\checkpoints\20261130_continuation`이다.
소스 브랜치, 전체 Git bundle, 원시 결과 archive, 파일별 해시, 등록과 판정,
실패한 시도, Native upstream source와 patch·binary·runtime, 시간 평가의
고정된 추가 runtime을 보존했다.

기존 3,192개 파일은 SHA-256, 크기와 수정 시각이 모두 보존됐으며, 별도의
새 폴더로 3,192개 전체를 복원하고 구성 목록과 파일별 해시를 검증했다.
첫 복구 시도의 Windows 경로 길이 오류와 부분 복원본도 보존했다.

최종 원시 결과·실행 자산 archive는 4,879개 파일, 원본 934,752,801 bytes를
포함한다. 압축 파일은 457,714,271 bytes이며 모든 구성 파일을 다시 읽어
해시를 확인했다.

| 검증 대상 | SHA-256 |
|---|---|
| `after_raw_evidence.zip` | `4477a61702a3b55042452c2daf39cb274b1b36c8c2c9adbb72a81a4bf91dd100` |
| `after_evidence_manifest.json` | `1be72a17dc46d3562574f4f120230ad647068caa328c8d53e6cb4b5397bbabca` |

최종 Git bundle, 통합 커밋, 다운로드 패키지의 정보는
`checkpoint_receipt.json`과 ZIP 옆의 SHA-256 파일에 기록한다. 원시 manifest에
담긴 Git ref는 원시 보관 시점의 기록이며, 최종 통합 소스 식별은 최종
receipt와 Git bundle을 따른다.

원래 capture mismatch 실패, 첫 native link 실패, 첫 obstruction JSON
직렬화 실패, 초기 시간 등록 실패를 삭제하지 않았다. 현재 실패나 미측정
상태를 성공으로 바꾸지 않았다.

작은 다운로드 패키지에는 소스 history, 보고서, 등록·판정 자료와 manifest가
들어 있다. 전체 원시 archive, Native 외부 binary 및 원본 이미지 dataset이
모두 포함된 단일 이동식 실행 환경은 아니다. 데이터·소프트웨어 조건과
실험별 정확한 등록 커밋을 [복구 안내](CONTINUATION_20261130_RECOVERY.md)에
명시했다.

## 8. 다음 판정을 바꿀 수 있는 근거

현재 global gate는 닫혀 있다. 다음 제어 후보는 48개 선택 경로에서 드러난
실제 가능한 충돌을 피하는 경로·진입 상태·backup 설계를 제시해야 한다.
물리 범위를 줄이려면 관측 가능한 전환과 독립적으로 검증된 물리 계약이
필요하다. 이번 반례를 전체 제어 불가능으로 확대하거나 oracle 정보를
실행 허가로 사용해서는 안 된다.

시간 자격에는 전체 계산·전달 경로의 20ms 충족과 장비에서 측정한 지연·제동
근거가 필요하다. Native 작업 좌표 자격에는 전체 map writer 검토, 동시성
시험, 측정된 외부 anchor와 map 전환 시 frame 연결 근거가 필요하다. 현재
체크포인트는 이 조건들이 충족됐다고 판정하지 않는다.
