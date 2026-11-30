# Git remote 설정

설치 스크립트는 로컬 저장소와 baseline tag까지만 준비합니다. 외부 remote와 push는 자동 수행하지 않습니다.

기본 확인:

```bash
git status
git log --oneline --decorate -5
git tag
```

Remote 추가 예시:

```bash
git remote add origin <YOUR_PRIVATE_REPOSITORY_URL>
git push -u origin main
git push origin v0.12-g2-extended-baseline
```

연구 데이터, 원시 센서 자료, 모델 가중치, 개인 정보가 포함된 파일은 remote에 올리기 전에 별도로 확인합니다.
