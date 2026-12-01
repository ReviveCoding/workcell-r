# Workcell-R native 구조, provenance, 평가, 복구 및 관련 연구 검토

검토일: 2026-11-30. 보고서 준비용 읽기 전용 검토다. 새 실험을 실행하지 않았으며 저장소, 원시 결과, release, 이동 패키지는 수정하지 않았다. 아래 코드 위치는 별도 표시가 없으면 `project_records/workcell_polish`를 기준으로 한다. 문헌은 논문 저자, 소속 기관, 공식 학회·출판사, 공식 프로젝트 페이지에서 확인했다. 문헌의 성능 주장과 Workcell-R에서 측정한 성능을 서로 전용하지 않는다.

## 1. 보고서에서 먼저 구분해야 할 구현 계보

| 단계 | 실제 구현·입력 | 보고서에서 유지할 경계 |
| --- | --- | --- |
| 초기 v0.6 | 정답 loop 대응을 제공한 합성 SE(2) pose graph와 별도의 Open3D 합성 Redwood 5프레임 depth ICP | 실제 이미지 front-end부터 task control까지 연결한 SLAM 시스템이 아니다. 합성 geometry의 잡음 반복을 독립 실제 장면으로 세지 않는다. |
| v0.7 | TUM fr1_xyz의 ORB 특징, depth backprojection, PnP RANSAC, pose 누적, keyframe point accumulation | 792 RGB-D 입력, 790 GT 대응의 ATE 0.054166 m는 자체 RGB-D VO 결과다. Loop closure, BA, IMU가 없으며 뒤의 ORB-SLAM3 결과와 같은 알고리즘의 세대별 정확도 향상으로 비교하지 않는다. |
| v0.9, v0.10 | 고정 upstream ORB-SLAM3의 실제 RGB-D replay, FIFO/latest, online와 final pose 분리, fault recovery 및 task-frame gate | 앞의 synthetic graph와 자체 VO에서 실험 종류가 바뀌었다. v0.10의 map 전환을 가로지른 global alignment 수치와 최신 per-map ATE는 동일 지표가 아니다. |
| v0.11, v0.12 native continuation | ORB-SLAM3 producer snapshot 계약, 별도 decode worker와 bounded queue, reset invalidation, 60회 corrected-binary 비교 | ORB-SLAM3의 추정기 자체를 새로 개발한 것이 아니다. 현재 직접 지지되는 개선은 pose publication의 신선도·대기 관리와 계약 오류 수정이다. |

초기 자료 근거: `workcell_report_prep/evidence/library/Workcell_R_Initial_Results_KO.md`의 §7~8, 특히 168, 181, 187행. `Workcell_R_v07_Improvement_Report_KO.md`의 233~256행. 후속 근거: `docs/NATIVE_CONTINUATION_20261130.md`, `src/workcell_r_v09/real_slam/benchmark.py:1-29`, `src/workcell_r_v10/real_slam/README.md`.

## 2. Native 경로와 실제 변경 범위

### 2.1 데이터 흐름

경로는 실제 TUM timestamp metadata → RGB/depth one-to-one association → sensor release 시각 → image decode → queue 선택 → 고정 ORB-SLAM3 RGB-D tracking → source-map lock 안의 immutable publication → CSV/JSONL 기록 → 사후 평가다. 작업 좌표계 gate는 별도 소비자 계약이며, 이번 native matrix가 실제 로봇 제어까지 연결된 시험은 아니다.

| 요소 | 코드 근거 | 의미 |
| --- | --- | --- |
| 실제 입력 연결 | `src/workcell_r_v12/real_slam/associations.py:26-101` | 엄격한 증가 timestamp, 실제 상대 경로, 실제 파일 존재·크기·hash를 확인한다. RGB-depth 차이의 전역 greedy 정렬, strict 20 ms 한계, unique pairing을 쓴다. |
| 입력 release 및 시간 측정 | `real_slam/native/rgbd_replay_v11.cc:19-53` | capture는 RGB 시각, release는 RGB와 depth 중 늦은 시각이다. SLAM startup은 별도로 기록하고 replay clock은 그 뒤 시작한다. |
| queue 선택 | `real_slam/native/bounded_decode_queue.hpp:20-33,58-117` | FIFO, latest, fresh_gap을 같은 입력과 실제 service clock에서 비교한다. Async는 별도 decode worker 하나를 쓰며 decoded queue capacity는 3이다. |
| producer patch | `real_slam/patch_atomic_publication.py:15-24,54-123` | upstream 4개 파일의 정확한 Git blob을 검증한 뒤 입력 식별자, lock-scope snapshot, immutable handoff를 추가한다. |
| publication 값 | `real_slam/native/WorkcellPublication.h:8-29` | sequence, frame ID, capture time, tracking state, map ID/revision, reset 여부, 4×4 pose를 한 값으로 복사한다. |
| qualification | `real_slam/publication.py:9-45` | binary와 patch hash, 모든 map writer lock audit, concurrent reset stress qualification이 함께 맞아야 atomic authorization을 줄 수 있다. |
| 외부 task frame | `src/workcell_r_v10/real_slam/contracts.py:61-160`, `src/workcell_r_v12/real_slam/registration.py:19-208` | fresh OK pose만으로 작업 좌표계를 되살리지 않는다. 별도 물리 anchor 등록, 현재 map/revision/epoch, validity horizon, registration uncertainty가 필요하다. |

이 표에서 `real_slam/`으로 시작하는 짧은 경로는 `src/workcell_r_v12/real_slam/`이다.

### 2.2 Queue 정책의 정확한 차이

FIFO는 선택 시점에 준비된 가장 오래된 입력을 유지한다. Latest는 현재 준비된 가장 최근 입력을 선택하고 앞선 대기 입력을 drop한다. Async는 decode와 tracking의 중첩을 가능하게 한다. 따라서 async FIFO의 개선은 개별 ORB tracking 호출이 더 빠르다는 주장과 다르다.

Fresh_gap은 마지막 처리 capture와의 간격 상한을 고려한다. 기본 상한은 정상 상태 100 ms, 불안정 상태 50 ms이며, 그 범위의 가장 최근 후보가 200 ms 이내로 fresh하면 선택한다. 그런 후보가 없으면 latest로 돌아간다. 이는 모든 입력 간격을 절대적으로 100/50 ms 이하로 보장하는 정책이 아니다. Drop은 decode 전 released input과 decode 후 ready queue에서 각각 발생할 수 있다. 입력 보존 audit는 processed와 dropped의 서로소 합이 전체 등록 입력 ID 집합과 같음을 확인한다.

Decoded capacity 3은 전체 미처리 sensor input의 backlog 3을 뜻하지 않는다. `native_audit.py:110-118`의 released-input backlog는 50 ms decision grid에서 released inputs minus tracking-started inputs minus dropped inputs로 계산한다. 표에는 두 개념을 별도로 표기해야 한다.

### 2.3 Reset 결함과 수정의 인과 관계

원래 중단된 matrix는 25회 성공 뒤 `fr2_desk_fault2000ms_sync_fifo_r0`에서 return code -6, `producer capture mismatch`로 끝났다. `Tracking::CreateMapInAtlas`는 `mCurrentFrame = Frame()`을 수행한다. 고정 upstream의 default frame identity가 초기화되지 않은 상황에서 tracking 종료 callback이 그 frame ID/time을 읽으면 제출된 입력과 연결이 깨진다.

수정은 `Tracking::Track` 진입 시 input frame ID와 capture time을 먼저 보존한다. Map lock을 잡기 전의 early return도 이전 valid publication을 재사용하지 않도록 먼저 invalid publication으로 교체한다. Lock 뒤에 선언한 scope-exit callback은 source-map lock이 해제되기 전에 실행된다. `mbCreatedMap`이면 lazy identity accessor 자체를 호출하지 않고 invalid로 발행한다. Valid pose는 frame identity 일치, 미교체 frame, source-map lock 보유, current source map, tracking OK, 현재 frame/reference keyframe의 map 일치를 모두 요구한다.

근거: `patch_atomic_publication.py:54-115`, `WorkcellPublication.h:17-29`, `rgbd_replay_v11.cc:49-58`. 고정 upstream에서 `Tracking.cc:1794-1886,2024,2286,2662-2699`가 map lock/reset 검토 위치이고, `System.cc:503-514`가 reset 요청 flag 위치다. 이 수정은 mismatch 검사를 끈 것이 아니다. Wrapper의 capture mismatch와 sequence/valid pose consistency 검사도 유지된다.

성공한 regression은 577 inputs, 485 valid poses, frame replacement 1회, map transition 1회를 실제로 통과했다. 이는 오류 재현 조건의 수정 근거다. 모든 ORB map writer 및 다른 공개 entry point에 대한 동시성 증명으로 승격하지 않는다. `producer_qualified=false`, `actual_ORB_atomic_qualification=false`가 최종 상태다.

## 3. 시간, 지도, 작업 좌표계의 계약

RGB 절대 시각을 t_rgb, depth 절대 시각을 t_depth, 첫 RGB 시각을 t0라 하면 capture c=t_rgb−t0, release r=max(t_rgb,t_depth)−t0다. 실제 steady clock에서 decode start ≥ r, decode end ≥ decode start, tracking start ≥ decode end, publication available a ≥ tracking start를 확인한다. Publication age는 a−c다. 기존 capture time을 새 publication time으로 바꾸지 않는다.

Wrapper는 `TrackRGBDWorkcell`의 반환 직후 available 시각을 잡고, 그 다음에 CSV/JSONL을 쓴다. 따라서 age에는 queue, decode, tracking, snapshot handoff가 포함되지만 파일 serialization, 네트워크 전송, 실제 카메라 acquisition pipeline, downstream control completion은 포함되지 않는다. SLAM startup도 제외하고 별도 기록한다. 이 값의 감소를 전체 시스템 throughput 배수나 로봇 response time 배수로 쓰면 안 된다.

Map ID 또는 revision 변화, tracking invalid, stale capture, qualification 미비, binding 만료는 기존 task binding을 철회한다. 그 뒤 fresh valid pose가 들어와도 별도 binding 없이 permission을 자동 복구하지 않는다. 같은 map ID가 다시 등장해도 사후 평가의 contiguous epoch는 새로 나뉜다. Map revision과 물리 coordinate epoch가 항상 같다는 이론을 새로 가정하지 않고 현재 구현은 revision 변화에도 보수적으로 revoke한다.

`registration.py`는 metric rigid SE(3) fitting을 사용하고 scale을 맞추지 않는다. Fit과 validation에 같은 observation 또는 같은 물리 landmark를 중복할 수 없고, collinear anchor, stale/future observation, map/revision/session/calibration 불일치를 거절한다. Fit RMSE나 held-out residual을 물리 오차 상한으로 자동 변환하지 않는다. `RegistrationSupport`는 별도 근거가 필요하며 translation bound와 rotation bound가 점의 거리와 함께 전파된다. 등록 transform 오차를 통과시켜도 SLAM pose 오차 support는 별도라서 `total_task_pose_error_bound_m=None`, `physical_control_support_complete=False`가 명시된다.

## 4. 데이터와 실행 provenance

### 4.1 실제 데이터 및 association

| 장면 | 원래 RGB/depth metadata 행 수 | 20초 clip 입력쌍 | association SHA-256 |
| --- | --- | ---: | --- |
| TUM fr1_xyz | RGB 798, depth 798 | 594 | `e6ef9a08f10341d22cb6eaec7c8e25ff835606dae5a251bfdf49559634de030f` |
| TUM fr2_desk | RGB 2965, depth 2964 | 577 | `52149d83c4fa5410ae0f9d8f597b312f31edea88c594e5f8d2faa8e46e25029c` |

실제 association receipt는 `/home/bjw-0/workcell-priority-native/fast-index/{fr1_xyz,fr2_desk}.txt.receipt.json`이다. 각 receipt에 rgb.txt/depth.txt hash와 각 영상의 content hash가 있다. 이미 준비된 association을 재사용하므로 최종 protocol의 `association_preparation=[]`는 입력 provenance가 없다는 뜻이 아니다. `preflight.present_sha256`가 association과 receipt를 고정한다.

TUM1/TUM2 calibration YAML은 고정 ORB upstream의 원본 파일과 정확히 일치한다. `src/workcell_r_v12/real_slam/inputs/official_config_provenance.json`에 Git blob과 SHA-256이 있다. Evaluation GT는 별도 `src/workcell_r_v09/real_slam/reference_data/manifest.json`에 hash가 있고 tracking 명령 인수로 넘기지 않는다. Native wrapper의 `ground_truth_read=false` 선언뿐 아니라 실제 명령과 읽는 경로가 vocabulary, YAML, RGB/depth, associations로 한정되는지 소스에서 확인했다.

Blackout은 10초부터 RGB와 depth를 같은 크기의 zero image로 치환하며 capture timestamp와 입력 ID는 유지한다. 이는 sensor frame 자체를 누락시키거나 wall-clock transport를 정지시키는 실험과 다르다. Zero PNG의 decode와 feature 처리 비용도 변할 수 있으므로 no-fault와 blackout 차이를 순수 시각 손실의 causal penalty로 해석하지 않는다. 근거: `native_study.py:149-166`.

### 4.2 코드·binary·환경 고정

| 항목 | 고정값 또는 근거 |
| --- | --- |
| ORB-SLAM3 upstream commit | `4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4` |
| Native 등록 source commit | `b0ecd0821545cc6291c1f0a6081232ac4c23d33c` |
| Replay binary SHA-256 | `9bc91e31d628f7e6830303da18f297d3e3f39a460140d3aa00221e080b5a090c` |
| Producer shared library SHA-256 | `f629c67fcafd343fcf1ae9f5cbde45d6f5d1301ac1cf4d112e3a2d4befd0d7b6` |
| Patch SHA-256 | `af860881ac12503dddc773ee113e49df3b08bbee22a58415c947354730c3566a` |
| Protocol SHA-256 | `dc93132b37a9ba6b2182120a18753872fe2564817573e4ce18e6709960ba21ae` |
| Execution SHA-256 | `284b9a5b59bd5ab36d8d0fe1bc73f64d94e4c328c975b0f55180efaf25b940ab` |
| Evaluation SHA-256 | `51b7c96fedca9e7afd1a2cca1d7b1e049a284c0a82fb5532aebe91ce43d9af05` |
| Frozen source verification SHA-256 | `c6ebf66723a8c24424f657572ffd8e9faa72e6a44569c98efa3bc02a8e5040d0` |

이번 읽기에서도 E:의 evaluation.json을 다시 hash하여 마지막 값을 확인했다. Raw root는 `E:\Project11\Workcell_R\worktrees\continuation-native\experiment_runs\native-matrix-20261130`이다. Build root는 같은 experiment_runs의 `native-build-20261130`, 별도 regression은 `native-regression-20261130`이다.

실제 compiler 기록은 `/usr/bin/c++`, GNU 11.4.0이다. Conda package inventory에는 GCC/G++ 16.2.0도 설치되어 있지만 이를 실제 사용 compiler로 쓰면 안 된다. `build/orb/CMakeFiles/.../CMakeCXXCompiler.cmake`, 보존된 `orb_flags.make`와 `wrapper_flags.make`에서 확인했다. 주요 패키지는 CMake 4.5.1, OpenCV 4.13.0, Eigen 3.4.0, Pangolin 0.9.6, Boost 1.92.0, OpenSSL 3.6.5이며 `environment_packages.json`에 build, channel, URL, package hash가 있다. 시스템은 Ubuntu 22.04, glibc 2.35, GNU Make 4.3이다.

ORB는 기존 DBoW2/g2o binary를 hash 검증하여 복사하고, 수정한 ORB 및 wrapper를 별도 공간에 빌드했다. Build flags에 `-march=native`가 있고 C++17 compatibility 설정과 LoopClosing.cc의 C++14 예외가 기록된다. 첫 link 실패와 `deps/lib` 경로를 넣은 성공 재시도는 보존되었다. 검증된 source patch 및 빌드 레시피의 결과를 단순 upstream 기본 `build.sh` 결과로 표시하지 않는다. 근거: `experiments/native_continuation_build.py`, build receipts와 flags.

## 5. 평가식과 분모

| 지표 | 계산 정의 | 주요 해석 한계 |
| --- | --- | --- |
| Fresh-valid fraction | 0~19.95초, 50 ms 간격의 400 decision 시점마다 그때까지 도착한 최신 publication을 고른다. state=2, pose_valid=1, decision 시점 age≤200 ms면 1 | 새 invalid publication은 이전 valid pose를 대체한다. Task-ready, 안전성, continuous-time availability가 아니다. |
| Publication age p95 | 처리된 모든 publication의 available−captured를 모아 run별 p95 | Invalid publication도 포함한다. 전체 정책 대표값은 12 run의 p95 중앙값이며 pooled-frame p95가 아니다. |
| Retention | processed / registered input pairs | Tracking 실패 또는 invalid pose도 처리한 입력에 포함된다. |
| Valid input coverage | state=2 및 pose_valid인 online poses / registered input pairs | GT 대응이 되는 pose 수와 또 다르다. |
| First fresh recovery | blackout 종료 이후 capture이고, valid이며, publication age≤200 ms이고, available≤20초인 첫 publication의 도착 지연 | ORB OK 복구, relocalization 로그, 기존 map 재획득, task frame 복구를 서로 동일시하지 않는다. |
| Sustained recovery | 최소 0.5초를 span하는 11개의 연속 50 ms sampled decision이 조건을 만족하는 구간의 시작 | 연속 시간 안전성 증명은 아니다. |
| Within-map ATE | contiguous map segment별 unique GT timestamp matching, strict 20 ms tolerance, unit scale rigid SE(3) alignment, translation RMSE | Segment별 alignment는 inter-map drift를 숨길 수 있다. Global frame continuity나 physical registration의 근거가 아니다. |
| Within-map RPE | 같은 segment 안에서 1초 뒤에 가장 가까운 estimated endpoint, 20 ms tolerance, 양쪽 GT 대응이 있는 pair | Map 경계를 가로지르는 pair를 제외한다. |
| Shared-capture accuracy | 같은 scene/fault/repeat의 5개 policy 전체에서 valid input index의 교집합 | Candidate/reference 둘만의 교집합이 아니다. 모든 정책의 가장 어려운 누락 구간을 제외할 수 있어 coverage를 함께 보여야 한다. |

수식·소스: `evaluate_native.py:12-52`; `native_audit.py:25-51,53-133,136-181`; 실제 ATE/RPE 계산은 `src/workcell_r_v09/real_slam/benchmark.py:41-50,105-136`. Segment별 RMSE의 제곱을 ATE matched count 또는 RPE pair count로 가중 평균한 뒤 제곱근을 취한다. 최종 policy 표는 이렇게 얻은 run-level metric의 중앙값이다. Segment 평균의 단순 평균으로 다시 계산하면 달라진다.

60은 2 scenes × 3 blackout 조건 × 5 policy × 2 repeat다. 정책별 12회, 7,026 input pairs, 4,800 sampled decisions다. Forward/reverse 순서, native process 한 개, OpenCV/Eigen 및 OMP/BLAS thread 제한이 있지만 shared-host 실험이다. 60 independent environments 또는 35,130 independent samples라고 쓰지 않는다. Pairing은 반복 조건을 맞추며 독립 장면의 수는 2다.

## 6. Native 수치의 지지 범위

주 근거: `docs/NATIVE_CONTINUATION_RESULTS_20261130.json`, 그 원본 `evaluation.json`의 `results`, `cell_summary`.

| 정책 | Fresh-valid decisions | Run p95 age 중앙값 ms | Retained / 7,026 | Valid / 7,026 | Within-map ATE 중앙값 mm |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sync FIFO | 3,085/4,800 = 64.2708% | 404.2396 | 7,026 | 6,662 | 11.1184 |
| Sync latest | 4,533/4,800 = 94.4375% | 68.1253 | 6,634 | 6,260 | 11.2883 |
| Async FIFO | 4,527/4,800 = 94.3125% | 49.4715 | 7,026 | 6,662 | 11.0403 |
| Async latest | 4,537/4,800 = 94.5208% | 49.4039 | 7,021 | 6,649 | 11.1108 |
| Async fresh_gap | 4,541/4,800 = 94.6042% | 48.3548 | 7,006 | 6,656 | 11.1171 |

가장 명확한 claim은 Async FIFO가 Sync FIFO와 동일한 모든 입력과 동일한 valid count를 유지하면서 mean fresh-valid를 30.0417 percentage points 높이고, run-level age p95의 중앙값을 87.7618% 낮췄다는 것이다. 12 matched condition의 age p95는 모두 낮았고 freshness는 10개 개선, 2개 동일이었다. 이는 이 두 장면과 실행 조건의 관측 결과다.

Sync latest와 비교하면 Async FIFO는 392 inputs와 402 valid poses를 더 보존했고 valid input coverage는 89.0976%에서 94.8192%로 5.7216 percentage points 높다. Fresh-valid는 0.125 percentage points 낮지만 age p95 중앙값은 27.3816% 낮다. 따라서 drop으로 freshness를 사는 정책과 pipeline 중첩으로 입력을 보존하는 정책의 tradeoff를 설명할 수 있다.

Fresh_gap과 async latest의 fresh-valid 차이는 0.0833 percentage points, 즉 4/4,800 sampled decisions다. Drop은 20 대 5이므로 fresh_gap의 보편적 우월성을 주장할 수 없다. Common valid capture 분석에서 Async FIFO의 ATE 차이는 개선/악화가 6회씩이다. Unrestricted within-map ATE 중앙값이 소폭 낮아도 localization accuracy가 개선되었다는 headline은 지지되지 않는다.

No-fault Sync FIFO의 freshness 47.625%, p95 age 중앙값 1,659.225 ms가 0.5초 blackout의 79.375%, 231.038 ms보다 나쁘다. 이는 blackout이 도움이 된다는 의미가 아니다. Zero image의 처리량·압축 변화, host load, order가 섞이므로 fault 조건과 scheduling 서비스 비용을 독립 축으로 분리한 추가 비교가 필요하다.

v0.10의 좁은 보조 claim은 fr2_desk 하나의 0.5초 fault에서 latest의 fresh-valid 92.5% 대 FIFO 2.875%, run p95 age 평균 69.031 대 2,477.771 ms다. 다만 latest는 100/1,154 inputs를 drop했고 당시 binary, host/resource 상태, scoring과 recovery 관찰 구간이 다르다. 현 구현의 headline은 corrected 60회로 갱신하고, 이전 8회는 역사적 진단으로 남긴다. 이전 global ATE 약 0.9 m와 최신 per-map 약 0.011 m를 정확도 99% 개선으로 연결하지 않는다.

## 7. 사례 그림에 바로 사용할 원시 행

### 사례 A: tracking 계산 가속과 queue 대기 감소의 구분

`native-matrix-20261130/fr1_xyz_fault0ms_{sync,async}_fifo_r0/online.csv`와 `evaluation.json`의 해당 `run` 레코드다.

| 지표 | Sync FIFO r0 | Async FIFO r0 |
| --- | ---: | ---: |
| 입력 / valid / dropped | 594 / 594 / 0 | 594 / 594 / 0 |
| Fresh decisions / 400 | 154 | 399 |
| Publication age p95 ms | 1,256.557719 | 54.562368 |
| Sensor release→decode start p95 ms | 1,223.831514 | 1.590480 |
| Tracking p50 ms | 21.470997 | 21.681140 |
| Tracking p95 ms | 25.703066 | 34.365056 |
| Release backlog max | 37 | 2 |
| Post-clip drain s | 1.266131249 | 0.013102856 |

이 사례에서 tracking p95는 더 크지만 publication age는 훨씬 작다. 원시 service timeline을 그리면 겹친 decode/tracking과 입력 대기 감소를 설명할 수 있다. 서로 다른 분포의 p95들을 더해 총 age p95로 표시하면 안 된다.

### 사례 B: reset invalidation 및 새 map의 pose

`native-matrix-20261130/fr2_desk_fault2000ms_sync_fifo_r0/online.csv`, `producer_packets.jsonl`, `stdout.log`.

| input_index | available s | state | pose_valid | map_id / revision | producer frame ID / sequence | frame_replaced | frame_identity_matches | source_map_is_current |
| ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |
| 367 | 13.029594295 | 3 | 0 | 0 / 26 | 367 / 368 | 0 | 1 | 1 |
| 368 | 13.061194832 | 0 | 0 | 0 / 26 | 368 / 369 | 1 | 0 | 0 |
| 369 | 13.091697747 | 2 | 1 | 1 / 0 | 369 / 370 | 0 | 1 | 1 |
| 370 | 13.135654633 | 2 | 1 | 1 / 0 | 370 / 371 | 0 | 1 | 1 |

Blackout은 12초에 끝난다. 첫 fresh-valid 복구는 13.091697747초이므로 delay 1.091697747초다. Sampled sustained recovery start는 13.1초다. Reset 행 368의 RGB absolute timestamp는 1311868177.399987이며 그 request identity를 유지한 invalid packet이 발행된다. 전후 map segment valid count는 277과 208이고 GT matched count는 267과 130이다. 지도 재생성 뒤 OK pose는 task frame의 복구가 아니다. 이 run의 logged successful relocalization은 0이므로 map recreation을 relocalization 성공으로 부르면 안 된다.

### 사례 C: aggregate에 가려지는 잔여 지연

`fr2_desk_fault2000ms_async_fifo_r1`은 577개 입력을 전부 처리하지만 fresh-valid 320/400, age p95 149.158813 ms, age max 403.461035 ms, release backlog max 10이다. Frame replacement 1회와 valid 485개다. Async FIFO도 모든 run에서 latest보다 더 fresh하거나 모든 publication을 200 ms 이내로 만들지는 않는다. Median 표에 사례 C를 함께 두면 과도한 일반화를 방지할 수 있다.

## 8. 복구·재현성의 증거 수준

`experiments/native_continuation.py:18-74`는 build receipt, binary, producer library, runtime dependencies, prior protocol, 별도 crash regression을 확인한 뒤 matrix를 시작한다. `native_study.py:105-183`은 protocol을 실행 전에 쓰고, 각 run의 file hashes를 기록하며 완료 결과를 E:에 복사한 뒤 다음 run으로 진행한다. `native_audit.py`는 raw row와 packet, 시계, 보존 count, file hashes를 다시 검사한다.

Build 원본 upstream bundle, patch, build recipe, ELF와 shared library, 89개 resolved non-system runtime dependencies, vocabulary, package inventory가 E:에 보존되어 있다. 과거 실패 로그와 첫 link 실패도 지우지 않았다. Python focused 10 tests와 publication helper의 assertion-enabled C++ selftest는 helper·evaluator의 범위를 확인한다. 최초 Release queue selftest는 NDEBUG로 assertion이 꺼진 execution-only 기록이며, matrix 뒤 `-UNDEBUG` 별도 test가 통과했다. 뒤의 CMake test-only 수정이 frozen replay binary를 바꾸지는 않았다.

Portable 검증은 같은 host의 새 Linux 경로에서 이루어졌다. OS image는 포함하지 않으며 호환 Linux/WSL과 glibc가 필요하다. `-march=native` 때문에 다른 CPU에서는 재빌드가 필요할 수 있다. 복구 helper는 hash 검증된 ELF를 destination에 복사하고 실행 permission을 부여하여 Windows ZIP/copy의 exec bit 손실에 대응한다. RGB/depth는 kit datasets 경로를 계속 쓰므로 해당 경로나 새 dataset 위치의 기록이 필요하다. 작은 input/실행 파일/의존성/vocabulary 복구와 원영상 경로 독립성은 구분한다. 근거: `docs/PORTABLE_WORKSPACE_KO.md:117-157`, `scripts/restore_native_workspace.sh`, kit provenance receipts.

Full source 보존, log 재계산, same-host relocation, 다른 하드웨어의 native rerun, 실제 physical task 검증은 서로 다른 증거 수준이다. 앞 세 수준의 성공으로 뒤 두 수준의 성능을 확정하지 않는다.

## 9. 관련 연구 비교용 핵심 9편

각 항목의 retrieval ref는 보고서 작성자가 동일 페이지를 다시 열어 최종 citation을 만들기 위한 내부 참조다. 직접 인용문을 길게 복사하지 말고 아래의 짧은 요지와 구현 차이를 사용한다.

| 문헌과 확인된 날짜 | 논문이 제공하는 내용 | Workcell-R와 연결 및 차이 | 1차 출처 및 retrieval ref |
| --- | --- | --- | --- |
| Campos, Elvira, Gómez Rodríguez, Montiel, Tardós, ORB-SLAM3. IEEE T-RO 37(6), 1874-1890, 2021. arXiv 최초 2020-07-23, v2 2021-04-23 | Feature 기반 visual/visual-inertial 및 multi-map SLAM. Tracking 상실 후 새 map과 이후 merge를 다룬다. | Workcell는 이 추정기를 RGB-D로 사용한다. Local 추가는 publication, scheduling, identity/reset 감사다. IMU·새 place-recognition·map merging 알고리즘을 자체 기여로 세지 않는다. | https://arxiv.org/abs/2007.11898 ; https://arxiv.org/html/2007.11898v2 ; DOI https://doi.org/10.1109/TRO.2021.3075644 ; refs ,  |
| Sturm, Engelhard, Endres, Burgard, Cremers, A Benchmark for the Evaluation of RGB-D SLAM Systems. IROS, 2012-10 | RGB-D와 동기화 GT를 제공하는 benchmark, ATE와 RPE 평가. | 장면과 평가 방법의 원천이다. Workcell의 map별 gauge, common-capture 교집합, publication freshness는 명시적인 local 평가 선택이다. 공식 leaderboard 또는 benchmark 전체 평가라고 쓰지 않는다. | https://cvg.cit.tum.de/_media/spezial/bib/sturm12iros.pdf ; https://cvg.cit.tum.de/data/datasets/rgbd-dataset/tools ; refs , ; tools Firecrawl scrape ID `01a22e5a-b6b4-70b8-858c-e5db7ca216a4` |
| Donzé, Maler, Robust Satisfaction of Temporal Logic over Real-Valued Signals. FORMATS 2010, LNCS 6246, pp.92-106, 2010-09 conference | 시간·공간에서 성질 만족/위반까지의 robustness와 sensitivity를 정량화한다. | 시간 논리 robustness나 margin 자체는 기존 개념이다. Workcell의 특정 물리 support 및 연속 interval guard 구현을 이 논문 전체의 재현이나 새 STL semantics로 부르지 않는다. | https://www-verimag.imag.fr/~maler/Papers/sensiform.pdf ; https://doi.org/10.1007/978-3-642-15297-9_9 ; refs , ,  |
| Cairoli, Kuipers, Bortolussi, Paoletti, Conformal quantitative predictive monitoring of stochastic systems with conditional validity. NAHS 57,101606, 2025. Accepted 2025-04-18, online 2025-05-14, issue 2025-08 | Stochastic system의 STL robustness prediction interval, CQR, compositional monitor, sign 조건 및 localized quasi-conditional 보장을 다룬다. | 미래 robustness와 conformal interval을 결합한다는 발상은 이미 존재한다. Workcell의 frozen selected population cost calibration, 3D residual calibration은 이 방법의 구현과 다르다. 모든 상태에 exact conditional coverage가 있다고 확대하지 않는다. | https://kclpure.kcl.ac.uk/ws/files/339661157/1-s2.0-S1751570X25000329-main.pdf ; https://doi.org/10.1016/j.nahs.2025.101606 ; refs , ,  |
| Wabersich, Zeilinger, A predictive safety filter for learning-based control of constrained nonlinear dynamical systems. Automatica 129,109597, 2021-07. arXiv 최초 2018-12-13, v4 2021-05-17 | 제안 control input을 검사·최소 변경하고 불확실성을 고려한 MPC backup policy로 안전 상태 도달을 유지한다. | 성능 계획과 안전 승인 분리의 직접적인 선행연구다. Workcell의 후보 스케줄·finite actuator catalog·interval guard는 이 nonlinear optimization과 증명의 재현이 아니다. 해당 이론의 가정 및 확률 보장을 자동 상속하지 않는다. | https://arxiv.org/abs/1812.05506 ; https://arxiv.org/html/1812.05506v4 ; https://doi.org/10.1016/j.automatica.2021.109597 ; refs , ,  |
| Ali, Yakovlev, Safe Interval Path Planning with Kinodynamic Constraints. AAAI 37(10),12330-12337, 2023-06-26. arXiv 2023-02-01 | 즉시 정지가 불가능한 graph planning에서 가속·감속을 고려한 SIPP 변형의 completeness/optimality를 다룬다. | Workcell의 유리한 출발 구간 ranking은 certified safe interval graph search가 아니다. SIPP 완전성·최적성을 claim하지 않는다. 현재 코드도 `planning_notes.md:36,101-105`에서 이를 구분한다. | https://ojs.aaai.org/index.php/AAAI/article/view/26453 ; https://arxiv.org/abs/2302.00776 ; https://doi.org/10.1609/aaai.v37i10.26453 ; refs , ; Firecrawl ID `01a22e58-9750-771f-998d-588f4751d711` |
| Bak, Greer, Mitra, Hybrid Cyberphysical System Verification with Simplex Using Discrete Abstractions. RTAS 2010,pp.143-152, conference 2010-04-12~15 | 성능 controller와 safety controller 사이의 전환을 hybrid abstraction/model checking으로 설계·검증한다. | Supervisor와 fallback을 분리하는 구조가 선행한다. Workcell의 permit lease·evidence lifetime·map/frame/clock epoch 구현은 별도 software contract이며 이 논문의 verified hybrid abstraction을 구현했다고 볼 수 없다. | https://mitras.ece.illinois.edu/research/2010/rtas_2010_simplex.pdf ; https://doi.org/10.1109/RTAS.2010.27 ; refs , ,  |
| Bae, Xi, Learning of physical health timestep using the LSTM network for remaining useful life estimation. RESS 226,108717, 2022-10 | Labeled timestep 대신 sensory history에서 학습한 PHT로 RUL estimation을 개선하며 배터리와 C-MAPSS를 평가한다. | Workcell의 causal health feature와 utility surrogate는 이 문제의 지식을 연결하는 adapter다. 원래 PHT LSTM이나 해당 두 데이터셋의 재현이 아니다. 제동 delay/deceleration regression 성능을 원 논문의 RUL 성능으로 표시하지 않는다. | https://www.researchwithrutgers.org/en/publications/learning-of-physical-health-timestep-using-the-lstm-network-for-r/ ; https://doi.org/10.1016/j.ress.2022.108717 ; refs ,  |
| Bae, Xi, Probability-Based Bounding Box with Confident Object Localization for Autonomous Navigation. ASME IDETC-CIE 2024, 3B, V03BT00A044, conference 2024-08-25~28 | NMS에서 제거된 candidate box의 위치·confidence 정보로 비대칭 localization extent를 만든다. BDD sample images에 평가한다. | Workcell의 directional 3D residual/occupancy contract는 별도 geometric support 표현이다. 실제 NMS 후보를 복원하거나 원 detector/ProbBBox를 재현했다는 근거가 없다. Learned quantile만으로 physical support를 좁히지 않는 code boundary를 설명할 수 있다. | https://www.researchwithrutgers.org/en/publications/probability-based-bounding-box-with-confident-object-localization/ ; https://doi.org/10.1115/DETC2024-143485 ; refs ,  |

Simplex의 더 이른 개념 출처로 Lui Sha, Using Simplicity to Control Complexity, IEEE Software 18(4),20-28, 2001-07, DOI https://doi.org/10.1109/MS.2001.936213를 함께 둘 수 있다. 공식 기관 metadata: https://experts.illinois.edu/en/publications/using-simplicity-to-control-complexity/ , ref . 이 페이지는 서지 검증용이며 algorithm 세부 설명은 읽은 Bak 논문에 근거한다.

일반 conformal finite-sample quantile를 설명해야 한다면 저자 자료 Angelopoulos and Bates, A Gentle Introduction to Conformal Prediction and Distribution-Free Uncertainty Quantification, arXiv 최초 2021-07-15, v6 2022-12-07을 보조 reference로 사용할 수 있다: https://arxiv.org/abs/2107.07511 ; https://people.eecs.berkeley.edu/~angelopoulos/publications/downloads/gentle_intro_conformal_dfuq.pdf ; refs , . 현재 검토에서는 abstract/metadata와 local quantile 구현을 연결했으며 별도의 conditional guarantee를 이 자료에서 끌어오지 않았다.

### Conformal 구현에서 직접 확인한 범위

`src/workcell_r_v12/selection.py:215-263`은 학습·정책선택 parent와 calibration parent를 분리하고, 선택된 non-defer population의 residual에 finite-sample rank ceil((n+1)coverage)를 적용한다. Policy fingerprint를 고정하고 calibration 후 정책이 바뀌면 거절한다. Exchangeable fixed non-defer population의 marginal 범위이며, started subset, per-input conditional, domain shift, physical safety 보장을 선언하지 않는다.

`specialty.py:192-221`은 동결된 3D shape와 parent별 단일 multivariate residual norm을 calibration한다. 축별 interval 세 개를 joint coverage로 곱하지 않는다. `specialty.py:409-414`는 독립 calibration unit을 correlated stop 40개가 아닌 session으로 두며 4 sessions의 95% quantile가 nonvacuous할 수 없음을 처리한다. `resolve_directional_occupancy:316-368`은 통계 quantile와 별도 물리 support attestation을 구분한다. 따라서 Workcell의 가치는 근거 단위를 보존하는 통합 계약에 있으며 conformal monitoring 자체의 최초 제안이라고 할 수 없다.

## 10. 라이선스·데이터 이용 조건의 확인된 사실

| 대상 | 공식 페이지가 말하는 조건 | 보고서 작성 시 주의 |
| --- | --- | --- |
| ORB-SLAM3 | 공식 repository README는 GPLv3를 명시한다. https://github.com/UZ-SLAMLab/ORB_SLAM3 , ref  | Local upstream reference의 LICENSE가 보존되어 있다. 논문 사용 인용, 소스 코드 license, third-party dependency license를 서로 대체하지 않는다. |
| TUM RGB-D 현재 페이지 | 2026-11-30 확인한 공식 License 절은 data CC BY 4.0, accompanying source BSD-2-Clause. https://cvg.cit.tum.de/data/datasets/rgbd-dataset , ref  | 2012 원 논문에는 CC BY 3.0으로 적혀 있다. 원 논문의 당시 표기와 현재 공식 배포 조건을 구분하여 기록한다. |
| ORB third-party 목록 | DBoW2와 포함된 g2o BSD, Sophus/Pangolin MIT, Eigen≥3.1.1 MPL2라는 목록을 제공한다. https://github.com/UZ-SLAMLab/ORB_SLAM3/blob/master/Dependencies.md , ref  | 이 목록의 OpenCV BSD 표기는 현재 사용한 OpenCV 4.13.0에 그대로 적용하면 안 된다. 각 package에 포함된 notice가 우선 검토 대상이다. |
| OpenCV 4.13.0 | 공식 license 페이지는 4.5.0 이상 Apache 2, 4.4.0 이하 3-clause BSD를 구분한다. https://opencv.org/license/ , ref  | 실제 사용 version에 맞게 표기한다. |
| Eigen, Pangolin, OpenSSL | Eigen 현 공식 페이지 MPL2, Pangolin 0.9.6 package.xml MIT, OpenSSL≥3.0 Apache v2. https://libeigen.gitlab.io/ ; https://github.com/stevenlovegrove/Pangolin/blob/master/package.xml ; https://docs.openssl.org/master/man7/ossl-guide-introduction/ | refs , , . 모든 전이 의존성의 배포 적합성 심사를 완료했다는 뜻은 아니다. |
| 논문 PDF | ORB 논문은 IEEE 저작권 표기, Donzé/Maler는 Springer 출판, ProbBBox 기관 기록은 ASME 저작권, Cairoli 2025는 CC BY open access 표기 | 본 보고서는 요약과 출처를 제공한다. 다른 논문의 그림·표를 그대로 재출판하는 허가를 가정하지 않고, Workcell 원시 결과에서 새 도식을 만드는 편이 적절하다. |

AAAI 본문 URL은 직접 open에서 access denied였지만 공식 검색 결과의 서지/abstract와 저자가 제출한 arXiv 페이지를 교차 확인했다. TUM tools URL은 일반 open timeout 뒤 Firecrawl로 공식 본문을 읽었다. ORB 특정 commit의 웹 README는 접근 실패했으며 upstream pin의 직접 근거는 local blob 검사와 build receipt다. 현재 upstream master의 README를 실험 당시 source revision 확인으로 대체하지 않는다.

## 11. 보고서용 그림 후보와 필요한 열

| 그림 후보 | 필요한 실제 자료 | 전달할 핵심 / 제한 |
| --- | --- | --- |
| Native pipeline 및 evidence gate 도식 | 위 §2 code map | RGB/depth→release→decode/queue→ORB→immutable packet→task gate와 offline evaluator의 분기를 보여준다. GT에서 tracking 또는 task binding으로 화살표를 그리지 않는다. |
| 동일 no-fault 사례의 service timeline | 사례 A 두 online.csv의 capture/release/decode/tracking/availability | Pipeline 중첩으로 대기가 줄어드는 구조. 출력 age를 연산시간과 구분한다. |
| Reset 인접 4행 timeline | 사례 B input367~370 및 map/pose_valid/source ID | Old-map invalid packet과 new-map valid pose의 구분. Physical re-registration은 미측정 상태로 표시한다. |
| 5정책 freshness–retention plot | compact JSON by_policy 또는 raw results | 점은 정책 평균과 aggregate retention, 색은 decode mode, 개별 run 점은 작은 보조 표식. 2 independent scenes를 caption에 명시한다. |
| Scene×fault paired small multiples | raw results에서 scene,fault_ms,repeat | 60을 합친 평균이 가리는 no-fault/blackout 차이와 fr2 long reset, shared-host 분산을 보여준다. |
| Within-map accuracy와 coverage 두 패널 | per_map_segments, pooled_within_map, shared_capture_quality_by_map | ATE 막대 단독을 피하고 segment counts와 GT-matched counts를 나란히 둔다. |
| Artifact provenance graph | protocol, build receipt, frozen_source_verification, execution, evaluation, compact receipt hashes | Upstream·local patch·binary·dataset·protocol·raw log·metric의 연결. Release packaging은 성능 실험과 별개 단계로 표시한다. |

논문 원그림을 복사할 필요 없이 위 원시 열과 code contract로 새 그림을 만들 수 있다. 이 검토에서는 그림이나 preview를 생성하지 않았다.

## 12. 연구 주장과 다음 비교의 우선순위

현재 가장 방어 가능한 기술 문장은 “고정 ORB-SLAM3 RGB-D replay에서 input identity와 map-reset publication의 일관성을 보존하면서, 비동기 decode FIFO로 입력 drop 없이 fresh-valid pose availability를 개선했다”이다. 두 장면, 짧은 clip, 반복 host timing이라는 범위를 같은 문단에 둔다.

연구 질문은 “입력 지연, drop, map transition, coordinate registration을 별개 계약으로 다룰 때 downstream decision의 유효성과 가용성을 어떻게 유지할 수 있는가”가 더 설득력 있다. Timestamp refresh, queue latest, safety filter, STL robustness, conformal calibration 각각의 존재 자체를 독창성으로 삼지 않는다. 전체 계약의 형식적 속성과 결정에 미치는 효과는 아직 추가 비교가 필요하다.

최소 결정적 비교는 다음과 같다. 첫째, 동일 service trace 또는 통제된 load에서 FIFO/latest/async FIFO를 대조하여 decode 중첩과 host-order 효과를 분리한다. 둘째, zero-image blackout과 별도 지연 주입을 분리하고 어려운 독립 장면과 긴 trajectory에서 retention, shared-capture accuracy, map continuity를 함께 비교한다. 셋째, 실제 외부 task anchor와 qualified producer를 갖춘 상태에서 fresh-valid와 task-ready를 나란히 측정한다. 넷째, timestamp·map-binding을 무시하는 소비자와 계약을 적용하는 소비자를 같은 reset trace에서 비교하되 물리 안전성은 측정한 범위를 넘어 주장하지 않는다. 이 항목들은 후속 연구 제안이며 이번 검토에서 실행하지 않았다.
