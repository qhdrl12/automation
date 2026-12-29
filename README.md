# 업무 자동화 스킬

아침 브리핑부터 공개 PR 리뷰, 스프린트 계획까지 **9개의 독립적인 Claude Code 스킬**을 제공합니다. 실행 규칙과 코드, 사용법, 가상 자료, 테스트가 스킬 폴더 안에 있습니다. 필요한 폴더 하나만 복사해도 됩니다.

## 시작하기

1. 신뢰할 수 있는 프로젝트의 `.claude/skills/` 아래에 사용할 스킬 폴더 전체를 둡니다. 이미 설치한 스킬이나 개인 설정을 덮어쓰지 마세요.
2. Python 3.11 이상이 필요합니다. 새 Claude Code 세션에서 아래 데모 명령을 실행하세요. [스킬 목록 HTML](START-HERE.html)은 로컬 브라우저에서 열 수 있습니다.
3. Python 예제와 검사는 외부 모델에 연결하지 않습니다. Claude Code를 사용하면 스킬의 실행 결과가 모델에 제공됩니다. 전달 가능한 데이터만 사용하세요.

| 스킬 | 가상 자료로 호출 | 결과 |
| --- | --- | --- |
| [아침 브리핑](.claude/skills/morning-briefing/references/usage.md) | `/morning-briefing` | 결정 대기, 일정 위험, PR과 회의 준비를 담은 로컬 HTML |
| [PR 리뷰](.claude/skills/pr-automation/references/usage.md) | `/pr-automation demo` | 세 관점의 검토와 독립 검증을 거친 리뷰 초안 |
| [Jira 정리](.claude/skills/jira-maintenance/references/usage.md) | `/jira-maintenance demo` | 지연, 차단, 누락된 완료 조건과 변경 제안 |
| [주간 보고](.claude/skills/weekly-report/references/usage.md) | `/weekly-report demo` | 성과, 운영 대응, 결정 요청과 다음 주 계획 |
| [회의 후속 조치](.claude/skills/meeting-actions/references/usage.md) | `/meeting-actions demo` | 합의, 보류, 기한과 후속 업무 |
| [스프린트 계획](.claude/skills/sprint-planning/references/usage.md) | `/sprint-planning demo` | 운영 시간을 반영한 투입 후보와 보류 사유 |
| [스프린트 회고](.claude/skills/sprint-retrospective/references/usage.md) | `/sprint-retrospective demo` | 이월·병목과 개선 실험 |
| [티켓 개발 인계](.claude/skills/ticket-development/references/usage.md) | `/ticket-development demo` | 착수 조건 확인, 이슈와 구현·검증 계획 초안 |
| [위키 최신화](.claude/skills/wiki-maintenance/references/usage.md) | `/wiki-maintenance demo` | 근거가 있는 문서 수정 후보와 보류 사항 |

### Claude Code 없이 가상 자료 확인

저장소 루트에서 실행합니다. HTML 경로는 성공한 실행의 마지막 줄에서 확인하세요. 두 번째 명령은 가상 주간 보고의 근거를 출력합니다.

```sh
python3 -IB .claude/skills/morning-briefing/scripts/briefing_html.py
python3 -IB .claude/skills/weekly-report/scripts/prepare.py --demo
```

- 브리핑은 가상 자료만 읽습니다. 출력 위치는 `.claude/skills/morning-briefing/.review-local/morning-briefing.html`입니다.
- 실제 공개 GitHub PR은 `/pr-automation OWNER/REPO NUMBER`로 지정합니다. Git과 인증된 gh, 대상 커밋을 가진 로컬 저장소가 필요합니다. 결과는 로컬 초안으로만 제공합니다.
- 나머지 7개 스킬은 `demo` 외에 `local`을 지원합니다. 스킬의 `assets/examples/demo.json` 형식에 맞춰 비식별화한 입력을 해당 스킬의 `.local/input.json`에 준비합니다. 예를 들어 `/weekly-report local`을 실행합니다. 입력이 없거나 검증에 실패하면 중단합니다. 예시로 대체하지 않습니다.
- 비밀 값, 개인정보, 운영 원문을 넣지 마세요. 로컬 입력과 생성 결과를 커밋하지 않습니다. 자동 게시·승인·머지·일정 등록 기능은 없습니다.

## 한 주의 자료를 이어서 쓰기

각 스킬은 독립 실행합니다. 아래 단계는 필요한 것만 사용합니다. 새 서버나 공용 실행 파일, 업무 상태 DB가 없습니다. 다른 폴더를 읽거나 입력을 자동으로 저장하지 않습니다.

1. **오전** · 브리핑의 가상 티켓 42와 후속 티켓 43을 확인합니다. 가상 팀에서 각각 DEMO-42와 DEMO-43으로 부릅니다. 실무에서는 기존 업무 키를 유지합니다. PR 검사 실패와 증거 부족은 결정 전 확인 사항으로 남깁니다.
2. **업무 점검** · Jira 정리에서 점검 결과를 보고 `/jira-maintenance demo weekly`로 관찰 시점의 위험 기록을 받습니다. 승인한 로컬 입력은 `/jira-maintenance local weekly`입니다. 출력에는 업무 키와 관찰일, ID, 분류, 요약만 포함합니다. 모델 없는 실행은 아래 명령을 사용합니다.
3. **계획 조정** · Jira tickets에서 이번에 계획할 항목의 id, state, blocked_by, due를 그대로 사용합니다. 계획 입력 items에 title, hours, priority, operations를 확인해 채웁니다. 기준일 as_of를 유지하고 완료한 업무는 resolved에만 넣습니다. 실제로 끝난 선행 작업과 이번 계획에 포함한 선행 작업을 구분합니다.
4. **주간 보고** · 사람이 확인한 events를 주간 보고의 해당 기간 events에 합칩니다. 같은 ID와 내용은 한 번만 쓰며 상충하면 중단합니다. start와 end는 7일 이내의 범위입니다. 자료를 모두 검토한 뒤에만 complete를 true로 확인합니다. 예를 들어 6월 15일 관찰 기록은 6월 15~19일 보고에 넣고, 6월 8~14일 데모에 섞지 않습니다.
5. **실행 전 확인** · 주간 보고 스킬의 새 .local/input.json을 검토하고 `/weekly-report local`로 초안을 받습니다. 월요일의 차단과 수요일의 완료를 함께 보존하고, 같은 업무의 병합과 완료를 두 건의 성과로 합산하지 않습니다.

```sh
python3 -IB .claude/skills/jira-maintenance/scripts/prepare.py --demo --weekly-events
```

위 명령은 JSON만 출력합니다. 표준 출력을 직접 사용하고 모델의 자연어 설명을 입력으로 전달하지 않습니다. 회의 결과와 계획 제안은 실제 데이터 변경 권한이 없습니다. 내장한 각 단독 demo는 서로 다른 시점의 예시이며 통합 사례의 최신 값으로 간주하지 마세요.

## 스킬 구조

```text
.claude/skills/<name>/
├── SKILL.md
├── scripts/
├── references/usage.md
├── assets/
│   ├── examples/
│   └── templates/          # 화면이 필요한 경우
└── tests/
```

[Agent Skills 형식](https://agentskills.io/specification)에 맞춘 폴더 구성입니다. 명령 사전 실행, 권한 규칙과 경로 변수는 Claude Code 동작에 의존하므로 다른 클라이언트에서 별도 확인이 필요합니다.

## 개발과 검증

```sh
python3 -IB tools/check.py
```

기본 명령은 스킬별로 격리된 사본에서 테스트하고 생성기와 평가 도구까지 검사합니다. Git이 필요합니다. CI에서는 `tools/check.py skills`와 `tools/check.py review`를 나누어 실행하고 가상 팀의 한 주도 검사합니다. [통합 테스트](tools/test_team_week.py)만 실행하려면 `python3 -IB tools/test_team_week.py -v`를 사용하세요. 한 스킬만 확인하려면 해당 스킬 폴더에서 `python3 -B -m unittest discover -s tests`를 실행하세요.

새 스킬은 [생성 템플릿](starter/README.md)에서 시작합니다. [반복 평가와 채점](tools/evaluation/README.md)은 개발 도구입니다. 평가기가 단건 검토 코드를 참조하며, 스킬을 실행할 때 평가기를 설치할 필요는 없습니다.

## 이전 버전에서 옮길 때

기존 루트의 `scripts/`와 `examples/`를 참조하던 호출 경로를 변경하세요. 실행 경로가 바뀌므로 기존 예약도 확인합니다. 이전 결과물은 자동 복사하지 않습니다.

| 이전 경로 | 현재 경로 |
| --- | --- |
| `scripts/run.py`, `scripts/briefing_html.py` | `.claude/skills/morning-briefing/scripts/` 아래 같은 이름 |
| `examples/morning.json`, `examples/dashboard.json` | `.claude/skills/morning-briefing/assets/examples/` |
| `scripts/pr_review.py` | `.claude/skills/pr-automation/scripts/pr_review.py` |
| `scripts/pr_evaluate.py` | `tools/evaluation/pr_evaluate.py` |
| `tests/` | 각 스킬의 `tests/` 및 `tools/evaluation/tests/` |
