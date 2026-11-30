# E: 드라이브와 WSL 저장 구조

아래 구조는 새 작업 공간을 배치할 때의 예시입니다. 현재 원본 보존 위치와
다른 컴퓨터로 옮기는 절차는 [이동 패키지 안내](PORTABLE_WORKSPACE_KO.md)를
따릅니다. 과거 보고서의 절대 경로를 새 환경의 실행 경로로 사용하지 않습니다.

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

Windows 이동 복구기는 지정한 작업 폴더 안에 `repo`, `runtime`, 복구 receipt와
`Use-Workspace.ps1`을 만듭니다. 원본 archive와 Git bundle은 이동 패키지에
그대로 보존합니다. 실험 결과는 별도의 새 출력 디렉터리에 기록합니다.
`local/`은 Git에 포함되지 않는 작업용 경로입니다.
