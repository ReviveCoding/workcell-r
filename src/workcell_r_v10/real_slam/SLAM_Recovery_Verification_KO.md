# Workcell-R v0.10 SLAM 복구 처리 구현·검증

새로운 실제 RGB-D native 실행 8회를 완료했고 별도 원시 로그 검증 27,025개를 통과했다. 이전 두 SIGKILL 시도는 별도 보존했다. 같은 20초 clip과 같은 장애 onset에서 FIFO와 latest를 비교했다.

0.5초 장애에서는 latest가 두 반복 모두 신선한 자세를 약0.057초와0.059초 뒤 다시 제공했다. FIFO는 추적이 재개됐지만 신선한 자세의 복구는 관측 구간 끝까지 없었다. 2초 장애에서는 두 정책 모두 새 지도를 만들었고, latest의 최초 신선도 회복이 FIFO보다 빠르지 않았다. 전체 좌표 연속성의 손실은 약0.9m의 전역 ATE로 드러났다. 외부 작업 좌표 정합과 원자적 pose-map 생산자 증거가 없으므로 새 task-frame gate의 실제 작업 권한은 모든 실행에서0이었다.

## 1. 완료한 구현과 검증 범위

contracts.py는 실제 online publication의 인과적 입력 검사, task-frame lifecycle, 명시적 외부 FrameBinding, 신선도와 복구 지표를 제공한다. 기본 gate는 다음 조건을 모두 요구한다.

1. Pose가 실제로 발행돼 현재 시각에 사용 가능함.
2. 최신 tracking 상태가 OK이고 원래 capture age가200ms 이하임.
3. Tracking 전후 map ID와 revision이 일치함.
4. Pose와 map을 원자적으로 연결한 생산자 계약이 있음.
5. 현재 map·revision·lifecycle epoch·참조 publication과 연결된 독립 외부 작업 좌표 정합이 있음.
6. 정합이 참조 pose 발행 이후 검증됐으며 현재 만료되지 않음.

Invalid, stale, 지도 변경, 정합 만료는 작업 권한을 취소한다. 새 OK pose가 이전 정합을 자동 복원하지 않는다. 지도 초기화 뒤 identity transform을 만들거나 평가용 GT를 정합 증거로 사용하지 않는다. 외부 정합을 제공하는 호출자는 그 측정 증거의 타당성을 책임져야 한다.

Native before/after counter는 원자적 pose-map 증거가 아니다. 현재 reader는 atomic_pose_map=False를 보존한다. 명시적인 require_atomic=False 모드는 snapshot-only 진단으로 표시되며 물리 동작의 허가나 안전 보장이 아니다.

| 검증 경로 | 결과 |
|---|---:|
|집중 동작 테스트|18개 통과|
|기존 v0.9 실측 stream 계약 재생|10개,15,150 publication|
|기존 측정 재생 검증|30,340개 통과|
|새 native 재시도|8회 완료,해당 재시도 실패0|
|새 native 원시 검증|27,025개 통과|
|저장 pose와 GT의 이동식 정확도 재계산|32개 metric block, 541개 검사 통과, 최대 수치 차이 0|
|이전 불완전 native 시도|SIGKILL2회,별도 보존|
|외부 정합 없이 허가된 실제 task pose|0개|

기존10개 stream의 계약 재생은 새로운 native 실행과 별도이다. 이전 측정을 새로 실행한 결과로 세지 않았다. 허가0개는 누락된 계약을 허용하지 않는 소프트웨어 동작이며 생산적인 통합 제어의 입증은 아니다.

## 2. 고정한 새 native 실험

같은 freiburg2_desk 원본에서20초 제한 clip을 사용했다. 실제 마지막 RGB capture는19.973112초이고 각 실행의 입력은577쌍이다. Blackout onset은10초이며 길이는0.5초 또는2초다. 해당 구간의 RGB와 depth를 모두0으로 바꾸고 원래 timestamp를 유지했다. 원래 카메라 설정·ORB-SLAM3 binary·추정 및 매칭 임계값은 바꾸지 않았다.

각 길이에 FIFO/latest를 두 번 실행했다. 첫 반복은 짧은 장애부터 FIFO/latest 순서, 두 번째 반복은 긴 장애부터 latest/FIFO 순서다. Viewer를 열지 않았고 원래 영상은 읽기 전용으로 재사용했다. 실행 전 protocol과 source·input·binary 해시를 고정했다.

이 재시도 동안 부모의 streaming 주 연구가 함께 실행됐다. 전용 호스트나 동일 부하를 보장한 실험은 아니다. 반복 순서 반전으로 모든 부하 차이를 제거했다고 주장하지 않는다. 8회는 한 장면의 반복이며8개 독립 장면이 아니다.

| 장애·반복·큐 | 처리/입력 | 폐기 | 실제 처리한 blackout frame | OK publication |
|---|---:|---:|---:|---:|
|0.5초·r0·fifo|577/577|0|15|562|
|0.5초·r0·latest|501/577|76|15|486|
|2초·r0·fifo|577/577|0|60|485|
|2초·r0·latest|547/577|30|60|455|
|2초·r1·latest|480/577|97|53|420|
|2초·r1·fifo|577/577|0|60|485|
|0.5초·r1·latest|553/577|24|15|538|
|0.5초·r1·fifo|577/577|0|15|562|

입력 장애 구간은 정책 간 동일하지만 latest가 보존한 프레임은 다를 수 있다. 이 차이는 queue 정책의 일부다. 처리하지 않은 프레임을 tracking 성공으로 포함하지 않았다. 초기화 시간은 센서 replay 전에 별도로 발생하며5.008∼11.152초였다. 아래 freshness는 cold-start를 포함한 제품 지표가 아니다.

## 3. 추적 재개, 신선도 회복, 작업 좌표 준비

복구 기준 시각은 원래 RGB clock에서10.5초 또는12초다. 복원 이후 capture를 가진 OK publication의 최초 발행 시각으로 tracking recovery를 계산한다. Fresh recovery는 그중 발행 시 capture age가200ms 이하인 첫 시각이다. 첫 회복은 지속 회복을 뜻하지 않는다.

| 장애·반복·큐 | 첫 OK 지연,초 | 첫 fresh 지연,초 | 첫 OK pose age,초 | map ID | 재지역화 로그 |
|---|---:|---:|---:|---|---:|
|0.5초·r0·fifo|0.949331|미관측|0.944714|0|1|
|0.5초·r0·latest|0.056571|0.056571|0.051954|0|1|
|2초·r0·fifo|1.089726|1.089726|0.021080|0, 1|0|
|2초·r0·latest|1.100725|1.100725|0.032079|0, 1|0|
|2초·r1·latest|1.319123|1.319123|0.050221|0, 1|0|
|2초·r1·fifo|1.090324|1.090324|0.021678|0, 1|0|
|0.5초·r1·latest|0.059360|0.059360|0.054743|0|1|
|0.5초·r1·fifo|1.667486|미관측|1.662869|0|1|

관측된 최초 fresh publication은 모두 before/after snapshot도 일치했다. 이 일치는 원자적 pose-map 연결이나 기존 task-frame 복원을 증명하지 않는다.

0.5초 FIFO의 복원 후 OK publication은 반복별285개지만 fresh publication은 둘 다0개다. 각각 마지막 발행22.757827초와22.612506초까지 회복이 관측되지 않아 first_fresh_delay=null, right_censored=true로 남겼다. Latest의 복원 후 fresh publication은208/213,261/261이다.

2초 장애에서는 네 실행 모두 map0에서map1로 바뀌고 재지역화 성공 로그는0이었다. Fresh pose가 다시 나오는 것은 새 지도에서의 추적 재개다. FIFO보다 latest의 최초 회복이 빠르다고 주장할 수 없다. 외부 작업 좌표 정합은 제공되지 않았으며 task-ready publication과 decision은 모두0이다.

| 장애·반복·큐 | Fresh-valid / 전체400 decision | Fresh+snapshot 일치 /400 | Task-ready |
|---|---:|---:|---:|
|0.5초·r0·fifo|9/400, 2.25%|9/400, 2.25%|0|
|0.5초·r0·latest|353/400, 88.25%|340/400, 85.00%|0|
|2초·r0·fifo|204/400, 51.00%|195/400, 48.75%|0|
|2초·r0·latest|336/400, 84.00%|323/400, 80.75%|0|
|2초·r1·latest|305/400, 76.25%|296/400, 74.00%|0|
|2초·r1·fifo|227/400, 56.75%|219/400, 54.75%|0|
|0.5초·r1·latest|387/400, 96.75%|370/400, 92.50%|0|
|0.5초·r1·fifo|14/400, 3.50%|14/400, 3.50%|0|

20Hz의400개 결정 시점은 각 정책에서 동일하다. 각 시점에 이미 발행된 최신 pose만 사용하고 최신 invalid를 과거 valid로 대체하지 않는다. Capture 이후200ms 한도는 위치·장비 안전의 충분조건이 아니며, 이 구현은 독립 객체 점유나 물리 액추에이터와 결합된 시스템을 아직 측정하지 않는다.

## 4. 같은 capture 시점으로 비교한 정확도

FIFO/latest의 capture timestamp 교집합과 같은 GT 대응 집합을 사용했다. 각 trajectory를 별도의 SE(3) 변환으로 정렬하고 scale은1로 고정했다. 동일 global transform을 강제로 공유하는 비교가 아니다. Online은 당시 발행된 pose이고 final은 사후 최적화 결과이다.

| 장애·반복 | 공통 capture online/final | GT 대응 online/final | Online ATE FIFO/latest,mm | Final ATE FIFO/latest,mm |
|---|---:|---:|---:|---:|
|0.5초·r0|486/487|394/394|13.139/11.952|11.750/9.637|
|2초·r0|455/456|379/379|893.702/893.365|890.840/889.992|
|0.5초·r1|538/539|457/457|10.461/12.365|8.106/10.775|
|2초·r1|420/421|335/335|940.432/951.540|937.790/948.146|

2초 장애의 전역 ATE는 약0.9m다. 이는 새 지도에서 pose가 다시 OK가 되어도 원래 좌표 연속성이 복구되지 않았다는 문제를 포함한다. 단일 map 안의 국소 drift만 측정한 값으로 해석하면 안 된다. 짧은 장애에서는 online ATE의 우열이 반복에 따라 달랐다.

RPE는 기존 고정 evaluator의1초 최근접 endpoint,0.02초 허용 오차 규칙을 사용한다. 수학적 정의는 TUM RPE이지만 역사적 공식 CLI의 모든 pair-selection 기본값과 동일하다는 주장은 하지 않는다.

| 장애·반복 | 공통 RPE pair | Online RPE 위치 FIFO/latest,mm | Final RPE 위치 FIFO/latest,mm | Online RPE 회전 FIFO/latest,deg | Final RPE 회전 FIFO/latest,deg |
|---|---:|---:|---:|---:|---:|
|0.5초·r0|263|13.994/14.201|10.417/9.342|0.6019/0.6453|0.5841/0.5627|
|2초·r0|269|13.045/13.185|9.120/9.309|0.6140/0.5974|0.5422/0.5646|
|0.5초·r1|354|12.556/12.946|9.425/9.229|0.6192/0.5755|0.5822/0.5736|
|2초·r1|209|13.601/14.708|9.665/9.954|0.6396/0.6770|0.5922/0.6046|

Online translational RPE는 네 비교 모두 latest가 소폭 더 크다. 따라서 신선도 개선을 위치 정확도 개선으로 바꾸어 설명하지 않는다. 국소1초 RPE가 작아도 map reset에 따른 전역 좌표 단절은 남을 수 있다. 최종 궤적 개선도 온라인 제어 입력에 소급하지 않는다.

GT가 없는 구간은 제외했으며 오차0으로 세지 않았다. 공통 frame 재평가는 평가 시점의 차이를 줄이지만 이전 입력 프레임, background map 최적화, 실행별 호스트 부하 차이를 제거하지 않는다. 대응되는 no-fault 실행이 없으므로 blackout 자체의 절대 손실을 추정하는 인과 실험도 아니다.

## 5. 보존한 실패와 자원 조건 변화

| 이전 시도 | 결과 |
|---|---|
|30초 clip 첫0.5초 FIFO|238.967초 후 SIGKILL,810개 완전한 online 행 보존, 완료 metadata와 final trajectory 없음|
|별도20초 clip 첫0.5초 FIFO|38.874초 후 SIGKILL, Vocabulary 이후 Atlas 초기화 중 종료, online 행 없음|

두 시도의 protocol·receipt·부분 원시 출력은 results와resource_results에 보존했다. 이 시도들을 완료된 stream의 회복 실패율이나 paired 성능에 합치지 않는다. 초기 SIGKILL 원인은 확정하지 못했다. OOM counter와 cgroup 한도는 노출되지 않았다.

이후 MemAvailable이 약1.34GB에서5GB 이상으로, load average가 약28∼33에서약5.8로 개선됐다. 관측 가능한 AS/DATA/CPU rlimit은unlimited였다. cgroup 제한이 없다는 사실까지 확인한 것은 아니다.

이 실질적인 자원 변화 후 새 resource_retry_results에 같은20초 physical/evaluation plan을 별도 등록했다. 변경은 새 output/provenance와 현재 부모 주 연구가 함께 실행된다는 runtime 설명이다. 알고리즘·센서 설정·입력 시간창·fault·순서·평가 지표는 유지했다.

매 실행 전 MemAvailable≥3.5GB를 확인했고 실행 중0.6GB 미만이면 중단하도록 했다.2초 간격으로 MemAvailable과 native RSS를 기록했다. 첫 native 오류 시 나머지를 중단하는 규칙을 고정했다.8회 모두 오류 없이 끝났으며 최소 관측 MemAvailable은약4.59GB, native sampled peak RSS는약0.58∼0.59GB였다. 실제 peak 전체를 연속 측정한 것은 아니다. 실행 wall은25.437∼31.360초였다.

## 6. 재현과 검증의 범위

resource_retry_results/verification.json은27,025개 검사에서PASS이다. 원래 workspace의 고정 source·binary·입력 해시, 입력 처리/폐기 분할, 인과적 발행 시각, 보존된 capture age, first recovery, censoring, 결과 파일 해시를 확인했다. ATE/RPE는 별도 검증돼 있던 v0.9 evaluator를 그대로 사용했다.

verify_recovery_logs_portable.py는 이동한 패키지에서 원시 로그와 포함된 source·association을 검사한다. 결과 status는RAW_LOG_PASS이고 제외된 외부 binary·이미지·기타 prerequisite를 별도로 나열한다. 이 검증은 native 재실행이나 생략한 source 검사를 대신하지 않는다.

rescore_accuracy_portable.py는 포함된 online/final pose, 공식 GT와 고정 v0.9 evaluator만으로 ATE/RPE를 재계산한다. 이미지, native binary, 원래 절대 경로는 필요하지 않다. Per-run 16개와 공통 capture 비교 16개를 합한 32개 metric block에서 541개 검사를 통과했고 최대 수치 차이는 0이었다. 결과 status는 ACCURACY_RECOMPUTATION_PASS다. 같은 evaluator로 점수 재현성을 확인한 것이며 두 번째 독립 지표 구현으로 교차 검증했다는 뜻은 아니다. GT는 사후 평가에만 사용했고 작업 좌표 정합으로 전달하지 않았다.

패키지의 원래 검증 receipt는 그대로 보존한다. 이동식 감사와 재계산은 별도 압축 해제 사본에서 실행한다. 각 도구는 결과 receipt를 쓰므로 보존용 패키지에서 직접 실행하면 안 된다. 전체 native 해시 검증과 이동식 원시 로그 검증을 같은 PASS로 합치지 않는다.

실제로 목록에 기록한 일반 파일 171개만 새 임시 경로에 배치하고 테스트, 기존 stream 재생, 새 원시 로그 감사, 정확도 재계산을 모두 다시 실행했다. 네 명령 모두 통과했다. Native binary는 외부 미검증 항목으로 남았고 원본 RGB/depth 영상과 vocabulary는 복사하지 않았다. portable_validation/verification.json과 당시 input_manifest.json에 이 재배치 검증을 보존했다. 최종 입력 목록은 이 검증 receipt를 추가로 포함한다.

contracts/replay_contracts는v09/v10 sibling 구조에서 이동 가능하다. Native protocol과 command receipt의 절대 경로는 당시 provenance로 보존했다. 기존 protocol을 편집해 원래 경로 검사를 강제로 통과시키면 안 된다. 새로운 native 실행에는 원래 영상과 동일 binary·의존성, 새로운 등록과 출력 위치가 필요하다.

## 7. 남은 통합 의존성

외부 작업 좌표 정합, 원자적 pose-map 발행, 실제 detector·객체 점유, 액추에이터 반응, 스마트폰 지연은 이 평가에 포함되지 않는다. 현재 성과는 실제 SLAM에서 queue 정책의 신선도 효과를 확인하고, 신선한 pose와 작업 좌표 유효성을 구분해 누락된 근거로 작업을 재개하지 않도록 만든 것이다.

보고서와 패키지는 다음 근거를 구분한다:18개 소프트웨어 테스트, 기존10개 측정 stream 재생, 새8개 native 실행, 앞선2개 불완전 실행. 독립 장면 수, 실행 수, publication 수를 같은 표본 수로 합치지 않는다.

## 8. 근거 파일

- contracts.py, ../tests/test_slam_contracts.py.
- contract_replay/verification.json.
- native_execution_status.json, implementation_verification.json.
- resource_retry_results/protocol.json, summary.json, verification.json.
- resource_retry_results/각 실행의 online.csv, dropped.csv, run.json, run_receipt.json, resource_samples.json.
- results/failure_summary.json, resource_results/failure_summary.json.
- resource_retry.py, verify_recovery.py, verify_recovery_logs_portable.py.
- rescore_accuracy_portable.py, resource_retry_results/accuracy_recomputation.json.
- ../results/slam_portable_inputs.json과 함께 포함한 v0.9 reference_data·reference_tools.
- review의 재시도 전 문서와 검증 receipt.
