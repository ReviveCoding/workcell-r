# Workcell-R v0.10

이 버전은 v0.9 전체 분석에서 확인한 문제를 수정하고 별도 데이터로 평가하는 후속 구현이다.
기존 v0.9 코드와 원시 결과를 수정하지 않는다.

## 구현 범위

- 현재 저속 출발과 대기 후 고속 출발을 같은 utility 기준에서 비교한다.
- 실제 출발과 지속 이동은 물리 감독기가 별도로 승인한다.
- 관측 packet과 velocity pair 계산을 rollout 내부에서 재사용한다.
- 최신 관측의 age와 관측된 운동 범위 모순을 검사한다.
- 재탐색 진입, 실제 재접근, 각 접근 결과, 최초 abort를 별도로 기록한다.
- Speed-only adaptive 대조를 추가한다.
- 비용 예측에 완료 가능성을 결합하고 독립 selection split에서 가중치를 고정한다.
- 선택을 고정한 뒤 별도 calibration split에서 선택된 구성 비용을 보정한다.
- 위험, 최소 완료율, 완료율 비열등성, 비용을 함께 평가한다.
- 실제 SLAM의 tracking 복구, 신선도 복구, 지도 안정성, 작업 좌표 준비를 구분한다.
- PHT와 ABC 연결부는 통계적 보정과 물리적 support 근거를 구분한다.

실제 PHT LSTM이나 detector ABC를 새로 학습한 결과, 실제 로봇 안전 인증,
스마트폰 실행 또는 모든 실세계 분포에 대한 보장은 포함하지 않는다.

## 실행 환경과 의존성

Python 3.12에서 확인한다. 실제 설치 버전은 requirements.txt에 고정한다.
workcell_r_v08, workcell_r_v09, workcell_r_v10은 같은 상위 디렉터리에 둔다.
배포 archive는 v10 실행·검증에 필요한 보존된 기반 파일을 포함한다.
원래 데이터의 출처와 외부 대용량 의존성은 별도 기록을 따른다.

~~~bash
python -m pip install -r workcell_r_v10/requirements.txt
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m pytest -q workcell_r_v10/tests
~~~

## 독립 합성 제어 연구

본 실험은 3개 고정 학습 run을 사용한다. 각 run의 train, selection,
post-selection calibration, certification, final test는 서로 다른 parent로 구성한다.
소스와 protocol은 결과 생성 전에 고정된다.

~~~bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m workcell_r_v10.study --out workcell_r_v10/results/reproduction --workers 1
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m workcell_r_v10.verify --out workcell_r_v10/results/reproduction
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m workcell_r_v10.analyze --out workcell_r_v10/results/reproduction
~~~

기존 결과 디렉터리를 덮어쓰지 않는다. 같은 실험을 다시 실행하려면 새 out을 사용한다.
메모리 사용량을 줄이기 위해 입력 episode를 순서대로 생성한다.
실측 시간은 호스트 부하에 영향을 받으며 본 IID 실험은 고정 예약시간 조건이다.

## 실측 CPU 시간과 계산 재사용

본 실험의 완료된 결과에서 사전에 정한 parent 순서만 사용한다.
캐시 on/off의 결정·궤적 일치를 확인하고 별도 시간 초과 watchdog 경로를 평가한다.

~~~bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m workcell_r_v10.runtime_study --main workcell_r_v10/results/reproduction --out workcell_r_v10/results/reproduction_runtime
~~~

이는 실제 CPU 시간과 합성 plant의 결합이다. 독립 하드웨어 watchdog의
제시간 반응이나 실제 통신·모터 지연을 측정한 결과는 아니다.

## 회귀와 query 내용 대조

~~~bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m workcell_r_v10.regression_study --out workcell_r_v10/results/reproduction_diagnostics
~~~

기존 v0.9 실패와 잃은 완료는 개발 회귀 사례이며 독립 새 평가에 합산하지 않는다.
Query 내용 대조는 별도 namespace의 새 parent를 사용한다. 같은 시작 시각,
같은 요청 비용, 유지된 공통 stream에서 내용만 바꾼다.

## 실제 SLAM

real_slam/SLAM_Recovery_Verification_KO.md가 실제 native 실행과
기존 측정 로그의 software replay를 구분한다.
새 native 비교는 실행이 완전히 끝난 경우에만 완료로 센다.
SIGKILL 등 자원 실패의 부분 출력은 보존하고 완료 결과에 합치지 않는다.

Native 재실행에는 고정 ORB-SLAM3 binary, vocabulary, TUM RGB-D 원본,
OpenCV와 관련 native 라이브러리가 필요하다. RGB/depth 심볼릭 링크를
정적 archive로 복사하면서 원본 영상까지 중복 포함하지 않는다.
기존 online 로그 재생에는 저장된 CSV와 run metadata만 필요하다.

## PHT·ABC 계약 확인

~~~bash
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m workcell_r_v10.contracts_demo --out workcell_r_v10/results/reproduction_contracts
~~~

이 명령의 데이터는 명시적인 합성 fixture다. 건강 상태 proposer의 통계적
포함률만으로 물리 guard의 장비 집합을 줄이지 않는다. 정확한 고정 plant의
oracle support를 사용한 예시는 학습한 PHT의 물리적 보장으로 해석하지 않는다.
객체의 통계적 잔여 오차 반경도 독립 물리 support 없이 guard에 사용하지 않는다.

## 평가 규칙

- 비용은 v0.9 대리지표를 그대로 유지한다. 센서 단가를 사후 변경해 개선을 만들지 않는다.
- 넓은 운동·센서 범위는 모든 domain에 동일하게 적용한다.
- Stress는 v0.9 선언 범위 밖이지만 넓은 v10 arm의 등록된 합성 범위에는 포함된다.
- Calibration과 held-out coverage의 분모는 구성 선택과 실제 시작을 구분한다.
- Bootstrap 구간은 세 고정 fit의 탐색적 paired 구간이다.
- 인증의 future-population 및 물리 가정은 적용 조건이며 Boolean으로 실증되는 것이 아니다.
- 완료되지 않은 실험, 실패한 검증, 수정 전 개발 결과를 삭제하지 않는다.

## 1차 참고문헌

1. ORB-SLAM3: https://github.com/UZ-SLAMLab/ORB_SLAM3
2. TUM RGB-D benchmark tools: https://cvg.cit.tum.de/data/datasets/rgbd-dataset/tools
3. Angelopoulos and Bates, conformal prediction: https://arxiv.org/abs/2107.07511
4. Angelopoulos et al., Learn then Test: https://arxiv.org/abs/2110.01052
5. Maurer and Pontil, empirical Bernstein bounds: https://arxiv.org/abs/0907.3740
6. Wabersich and Zeilinger, predictive safety filter: https://arxiv.org/abs/1812.05506
7. NIST, speed and separation monitoring: https://www.nist.gov/publications/implementing-speed-and-separation-monitoring-collaborative-robot-workcells
