# 다른 컴퓨터에서 Workcell-R 이어서 작업하기

이 안내는 별도로 보존한 이동 패키지의 복구 절차입니다. GitHub 소스 ZIP이나
Python wheel에는 아래 원본 자료와 실행 환경이 모두 들어 있지 않습니다.
이동 패키지의 `manifest.json`이 실제 포함 파일, 크기와 SHA-256의 기준입니다.

## 원본 보존 위치와 포함 범위

현재 이동 패키지의 보존 위치는 다음과 같습니다.

```text
E:\Project11\Workcell_R\portable\Workcell_R_20261130
```

폴더 전체를 다른 디스크나 컴퓨터로 복사합니다. 드라이브 문자나 상위 폴더가
달라져도 Windows 복구 명령은 패키지 위치를 기준으로 파일을 찾습니다.
복사본의 manifest 검증을 마친 뒤 새 작업 디렉터리를 만듭니다.

| 경로 | 포함 자료와 용도 |
|---|---|
| `original/` | 최초 v0.12 ZIP·보고서·설치 자료·Git bundle을 원래 바이트로 보존 |
| `source/workcell-r.bundle` | 현재 배포 저장소의 이력과 태그. 새 작업의 기본 소스 |
| `source/tree/` | 같은 배포 소스의 파일 사본. Git 설치 전에도 문서와 코드를 읽을 수 있음 |
| `source/workcell-research.bundle` | 등록 실험과 통합 체크포인트의 원래 Git 이력 |
| `checkpoint/` | before/after 원시 ZIP, 파일별 manifest, 검증·실패·복구 기록 |
| `datasets/` | TUM `rgbd_dataset_freiburg1_xyz`, `rgbd_dataset_freiburg2_desk`의 원영상과 메타데이터 |
| `runtime/` | Windows x64 Python 3.13.14와 Git 실행 환경 및 해당 라이선스 |
| `wheels/windows-cp313/` | 전체 의존성 wheel, 고정 버전과 해시를 담은 `requirements-offline.txt` |
| `native/` | Linux native 작업 공간, 의존성·소스·패키지 보존 자료와 별도 복구 기록 |
| `provenance/` | 원본과 복사본의 비교 기록, 런타임 출처와 이동 검수 근거 |

두 TUM 디렉터리는 합계 7,533개 파일입니다. fr1_xyz는 RGB 798개와 depth 798개,
fr2_desk는 RGB 2,965개와 depth 2,964개를 포함합니다. 이미지 개수는 등록 replay의
선택 입력 개수와 다릅니다. 실제 실험에는 해당 protocol의 association과 선택
조건을 적용해야 합니다.

`original/` 내부 문서는 최초 패키지의 역사적 기록이며 현재 설치 진입점이
아닙니다. 원본 기록을 수정하지 않고 이 안내와 새 복구 스크립트를 사용합니다.

## Windows 복구

대상은 Windows x64입니다. 포함된 Python으로 새 가상환경을 만들고, 포함된
wheel만 사용해 설치합니다. 기존 컴퓨터의 `.venv`, Store Python 경로, 사용자
인증 정보에 의존하지 않습니다. GitHub 인증 정보는 패키지에 포함하지 않습니다.

PowerShell에서 패키지 폴더로 이동한 뒤 먼저 복사본을 확인합니다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File .\Restore-Workspace.ps1 -VerifyOnly
```

일반 개발용 작업 사본을 새 디렉터리에 복구합니다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File .\Restore-Workspace.ps1 -Destination D:\Workcell_R_work
```

등록 실험의 원래 Git 이력도 필요하면 `-Research`를 추가합니다.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass `
  -File .\Restore-Workspace.ps1 -Destination D:\Workcell_R_work -Research
```

복구기는 manifest의 모든 파일을 확인하고, 비어 있지 않은 대상에는 덮어쓰지
않습니다. Python과 Git을 대상의 `runtime`에 복사한 뒤 새 `repo` checkout과
가상환경을 만듭니다. 복구가 끝난 Windows 작업 환경은 이동 디스크의 Python을
참조하지 않습니다. 의존성 호환성과 컴파일된 계산 경로를 검사하고 명령, 버전,
경로와 판정을 대상의 `restore_receipt.json`과 `restore-logs`에 기록합니다.
전체 실험은 자동 실행하지 않습니다.

`-Research`는 원래 이력을 보존하는 `research.git`과 체크포인트 작업 사본
`research`를 별도로 만듭니다. 원래 등록 branch와 tag를 보존하며, 이 저장소에
GitHub push 대상을 자동 연결하지 않습니다. 현재 배포용 `repo`의 origin은
`https://github.com/ReviveCoding/workcell-r.git`입니다. 새 컴퓨터에서 push하려면
접근 권한이 있는 계정으로 별도 인증합니다.

복구 뒤 `Use-Workspace.ps1`을 실행하면 현재 PowerShell의 PATH에 복구한 Git과
Python을 추가하고 저장소 루트로 이동합니다. 시스템 설정은 변경하지 않습니다.
새 터미널에서는 이 진입 명령을 다시 실행한 뒤 기본 검증을 할 수 있습니다.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
& D:\Workcell_R_work\Use-Workspace.ps1
.\.venv\Scripts\python.exe workcell.py preflight
.\.venv\Scripts\python.exe workcell.py test
.\.venv\Scripts\python.exe workcell.py verify-baseline
```

가상환경은 복구한 경로에 연결됩니다. 작업 디렉터리의 위치를 다시 바꿀 때는
옛 `.venv`를 이동하지 말고 패키지에서 새 환경을 만듭니다. 원본 패키지를
검증하거나 복사할 때는 해당 폴더에 실험 출력이나 임시 파일을 추가하지 않습니다.

## 원시 근거와 등록 소스 복구

`checkpoint/after/after_raw_evidence.zip`의 manifest는 4,879개 원시 파일을
기록합니다. 원본 ZIP과 manifest를 함께 사용하며, 새 복구 경로를 지정합니다.

```powershell
$kit = 'F:\Workcell_R_20261130'
$work = 'D:\Workcell_R_work'
& "$work\repo\.venv\Scripts\python.exe" `
  "$work\repo\scripts\restore_evidence_checkpoint.py" `
  --manifest "$kit\checkpoint\after\after_evidence_manifest.json" `
  --archive "$kit\checkpoint\after\after_raw_evidence.zip" `
  --destination "$work\raw-evidence"
```

과거 실험은 receipt가 지정한 등록 commit에서 재개합니다. 배포 main이나 통합
체크포인트를 모든 실험의 등록 소스로 대체하지 않습니다. 입력 해시를 확인하고,
실패했던 실행도 보존하며, 새 실행 결과는 새 디렉터리에 기록합니다.
자세한 기준은 [체크포인트 복구](CONTINUATION_20261130_RECOVERY.md)와 각 protocol에
있습니다.

## Native Linux 환경

Native replay는 Windows Python만으로 실행되지 않습니다. 원래 환경은
Ubuntu 22.04, glibc 2.35, GCC 11.4.0, GNU Make 4.3을 사용했습니다.
WSL2 또는 호환되는 Linux 환경이 필요하며, 이동 패키지는 운영체제 이미지가
아닙니다. Windows의 WSL 기능과 Linux 운영체제 설치는 대상 컴퓨터에서 별도로
준비합니다.

`native/`에는 전체 continuation 작업 공간, 원래 의존성 prefix, micromamba와
고정된 패키지 cache가 들어 있습니다. 원래 prefix는 보존 자료로 두고, 복구기는
패키지 cache에서 새 Linux 경로에 의존성을 만듭니다. 라이브러리를 기존 시스템
경로에 덮어쓰지 않습니다.

다음은 패키지가 WSL의 `/mnt/f/Workcell_R_20261130`에 있을 때의 예시입니다.
대상은 아직 사용하지 않는 Linux 디렉터리로 지정합니다.

```bash
kit=/mnt/f/Workcell_R_20261130
bash "$kit/scripts/restore_native_workspace.sh" \
  --bundle-dir "$kit/native" \
  --destination "$HOME/workcell-r-native" \
  --kit-root "$kit"
```

구체적인 파일 목록과 복구 검수는 native manifest와 receipt에 기록합니다.
원래 association·설정 파일을 보존하고, 새 입력 경로는 별도 기록으로 만듭니다.
Windows 데이터 경로는 WSL에서 해당 드라이브의 `/mnt/` 경로로 지정합니다.
실행 파일, 의존성, vocabulary와 작은 입력 파일은 새 Linux 작업 폴더에
복사됩니다. RGB·depth 원영상은 `--kit-root`의 `datasets` 경로를 계속 사용하므로
replay 중 해당 경로를 유지하거나 별도 데이터 사본의 경로를 새로 기록합니다.
보관된 CMake cache는 원래 경로를 담고 있으므로 재빌드는 새 build 디렉터리에서
configure합니다.

보존된 ORB-SLAM3와 g2o 라이브러리에는 `-march=native` 빌드 옵션이 사용되었습니다.
다른 CPU에서는 보존된 소스와 의존성을 사용해 대상 CPU에 맞게 재빌드해야 할 수
있습니다. 이번 복구 검증은 같은 컴퓨터의 새 Linux 경로에서 수행했으며,
다른 하드웨어의 실행 호환성이나 성능 동일성을 확인한 것은 아닙니다.

컴파일러나 경로가 바뀐 재빌드는 새로운 산출물 identity를 갖습니다. 로더 검사와
복구 성공은 과거 타이밍 결과를 새 장비에서도 보장한다는 뜻이 아닙니다.
실험 재개 전에는 원래 protocol의 소스·입력·실행 조건을 다시 확인합니다.

## 복구 범위의 한계

이 패키지는 현재 보존된 원본과 2026-11-30 체크포인트의 이동을 위한 것입니다.
과거 보고서에 언급된 모든 원시 결과가 현재 발견된 것은 아닙니다. 특히 일부
v0.09~v0.11 제어 결과는 보고서·해시 기록만 보존되어 있으며 해당 원시 파일의
완전성을 추가로 주장하지 않습니다.

물리 장비의 명령 수신·제동 시작 시각, 외부 task-frame anchor와 미완료 자격
검증은 복구로 채워지지 않습니다. 연구의 수치와 제한은
[주장 범위](CLAIM_BOUNDARIES.md)를 그대로 따릅니다.
