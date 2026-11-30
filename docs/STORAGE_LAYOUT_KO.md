# E: 드라이브와 WSL 저장 구조

## Windows

권장 구조:

```text
E:\Research\Workcell-R\
├─ repo\
├─ datasets\
├─ artifacts\
├─ archives\
└─ scratch\
```

편집기와 터미널의 작업 경로는 `E:\Research\Workcell-R\repo`로 설정합니다.

## WSL

권장 구조:

```text
~/projects/workcell-r/                  # 코드와 Git
/mnt/e/Research/Workcell-R/datasets/   # 대형 데이터
/mnt/e/Research/Workcell-R/artifacts/  # 결과
/mnt/e/Research/Workcell-R/archives/   # 동결 패키지
/mnt/e/Research/Workcell-R/scratch/    # 임시 산출물
```

Linux 도구로 반복적인 Git·pytest·Python 작업을 한다면 active repo는 WSL Linux filesystem에 두는 편이 좋습니다.

설치 스크립트는 repo의 `local/` 아래에 데이터·결과 경로 링크 또는 경로 기록을 생성합니다. `local/`은 Git에 포함되지 않습니다.
