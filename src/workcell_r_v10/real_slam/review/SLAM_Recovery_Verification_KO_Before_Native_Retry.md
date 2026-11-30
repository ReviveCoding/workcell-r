# Workcell-R v0.10 SLAM 복구 처리 구현·검증

## 완료된 구현

실제 SLAM의 online publication을 읽는 인과적 입력 검사, 작업 좌표계의 유효기간과 지도 버전을 확인하는 상태기계, 외부 정합 증거를 요구하는 FrameBinding, 추적 재개와 신선한 자세 복구를 구분하는 지표를 구현했다.

TaskFrameGate는 다음 조건을 모두 요구한다.

1. 해당 pose가 실제로 발행돼 현재 시각에 사용 가능해야 한다.
2. 최신 tracking 상태가 OK이고 원래 capture age가200ms 이하여야 한다.
3. Tracking 전후 지도 ID와 revision이 같아야 한다.
4. 기본 설정에서는 생산자가 pose와 map을 원자적으로 연결했다는 별도 계약이 있어야 한다.
5. 현재 지도·revision·lifecycle epoch·참조 publication과 일치하는 독립 외부 작업 좌표 정합이 있어야 한다.
6. 정합이 해당 pose 발행 이후에 검증됐고 아직 만료되지 않아야 한다.

Invalid, stale, 지도 ID·revision 변경, 정합 만료는 작업 권한을 취소한다. 이후 OK pose가 도착해도 이전 정합을 자동 복원하지 않는다. 지도 초기화 뒤 identity transform을 만들거나 평가용 GT를 작업 정합으로 사용하지 않는다.

기존 native producer의 before/after map counter는 원자적 pose-map 결합 증거가 아니다. read_online은 이를 atomic_pose_map=False로 보존한다. 명시적으로 require_atomic=False를 선택한 진단 모드는 snapshot-only로 표시된다. 이 모드의 결과는 물리적 장비 동작의 허가나 안전 보장이 아니다.

## 소프트웨어 검증 결과

| 검증 | 결과 |
|---|---:|
| 집중 단위 테스트 |18개 통과|
| 기존 실측 SLAM stream 재생 |10개|
| 재생한 실제 online publication |15,150개|
| 재생 검증 항목 |30,340개 통과|
| 독립 작업 정합 없이 허가된 task pose |0개|

테스트에는 stale·invalid 이후 재정합 요구, 지도 ID와 revision 변경, 미래 입력·미래 정합 거절, 정합 만료, 비강체 변환·GT 정합 거절, 실제 방향으로의 회전·이동 변환, 중단된 복구 관측의 censoring이 포함된다.

10개 stream은 v0.9의 실제 RGB-D SLAM 출력이다. 8개 정규 실행과2개 장애 실행을 새 계약에 통과시킨 재생 검증이며, 새로 SLAM을 실행한 데이터가 아니다. 원시 파일과 구현의 SHA256은 contract_replay/verification.json에 있다.

기본 계약의 허가0개는 누락된 정합과 원자적 생산자 계약을 허용하지 않는 동작이다. 생산적인 통합 제어를 달성했다는 결과는 아니다. 외부 정합과 원자적 pose-map 생산자 연결은 실제 측정·통합이 남아 있다.

## 이전 장애 결과의 올바른 복구 정의

| 기존 실측 장애 | 첫 OK 발행까지 | 그 pose의 age | 복원 후 fresh OK 발행 |
|---|---:|---:|---:|
|0.5초 차단|1.121971초|0.553158초|0/568|
|2초 차단|6.524369초|5.487057초|0/506|

첫 OK 발행은 추적 재개 지표이다. Fresh recovery는 복원 이후 capture를 가진 OK pose 중 발행 시 age가200ms 이하인 첫 시점으로 별도 계산한다. 두 기존 FIFO 실행에서 해당 사건은 관측 끝까지 없었으므로 지연값은 null, right-censored=true로 남긴다. 첫 회복은 지속 회복과도 구분한다.

## 새 실제 영상 비교의 등록과 실행 실패

새 비교는 같은 freiburg2_desk 입력, 같은10초 onset에서0.5초·2초 RGB/depth blackout을 적용하도록 등록했다. FIFO/latest×2반복으로8개 실행을 계획했고, 둘째 반복은 queue 및 길이 순서를 뒤집도록 했다. ORB-SLAM3 binary, 카메라 설정, 추정·매칭 임계값은 바꾸지 않았다. Viewer를 열지 않았고 원래 영상은 읽기 전용으로 재사용했다.

| 시도 | 보존 위치 | 결과 |
|---|---|---|
|30초 clip, 첫0.5초 FIFO|results|238.967초 후 SIGKILL,810개 완전한 online 행 보존, 완료 metadata·최종 궤적 없음|
|별도 등록20초 clip, 첫0.5초 FIFO|resource_results|38.874초 후 SIGKILL, Vocabulary 로딩 이후 Atlas 초기화 중 종료, online 행 없음|

두 번째 시도는 입력 길이만 자원에 맞춰 줄인 별도 실험이다. 성공 결과를 보고 시간창을 고른 것이 아니며, onset과 fault 길이·binary·임계값은 유지했다. 두 protocol과 실패 receipt·부분 출력은 모두 남겼다.

첫 실행의 호스트 load average는 시작33.56, 종료28.70이었다. 두 번째 실행 직후 확인한 MemAvailable은 약1.34GB였다. OOM/cgroup 원인 카운터는 접근할 수 없었으므로 SIGKILL 원인을 메모리 부족으로 확정하지 않는다. 두 번째 실패 뒤 같은 native workload를 반복하지 않았다.

새 matched fault 연구의 완료 실행 수는0이다. Latest의 장애 후 회복 효과, paired ATE/RPE 또는 새 복구 성공률을 계산해 성공으로 보고할 수 없다. 드라이버와 독립 원시 로그 검증기는 구현됐지만, 실제 비교는 자원 제약이 해소된 별도 등록 실험에서 완주해야 한다.

## 실행 가능한 범위와 남은 의존성

현재 재현 가능한 것은18개 단위 테스트와10개 기존 로그의 계약 재생이다. 실패한 native 폴더를 발견한 실행기는 덮어쓰기나 무기록 재시도를 거절한다.8회 완료가 필요한 score/verify 명령은 현재 완료 검증으로 사용할 수 없다.

외부 작업 좌표 정합, 원자적 pose-map 발행, 실제 객체 점유·검출기, 액추에이터 반응, 스마트폰 지연은 제공된 데이터로 측정되지 않았다. 이 항목의 완료를 가정하지 않고 소프트웨어 경계와 미완료 상태를 분리했다.

## 근거 파일

- contracts.py: 입력·좌표·시간·정합 계약.
- ../tests/test_slam_contracts.py:18개 동작 검증.
- contract_replay/verification.json: 기존10개 native stream 재생 결과와 원본 해시.
- results/protocol.json, results/failure_summary.json:30초 실패 시도.
- resource_results/protocol.json, resource_results/failure_summary.json:20초 실패 시도.
- recovery_study.py, resource_recovery_study.py: 실제 영상 실행·평가 구현.
- verify_recovery.py: 전체 native 실행 완료 후 사용할 독립 원시 검증.

부모 프로젝트의 정식 결과표에서는 새 소프트웨어 검증, 기존 측정 재생, 미완료 native 실행을 서로 다른 근거로 표시해야 한다.
