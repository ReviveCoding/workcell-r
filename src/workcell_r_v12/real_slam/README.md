# Workcell-R native SLAM

## Current status, 2026-11-30

The corrected native producer has been built and the previously failing fr2_desk 2-second blackout replay now completes with all 577 inputs processed. The replay exercised a real map change and frame replacement; the immutable request identity stayed consistent and the replaced-frame publication remained invalid. Python focused checks pass 10/10, and the assertion-enabled native publication self-test passes. The initial Release queue self-test was execution-only; the post-matrix assertion-enabled rerun passed.

All 60 registered corrected-binary runs completed with return code 0, and all 60 raw packet/count/clock/artifact audits passed. Its independent scenes remain fr1_xyz and fr2_desk; repetitions and policies are not independent environments. Final per-map accuracy, fresh-valid availability, backlog, reset, relocalization, and raw-audit results are recorded in the [dated continuation report](../../../docs/NATIVE_CONTINUATION_20261130.md). Runtime producer qualification and physical task-frame evidence remain absent.

Across twelve runs per configuration, asynchronous FIFO raises mean fresh-valid availability from 64.2708% to 94.3125% relative to synchronous FIFO while retaining all 7,026 inputs. Median run-level publication-age p95 changes from 404.240 ms to 49.472 ms. These are shared-host development measurements from two independent scenes. Per-map alignment can hide inter-map drift, and fresh-valid tracking is not a physical task-ready certificate.

The sections below preserve the earlier v0.11 development record, including its zero-run preflight and service-trace study. Statements about unavailable native assets in those sections describe that earlier checkpoint.

## Historical v0.11 development record

## 완료 범위

이번 변경은 이미지 decode와 tracking 사이의 유한 큐, producer 내부의 pose와 map 상태 묶음, 외부 작업 좌표 등록, 재현 가능한 지연 분석 및 native 후속 실험 경로를 추가한다. v0.9와 v0.10 코드는 수정하지 않는다.

새 ORB-SLAM3 이미지 실행은 0회다. 원래 RGB-D 이미지, vocabulary, 전체 ORB source 및 새 native binary가 준비되지 않아 native preflight는 `BLOCKED_NATIVE_ASSETS`로 종료했다. 일반 C++ queue와 합성 동시성 시험은 실제 컴파일하여 실행했고, 보존된 실측 service-time 기록으로 별도의 큐 타이밍 가상 실험을 수행했다. 두 결과를 실제 SLAM 정확도 개선으로 합치지 않는다.

## 1. 유한 decode 큐

`native/bounded_decode_queue.hpp`는 한 개의 decode worker와 한 개의 순차 tracking consumer를 제공한다. 모든 입력은 RGB와 depth 중 늦은 timestamp 이후에만 decode를 시작한다. 먼저 받은 메타데이터는 큐 선택에 사용할 수 있지만 미래 이미지를 미리 decode하지 않는다.

decoded queue는 기본 3개로 제한한다. 동시에 작업 중인 decode 한 개와 tracking 한 개를 포함해 image payload 수의 상한은 5개다. RGB-D 이미지 크기에 따른 byte 상한은 실제 센서 설정에서 별도로 정해야 한다. 큐에서 오래된 입력을 버린 경우 input index와 결정 시각, 원인을 남긴다. 새 capture를 tracking한 뒤 오래된 capture를 다시 삽입하는 경로는 없다. decoder 예외는 consumer에 전달하고 worker를 정리한다.

FIFO, latest, fresh_gap 세 정책과 sync, async decode 모드를 구현했다. fresh_gap은 이미 도착한 입력 중 capture 간격 목표를 만족하는 가장 최근 입력을 선호한다. 그 입력이 너무 오래되면 freshness를 우선하고 간격 목표를 넘긴 사실을 기록한다. 간격과 신선도를 언제나 동시에 만족한다고 주장하지 않는다. native consumer는 직전에 실제로 관측한 tracking 상태가 불안정하면 간격 목표를 더 짧게 한다.

ORB-SLAM3의 Tracking, LocalMapping, LoopClosing 스레드는 원래 존재한다. 이번 추가 병렬화는 이들 스레드를 새로 만들었다는 의미가 아니라 RGB-D decode를 순차 tracking 호출과 겹치는 구현이다. 근거는 pinned ORB-SLAM3 `src/System.cc`의 기존 스레드 초기화와 v0.9 `rgbd_replay.cc`의 순차 decode 경로다.

## 2. 타이밍 실험 결과와 해석

입력 기록은 정확히 다음 8개다. 이름에 nofault가 붙은 4개는 v0.9의 실제 원본 장면 실행 기록이다. v0.10의 8회 native 실행이 두 장면을 포함했다는 뜻이 아니다.

| 출처 | 장면과 조건 | 기록 수 |
| --- | --- | ---: |
| `workcell_r_v09/real_slam/results/fr1_xyz_fifo_r0/online.csv`, `fr1_xyz_fifo_r1/online.csv` | TUM freiburg1_xyz, 원래 no-fault 실행 | 2 |
| `workcell_r_v09/real_slam/results/fr2_desk_fifo_r0/online.csv`, `fr2_desk_fifo_r1/online.csv` | TUM freiburg2_desk, 원래 no-fault 실행 | 2 |
| `workcell_r_v10/real_slam/resource_retry_results/blackout_500ms_fifo_r0/online.csv`, `blackout_500ms_fifo_r1/online.csv` | freiburg2_desk, 0.5초 blackout | 2 |
| `workcell_r_v10/real_slam/resource_retry_results/blackout_2000ms_fifo_r0/online.csv`, `blackout_2000ms_fifo_r1/online.csv` | freiburg2_desk, 2초 blackout | 2 |

각 기록을 첫 20초로 잘라 5개 큐 구성에 똑같은 per-frame decode 및 post-decode service duration을 공급했다. 모든 입력 frame의 service time이 실제 FIFO 실행에서 관측되었음을 확인했고, 누락된 frame 시간을 새로 만들어 채우지 않았다. 총 40개 실행은 실제 이미지 재실행이 아니라 discrete-event 타이밍 가상 실험이다.

| 정책 | 신선 timestamp를 가진 결정 시점 | 비율 | 기록별 publication age p95의 중앙값 | 기록별 capture gap p95의 중앙값 | 처리 frame 수 |
| --- | ---: | ---: | ---: | ---: | ---: |
| sync FIFO | 1,041 / 3,200 | 32.531% | 2,517.05 ms | 36.23 ms | 4,650 |
| sync latest | 3,168 / 3,200 | 99.000% | 80.61 ms | 68.02 ms | 4,116 |
| async FIFO | 3,038 / 3,200 | 94.938% | 94.32 ms | 36.23 ms | 4,650 |
| async latest | 3,164 / 3,200 | 98.875% | 59.71 ms | 44.52 ms | 4,562 |
| async fresh_gap | 3,163 / 3,200 | 98.844% | 61.25 ms | 44.52 ms | 4,568 |

표의 분모는 8개 기록 각각의 20 Hz 결정 grid 400개다. 3,200개 결정점이 독립 장면이나 독립 native 실험이라는 의미는 아니다. 신선도는 200 ms 기준이며 이 타이밍 가상 실험에는 새 tracking validity 예측이 없다. 따라서 `fresh OK tracking`, `task-ready`, 실제 안전 제어의 분모로 바꾸어 읽을 수 없다.

async FIFO는 같은 모든 frame을 유지하면서 decode의 직렬 병목을 줄이는 후보로 의미가 있다. async latest는 8개 service trace 모두에서 sync latest보다 publication age p95와 capture gap p95가 작았다. 그러나 aggregate fresh-decision count는 3,168에서 3,164로 4개 감소했다. fresh_gap도 latest보다 모든 지표가 좋지 않았다. 따라서 현재 근거는 async decode 구현의 native 확인 우선순위를 높이지만 fresh_gap을 자동으로 기본값으로 승격하지 않는다.

service duration은 실제로 순서, skip, 지도 상태, host contention, decode와 tracking의 자원 경쟁에 따라 달라질 수 있다. 가상 실험은 이를 일정한 외생 입력으로 둔다. native ATE, RPE, relocalization, map reset, recovery, 실제 CPU 지연의 개선 수치는 이번 결과에서 만들어 내지 않는다. 자세한 40개 결과, 입력 SHA256, paired 차이는 `results/service_trace_v1`에 있다.

## 3. producer 내부 snapshot

`patch_atomic_publication.py`는 ORB-SLAM3 commit `4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4`의 4개 소스 파일을 Git blob SHA로 확인한 뒤 patch를 생성한다. 원본 참조는 `upstream_reference`, patch와 변환한 소스는 `results/atomic_patch`에 보존한다. 원본 GPL license도 함께 둔다.

새 packet은 `Tracking::Track()`이 이미 보유한 source map의 `mMutexMapUpdate` 범위 안에서 pose, tracking state, map ID, revision을 한 값으로 복사한다. scope-exit 객체가 기존 lock 뒤에 선언되어 정상 종료와 lock 획득 후 조기 종료에서 모두 map unlock 전에 실행된다. lock 획득 전 조기 종료는 현재 capture의 invalid packet을 반환하며 이전 성공 packet을 재사용하지 않는다. consumer는 나중에 별도 mutable map 상태를 다시 읽어 과거 pose와 섞지 않는다.

이 구현은 before와 after counter가 같다는 이유로 atomic flag를 켜는 방식과 다르다. 하지만 모든 실제 ORB map writer의 lock 규약, reset과 loop closure 중의 동시성, native 빌드까지 확인한 것은 아니다. `publication.py`는 binary와 patch SHA에 묶인 별도 producer qualification이 없으면 lock-scope field가 true여도 atomic authorization을 주지 않는다. 합성 fixture qualification은 기본 경로에서 거부된다.

현재 `runtime_atomic_qualification=false`다. 일반 C++ scope 순서 및 합성 writer/producer/consumer 전달 시험의 성공을 실제 ORB producer 검증으로 승격하지 않는다. map revision과 coordinate epoch의 별도 의미도 이번 버전에서 임의로 재정의하지 않았다. 기존처럼 map identity 또는 revision 변화는 외부 frame binding을 무효화한다.

## 4. 외부 작업 좌표 등록

`registration.py`에는 독립적인 물리 landmark의 map 좌표와 workcell 좌표를 이용한 metric rigid SE(3) 등록을 구현했다. scale을 맞추지 않는다. bounded RANSAC과 Kabsch fitting으로 fit outlier를 제외하고, fit에 쓰지 않은 별도 landmark에서 결과를 확인한다. 같은 observation이나 같은 물리 landmark를 fit과 validation에 중복 사용할 수 없다. 미래 또는 오래된 관측, 서로 다른 session/map/revision/calibration, 퇴화한 collinear anchor, 독립 검증 실패를 거부한다.

fit RMSE나 held-out 최대 residual을 물리적인 오차 support로 해석하지 않는다. 작업 좌표 binding에는 별도로 교정된 translation/rotation error bound가 필요하다. `RegisteredTaskFrameGate`가 이 bound를 최초 binding뿐 아니라 이후 모든 decision에 붙여 전달하고, 만료나 map 변경에 따라 지운다. 회전 오차는 원점에서 point까지의 거리를 사용해 위치 오차로 전파한다.

등록 오차만 있어서는 SLAM pose 자체의 오차 support까지 완성되지 않는다. 출력에는 `total_task_pose_error_bound_m=null`, `physical_control_support_complete=false`를 남긴다. 이 코드가 있다는 사실만으로 실제 물리 제어를 승인하지 않는다. 현재 실제 fiducial 측정이나 독립 workcell anchor 데이터는 없으며 검증에 사용한 좌표는 합성 fixture다. 평가용 TUM ground truth와 자동 identity transform은 등록 근거로 받아들이지 않는다.

## 5. native 후속 실험 경로

`native/rgbd_replay_v11.cc`는 위 decode queue와 source patch의 `TrackRGBDWorkcell`을 연결한 wrapper다. `native_study.py`는 두 개의 서로 다른 장면, 0초 no-fault, 0.5초와 2초 blackout, 5개 queue/decode 구성, 두 반복을 실행하도록 구성했다. 반복 순서를 뒤집고 native process를 하나씩 실행하며 실제 load를 기록한다. 공유 host의 load 기록이 동일 부하를 증명하지는 않는다.

`evaluate_native.py`는 실제 완료한 실행만 받아 online publication의 ATE, 1초 RPE, fresh-valid decision fraction, capture gap, 최초 및 0.5초 구간을 걸친 연속 sampled recovery를 계산한다. 같은 scene/fault/repetition에서 정책 간 공통 capture index로 다시 정확도를 비교한다. TUM GT는 실행이 모두 끝난 뒤 별도 scoring에서만 읽는다. GT를 이용한 SE(3) 평가 정렬은 작업 좌표 등록이 아니다.

현재 실행을 요청한 preflight의 authoritative 결과는 `results/native_preflight_v4/execution.json`이다. v1부터 v3는 개발 중 경로명, source-closure 등록, 입력 준비 경로를 보완하기 전의 preflight를 보존한 것이며 모두 실제 native 실행 0회다. 새 ATE/RPE 결과 파일은 만들지 않았다.

## 6. 패키지를 푼 뒤 native 실행을 준비하는 경로

`inputs/TUM1.yaml`과 `inputs/TUM2.yaml`은 ORB-SLAM3의 위 pinned commit에서 가져온 공식 설정이다. Git blob와 SHA256을 검증했으며 `inputs/official_config_provenance.json`에 출처를 기록했다. 두 SHA256은 v0.9 원래 실행 protocol에 등록된 값과 같다. 따라서 사용자가 별도로 설정 파일을 만들 필요가 없다.

`associations.py`는 실제 dataset의 `rgb.txt`와 `depth.txt`에 적힌 timestamp와 image filename을 읽어 20 ms 이내의 고유 RGB-D pair를 만든다. timestamp 문자열과 파일 경로를 그대로 보존하며 파일이 실제로 없으면 결과를 만들지 않는다. 선택된 파일의 크기와 SHA256을 기록하지만 실제 image decode 성공 여부는 native 실행에서 확인한다. 기존 로그로 이미지 파일명을 추정하거나 가상 이미지로 빈 자리를 채우는 경로는 없다. 동일한 association 결과는 재사용하고, 같은 경로에 다른 결과가 있으면 덮어쓰지 않는다.

`native_setup.py`는 준비 작업을 두 단계로 제공한다. `build`는 CMake, C++ compiler, Git 및 OpenCV, Eigen, Pangolin, OpenSSL, Boost serialization 의존성을 먼저 검사한다. 정확한 upstream commit과 알려진 source 상태를 확인하고, 명시된 별도 clone에만 producer patch를 적용한다. v0.8, v0.9, v0.10 경로는 수정할 수 없다. 기본 build 병렬도는 1이며 각 단계와 전체 build에 timeout이 있다. timeout은 해당 process group을 종료한다. upstream `build.sh`의 무제한 `make -j`를 그대로 실행하지 않는다. build가 성공해도 상태는 `NATIVE_BINARY_BUILT_UNQUALIFIED`이며 runtime atomic qualification은 별도다.

`prepare`는 실제 데이터 경로로부터 association 파일과 실행 manifest를 만든다. 제공된 별도 ORB clone에 vocabulary 압축 파일이 이미 있으면 정해진 단일 `ORBvoc.txt` member만 풀 수 있다. 파일을 다운로드하거나 시스템 package를 자동 설치하지 않는다. raw timestamp가 없으면 association은 생성 대기 항목으로 남고, 준비되지 않은 설정 파일을 외부 blocker처럼 보고하지 않는다.

전체 ORB source와 빌드 의존성, 공식 TUM 데이터는 외부 입력이다. source는 별도 clone에 pinned commit을 checkout하여 준비한다. 데이터 루트에는 `rgbd_dataset_freiburg1_xyz`, `rgbd_dataset_freiburg2_desk`가 있고 각 디렉터리에 실제 `rgb.txt`, `depth.txt`, RGB/depth 이미지가 있어야 한다. 다른 위치의 입력은 아래 option으로 지정할 수 있다.

```bash
git clone https://github.com/UZ-SLAMLab/ORB_SLAM3.git workcell_r_v11/real_slam/external/ORB_SLAM3
git -C workcell_r_v11/real_slam/external/ORB_SLAM3 checkout 4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4
python3 -m workcell_r_v11.real_slam.native_setup build --orb-root workcell_r_v11/real_slam/external/ORB_SLAM3 --build-root workcell_r_v11/real_slam/native/build --jobs 1 --stage-timeout 600 --total-timeout 2400 --execute
python3 -m workcell_r_v11.real_slam.native_setup prepare --data-root workcell_r_v11/real_slam/external/data --orb-root workcell_r_v11/real_slam/external/ORB_SLAM3 --binary workcell_r_v11/real_slam/native/build/wrapper/workcell_rgbd_replay_v11 --out workcell_r_v11/real_slam/inputs/prepared
python3 -m workcell_r_v11.real_slam.native_study --manifest workcell_r_v11/real_slam/inputs/prepared/manifest.json --out workcell_r_v11/real_slam/results/reproduction_native --execute
python3 -m workcell_r_v11.real_slam.evaluate_native --out workcell_r_v11/real_slam/results/reproduction_native
```

첫 build command에서 `--execute`를 빼면 patch와 build를 하지 않고 의존성과 source 상태만 검사한다. 외부 설치 prefix는 `--prefix-path`를 반복하여 지정할 수 있다. 새 실행과 build마다 새 결과 경로를 사용하여 이전 실패 receipt를 보존한다. 현재 dependency probe와 준비 실행 결과는 `results/native_build_preflight_v1`, `results/native_setup_v1`에 있다. 실제 native 이미지 실행이 완료되지 않았으면 evaluator가 정확도 값을 만들지 않는다.

현재 환경에서는 g++와 Git은 확인했으나 PATH에서 CMake 실행 파일을 찾지 못했다. 따라서 CMake를 통한 OpenCV 등의 library 탐색은 실행하지 않았고 그 설치 여부를 판정하지 않았다. build receipt는 `BLOCKED_BUILD_TOOLS`와 `BLOCKED_ORB_SOURCE`를 기록하며, native build를 실행했다고 표시하지 않는다.

## 7. 검증 및 재실행

Python 계약 시험 21개가 통과했다. 여기에는 실제 timestamp와 파일을 요구하는 association builder, 공식 설정 hash, baseline 변경 차단, build timeout이 포함된다. C++은 g++ 14.2.0으로 `-std=c++17 -O2 -Wall -Wextra -Werror -pthread` 옵션을 사용해 컴파일했고, 6개 queue configuration과 decoder 예외, scope 종료 순서, 합성 concurrent handoff가 통과했다. CPU 스케줄에 따라 C++ fixture의 처리 frame 수와 소비한 packet 수는 바뀔 수 있으며 성능 비교용 통계로 사용하지 않는다.

보존된 40개 타이밍 결과의 별도 verifier는 입력/source hash, release 이전 decode 금지, 순차 tracking, 각 frame의 최종 disposition, 정확한 측정 service duration 재사용, 큐 상한, age/gap/decision 지표를 250,352회 검사했다. 최대 산술 차이는 약 1.78e-15이며 결과는 PASS다. 이 수치는 `independent_verification.json`의 명시적 검사 횟수다.

```bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 python3 -m pytest -q workcell_r_v11/tests/test_slam_v11.py
g++ -std=c++17 -O2 -Wall -Wextra -Werror -pthread workcell_r_v11/real_slam/native/queue_selftest.cc -o /tmp/workcell_queue_selftest
/tmp/workcell_queue_selftest
PYTHONDONTWRITEBYTECODE=1 python3 -m workcell_r_v11.real_slam.verify_trace_study --out workcell_r_v11/real_slam/results/service_trace_v1
```

새 타이밍 실험은 새 output directory를 지정한다. native 실행 역시 실제 파일이 준비되어야 하며 `--execute`가 있어도 preflight가 실패하면 실행 성공으로 기록하지 않는다.

```bash
python3 -m workcell_r_v11.real_slam.trace_study --out workcell_r_v11/real_slam/results/reproduction_timing
python3 -m workcell_r_v11.real_slam.native_study --out workcell_r_v11/real_slam/results/reproduction_native --execute
python3 -m workcell_r_v11.real_slam.evaluate_native --out workcell_r_v11/real_slam/results/reproduction_native
```

## 1차 근거

- ORB-SLAM3 pinned source: https://github.com/UZ-SLAMLab/ORB_SLAM3/tree/4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4
- ORB-SLAM3 upstream build 순서: https://github.com/UZ-SLAMLab/ORB_SLAM3/blob/4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4/build.sh
- 공식 TUM camera 설정: `inputs/official_config_provenance.json`
- ORB-SLAM3 논문: https://arxiv.org/abs/2007.11898
- TUM RGB-D 평가 도구와 정의: https://cvg.cit.tum.de/data/datasets/rgbd-dataset/tools
- v0.9 실제 입력 및 실행 protocol: `workcell_r_v09/real_slam/results/protocol.json`
- v0.10 실제 blackout 실행 protocol: `workcell_r_v10/real_slam/resource_retry_results/protocol.json`
- 이번 입력 hash, 설정, 결과: `results/service_trace_v1/protocol.json`, `summary.json`, `independent_verification.json`
- atomic source 변환 검증: `results/atomic_patch/patch_verification.json`
- 현재 native preflight: `results/native_preflight_v4/execution.json`
