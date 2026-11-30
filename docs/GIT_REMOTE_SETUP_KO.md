# GitHub에서 개발 이어가기

현재 저장소는 비공개 [ReviveCoding/workcell-r](https://github.com/ReviveCoding/workcell-r)입니다.
접근 권한이 있는 GitHub 계정으로 인증한 뒤 사용합니다. 다른 컴퓨터로 원본
체크포인트와 데이터를 옮기는 절차는 [이동 안내](PORTABLE_WORKSPACE_KO.md)에
있습니다.

## 새 컴퓨터에서 소스 받기

작업할 상위 폴더에서 실행합니다. Clone이 `origin`을 설정하므로 같은 remote를
다시 추가할 필요가 없습니다.

```bash
git clone https://github.com/ReviveCoding/workcell-r.git
cd workcell-r
git remote -v
git status
```

기존 clone을 사용할 때는 `git remote -v`로 위 저장소를 가리키는지 확인합니다.
소스 ZIP을 압축 해제한 폴더는 Git 이력이 없을 수 있습니다. 개발 이력이 필요한
작업은 새 clone에서 시작하고, ZIP은 해당 배포본의 보존·비교 자료로 사용합니다.

Python 환경은 [시작 안내](../START_HERE_KO.md)의 명령으로 새로 만듭니다.
다른 컴퓨터의 가상환경을 복사한 것으로 설치를 대신하지 않습니다.

## 새 작업 branch 만들기

아래 예시는 작업 중인 변경이 없는 clone에서 실행합니다. 기존 변경이 있다면
현재 branch에 보존한 뒤 진행합니다. `exp/new-study`는 새 작업 이름의 예시입니다.

```bash
git switch main
git pull --ff-only origin main
git switch -c exp/new-study
```

수정·검증·commit을 완료한 뒤 해당 branch만 올리고 검토를 거쳐 병합합니다.

```bash
git push -u origin exp/new-study
```

검증과 연구 등록 요건은 [기여 규칙](../CONTRIBUTING.md), branch별 범위는
[branch 계획](BRANCH_PLAN.md)을 따릅니다. 원시 센서 자료와 큰 모델·실행 파일은
Git 소스와 별도로 보존하고, 포함된 파일의 범위를 확인한 뒤 업로드합니다.

## 배포 태그와 과거 연구 이력

배포 태그 `v0.12.1`은 고정합니다. 후속 수정은 새 commit으로 남기며 기존
태그를 이동하거나 덮어쓰지 않습니다. `v0.12-g2-extended`는 보존된 연구
benchmark의 식별자이며, 현재 저장소에 같은 이름의 Git 태그가 있다는 뜻은
아닙니다.

현재 GitHub 저장소의 배포 이력과 과거 실험의 등록 이력은 별개입니다. 과거
receipt의 commit을 재현하려면 원래 오프라인 체크포인트의 Git bundle과 입력이
필요합니다. 과거 branch와 태그 전체를 현재 `origin`에 밀어 넣는 방식으로
복구하지 않습니다. [배포 provenance](DISTRIBUTION.md)와
[역사적 체크포인트 복구](CONTINUATION_20261130_RECOVERY.md)를 참고합니다.
