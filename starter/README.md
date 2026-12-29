# 새 업무 스킬 만들기

저장소 루트에서 아래 명령을 실행합니다. Python 3.11 이상이면 별도 설치가 필요하지 않습니다.

```sh
python3 -IB starter/create.py release-check
```

`release-check`는 예시입니다. 이 프로젝트에서는 이름을 영문 소문자·숫자로 정하고 단어 사이에 하이픈 하나만 넣습니다. 최대 64자입니다. 공백, 경로와 이미 존재하는 이름은 거부합니다. 새 작업 브랜치에서 실행하세요.

## 만들어지는 것

`starter/skill-template/SKILL.md.in`에 스킬 이름을 채워 `.claude/skills/release-check/SKILL.md`로 만듭니다. 생성기는 정해진 여섯 파일만 복사합니다. 템플릿 원본은 Claude Code의 스킬 목록에 나타나지 않습니다. 기존 스킬을 바꾸지 않으며, 설치·외부 조회·권한 설정·예약 작업을 수행하지 않습니다.

```sh
cd .claude/skills/release-check
python3 -B -m unittest discover -s tests
python3 -IB scripts/prepare.py --demo
```

검사 3개와 가상 대기 업무 DEMO-1 한 건을 확인합니다. 새 Claude Code 세션에서 `/release-check demo`로 가상 목록 초안을 확인합니다. 이름을 바꿔 생성해도 기본 동작은 같으므로 실제 업무에 맞게 아래 항목을 바꾸세요. 시작 스킬은 호출 시 가상 명령을 고정 실행합니다. 입력별 분기가 필요하면 기존 weekly-report 스킬을 참고하고, 사용자 인자를 셸에 그대로 넣지 마세요.

## 이 프로젝트에서만 필요한 확인 사항

- `SKILL.md`의 호출 목적·권한·출력과 `references/usage.md`의 사용 절차를 맞춥니다. 스킬 루트 기준의 경로를 쓰고 다른 스킬을 필수 의존성으로 두지 않습니다.
- 입력·계산·중복 처리·실패 시 중단은 `scripts/`에서 검사합니다. 사용자 문구를 셸에 직접 삽입하지 않습니다. 기본 예시는 가상 전용입니다. 실제 데이터 연결과 외부 쓰기에는 별도 검토가 필요합니다.
- `assets/examples/`에 가상 입력을 둡니다. 화면이 필요할 때만 `assets/templates/`와 `assets/preview/`를 추가합니다.
- 정상·경계·오류·재실행을 `tests/`에 담고 새 폴더로 옮겨 확인합니다. 규격 검사기를 사용할 수 있다면 생성한 스킬 루트에서 `skills-ref validate .`을 실행합니다.
- 새 스킬을 추가하면 README와 START-HERE.html의 목록도 갱신합니다.

단독 배포 시 생성된 스킬 폴더만 복사합니다. 생성기나 원본 템플릿은 업무 실행에 필요하지 않습니다.