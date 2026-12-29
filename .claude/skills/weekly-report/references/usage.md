# 주간 보고

아래 명령은 SKILL.md가 있는 스킬 루트에서 실행합니다.

기간 내 업무 기록을 성과, 운영, 위험, 결정 요청, 다음 주 계획으로 묶어 팀 주간 보고 초안을 작성한다.

## 빠른 시작

이 스킬 폴더를 기준으로 Python 3.11 이상을 사용합니다.

- 데모 · `/weekly-report demo` 또는 `python3 -IB scripts/prepare.py --demo`
- 검증 · `python3 -B -m unittest discover -s tests`
- 승인된 정제 자료 · `/weekly-report local` 또는 `python3 -IB scripts/prepare.py --local`

예시 형식은 [demo.json](../assets/examples/demo.json)입니다. 직접 쓸 때는 새 파일 `.local/input.json`을 이 폴더 안에서만 관리하세요. 입력은 UTF-8 JSON이며 complete는 전체 자료 확인 후 true로 지정합니다. 원문, 이름, 이메일, 외부 주소, 운영 데이터, 인증 정보를 넣지 마세요. 파일이 없거나 잘못돼도 데모로 전환하지 않습니다.

start와 end는 양 끝을 포함하는 보고 기간(최대 7일). events의 id는 사건별 고유 키, date는 기록일, ref는 업무 키입니다. kind는 done/merged/operations/risk/decision/next, note는 승인된 짧은 사실입니다. next의 date도 계획을 기록한 날입니다.

Python은 입력을 검증하고 가공한 근거를 표준 출력에만 씁니다. 모델은 승인된 환경에서만 사용하세요. 추가 해석과 **근거가 연결된 주간 보고 초안**은 Claude Code가 작성합니다. 결과를 게시하거나 외부 시스템을 변경하지 않습니다.

## 인수 기준

- 입력 기간을 명시한다. 같은 업무의 병합과 완료를 이중 성과로 세지 않는다. 병합을 배포로 해석하지 않는다. 기록에 없는 성과 수치와 인과를 만들지 않는다. 보고 범위 밖 사건은 제외한다.
- 예시에서 근거로 확인할 내용은 DEMO-41, 배포 전, DEMO-45입니다.
- 중복 ID와 내용이 모두 일치하면 한 번만 사용합니다. 충돌이 있거나 필수 정보가 잘못된 경우 실행을 중단합니다.

[가상 입력으로 만든 Claude Code 응답](../assets/examples/result.md)

## 점검 결과 재사용

Jira에서 검토한 events를 해당 주의 events에 추가합니다. 예를 들어 6월 15일의 위험은 해당 날짜를 포함하는 보고 기간에서만 표시합니다. start, end, complete는 이 보고서에서 직접 확인합니다. 동일한 이벤트 ID·내용은 한 번만 집계하고 서로 다르면 중단합니다. 같은 ref가 기간 중 병합과 완료에 모두 등장하면 완료 업무 한 건으로 계산하고 두 사건의 근거는 그대로 보존합니다. 관찰 당시의 위험은 현재 상태를 확정하지 않습니다.
