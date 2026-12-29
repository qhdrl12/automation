# Jira 정리

아래 명령은 SKILL.md가 있는 스킬 루트에서 실행합니다.

누락된 완료 조건, 일정 지연, 차단·정체 및 티켓과 PR의 상태 불일치를 찾고 변경 초안을 작성한다.

## 빠른 시작

이 스킬 폴더를 기준으로 Python 3.11 이상을 사용합니다.

- 데모 · `/jira-maintenance demo` 또는 `python3 -IB scripts/prepare.py --demo`
- 검증 · `python3 -B -m unittest discover -s tests`
- 승인된 정제 자료 · `/jira-maintenance local` 또는 `python3 -IB scripts/prepare.py --local`

예시 형식은 [demo.json](../assets/examples/demo.json)입니다. 직접 쓸 때는 새 파일 `.local/input.json`을 이 폴더 안에서만 관리하세요. 입력은 UTF-8 JSON이며 complete는 전체 자료 확인 후 true로 지정합니다. 원문, 이름, 이메일, 외부 주소, 운영 데이터, 인증 정보를 넣지 마세요. 파일이 없거나 잘못돼도 데모로 전환하지 않습니다.

as_of와 changed, due는 YYYY-MM-DD. holidays는 휴일 목록. tickets의 id는 업무 키, state는 planned/waiting/active/blocked/done, changed는 티켓 상태와 연결 PR 중 가장 최근 변경일 또는 null, due는 기한 또는 null, acceptance는 완료 조건 목록입니다. blocked_by는 아직 끝나지 않은 선행 업무 키, prs는 번호와 open/draft/merged/closed 상태를 가진 목록입니다.

Python은 입력을 검증하고 가공한 근거를 표준 출력에만 씁니다. 모델은 승인된 환경에서만 사용하세요. 추가 해석과 **확인할 티켓과 변경 전후**은 Claude Code가 작성합니다. 결과를 게시하거나 외부 시스템을 변경하지 않습니다.

## 인수 기준

- 위험 신호를 빠짐없이 보존하고, 같은 티켓의 신호를 한 줄로 묶는다. PR이 병합됐더라도 후속 작업이나 배포 대기가 있는지 묻고 완료로 단정하지 않는다. 기한과 완료 조건이 빠졌다면 임의로 만들지 않는다.
- 예시에서 근거로 확인할 내용은 DEMO-42, 병합, DEMO-43, 3영업일입니다.
- 중복 ID와 내용이 모두 일치하면 한 번만 사용합니다. 충돌이 있거나 필수 정보가 잘못된 경우 실행을 중단합니다.

[가상 입력으로 만든 Claude Code 응답](../assets/examples/result.md)

## 주간 보고에 전달하기

`/jira-maintenance demo weekly` 또는 승인한 `/jira-maintenance local weekly`를 요청합니다. Python은 `python3 -IB scripts/prepare.py --demo --weekly-events`로 같은 JSON을 출력합니다. 점검 대상 한 건당 관찰일, 업무 키와 분류를 전달합니다. 원문, 제목, 완료 조건 내용과 PR 본문을 복사하지 않습니다. 오늘이 기한인 미완료 건도 점검에 포함하지만 지연으로 세지 않습니다. 날짜는 YYYY-MM-DD만 받습니다.

검토자가 주간 보고의 해당 기간과 자료 완전성을 확인한 뒤 events 배열에 합칩니다. 같은 날짜와 키는 같은 이벤트 ID입니다. 당일 재점검으로 내용이 바뀌면 두 관찰 중 사용할 것을 사람이 확인해야 합니다. 주간 보고는 충돌을 임의로 덮어쓰지 않습니다.

계획으로 옮길 때는 진행할 업무만 골라 id, state, blocked_by, due를 유지합니다. 계획용 title, hours, priority, operations와 기준일은 별도로 확인합니다. 완료 업무는 resolved 키로만 전달합니다.

브리핑의 waiting은 계획 대기입니다. 시작 전 후보로 유지하며 진행 중의 정체 건수나 완료 실적으로 계산하지 않습니다.

Claude Code에서 주간 인계는 일반 데모와 다른 명령입니다. 추가 실행 승인이 필요할 수 있습니다. 비대화형 환경에서 권한 확인이 거절되면 종료 코드가 0이어도 인계가 중단될 수 있습니다. 실패 안내나 빈 응답을 점검 대상 0건으로 해석하지 마세요.

자동 전달 시 Python 명령의 표준 출력만 사용합니다. 모델의 문장 전체를 JSON으로 취급하지 않습니다. 원본과 대조한 뒤 사건 배열을 사용합니다.
