# Workcell-R 시작 안내

Workcell-R은 물체 움직임, 작동기 반응, 관측 신선도와 계산 지연이 합성 작업의
완료에 미치는 영향을 연구합니다. 실제 RGB-D 영상의 ORB-SLAM3 replay와
합성 제어 실험은 별도 근거로 평가합니다.

## 현재 결과

- 수정된 native replay 60/60회가 완료되어 원시 감사를 통과했습니다. 독립
  장면은 2개이며 조건과 반복을 60개 독립 환경으로 세지 않습니다.
- Async FIFO의 평균 fresh-valid 비율은 64.27%에서 94.31%로 증가했습니다.
  두 FIFO 방식 모두 등록된 입력 7,026개를 보존했습니다.
- 별도 12개 parent의 계산 비교에서 제어 p95가 216.54 ms에서 143.77 ms로
  줄었고 311개 결정 쌍이 일치했습니다. 20 ms 조건은 여전히 충족하지 못했습니다.
- 기존 global 완료는 F0와 FEXP 각각 0/400입니다. 새 제어 pilot도 known
  16개에서 두 방식 모두 완료 0개, safe abort 16개였으며 정식 후속 평가를
  시작하지 않았습니다.

자세한 분모와 한계는 [통합 결과](docs/CONTINUATION_20261130_RESULTS.md),
[Native 결과](docs/NATIVE_CONTINUATION_20261130.md),
[계산 시간 결과](experiments/CONTINUATION_TIMING.md)에 있습니다.

## 설치와 확인

패키지는 Python 3.12와 3.13을 허용하며, 현재 CI와 Windows 이동 패키지는
Python 3.13.14를 사용합니다. Git과 전체 소스 checkout이 필요합니다.
Wheel 파일만으로는 루트 명령, 실험 protocol과 baseline 자료가 복구되지 않습니다.
새 가상환경을 만든 뒤 저장소 루트에서 실행합니다.
운영체제별 가상환경 명령은 [README](README.md#quick-start)를 참고합니다.

```bash
python -m pip install -e .
python workcell.py preflight
python workcell.py test
python workcell.py verify-baseline
```

컴파일된 계산 경로를 확인하려면 추가 의존성을 설치합니다.

```bash
python -m pip install -r requirements-kernels.txt
python -m pytest -q src/workcell_r_v12/tests/test_continuation_kernels.py
```

`verify-baseline`은 보존된 결과를 검사하며 전체 실험을 재실행하지 않습니다.
일반 검증은 receipt 내용은 복원하지만 수정 시각을 바꿀 수 있으므로, 원본의
시각까지 보존해야 할 때는 [복구 안내](docs/CONTINUATION_20261130_RECOVERY.md)의
별도 복사본 검증을 사용합니다.

## 실험 전 확인할 기준

Global benchmark는 장애물 속도 4 m/s, 가속도 16 m/s², 전체 작동기 catalog,
센서 팽창, 0.4 m clearance와 5 mm 여유, 전체 dwell과 5초 이내 home 복귀를
유지합니다. 학습 점수나 통계적 포함률만으로 물리 범위를 줄이지 않습니다.
MA-T 18%, MAST 19%는 조건을 바꾼 개발 진단이며 실제 장비의 자격 근거가
아닙니다. Known feasibility를 확인하기 전에는 F1/F2 선택기 연구를 진행하지
않고, 실패 결과와 이전 시도도 보존합니다.

새 실험은 소스와 protocol을 먼저 고정하고, 기존 연구와 겹치지 않는 parent와
새 출력 경로를 사용합니다. 자세한 규칙은 [CONTRIBUTING](CONTRIBUTING.md),
[주장 범위](docs/CLAIM_BOUNDARIES.md), [연구 계획](docs/NEXT_RESEARCH_PLAN.md)에
있습니다.

## 배포본과 원래 체크포인트

이 배포본에는 소스, 고정 baseline 결과, 보고서와 일부 receipt가 포함됩니다.
전체 원시 continuation 결과, TUM RGB-D 원영상, native 실행 파일과 외부
의존성은 포함하지 않습니다. Native 재현에는 별도의 Linux 빌드 환경과
등록된 입력이 필요합니다.

기존 등록 소스의 Git 이력과 전체 원시 근거는 원래의 로컬 연구 체크포인트에
보존되어 있습니다. 보고서의 과거 commit과 기기 경로는 그 체크포인트를
가리키며, 이 배포 저장소에서 해당 commit을 내려받을 수 있다는 뜻은 아닙니다.
배포를 위한 문서·환경 검증 변경은 과거 연구의 등록 소스를 대체하거나 새로운
실험 결과를 만들지 않습니다.

## 다른 컴퓨터에서 이어서 작업

[이동 패키지 안내](docs/PORTABLE_WORKSPACE_KO.md)에 원본 패키지, 등록 Git 이력,
전체 원시 체크포인트, TUM 입력과 실행 환경의 복구 절차가 있습니다. Windows
환경은 포함된 Python과 고정된 wheel로 새로 만들며, 기존 `.venv`를 복사하지
않습니다. Native SLAM은 별도의 Linux 환경과 원래 입력·빌드 정보가 필요합니다.

`src/` 내부 README는 각 연구 단계의 역사적 기록입니다. 현재 진행 상태와
재개 지점은 이 문서, [결과 색인](docs/RESULTS_INDEX.md),
[연구 계획](docs/NEXT_RESEARCH_PLAN.md)을 기준으로 확인합니다.
