# __SKILL_NAME__ · 시작 예시

이 문서가 속한 스킬 루트에서 실행합니다. Python 3.11 이상을 사용합니다.

- Claude Code · `/__SKILL_NAME__ demo`
- Python · `python3 -IB scripts/prepare.py --demo`
- 검사 · `python3 -B -m unittest discover -s tests`

[예시 입력](../assets/examples/demo.json)의 complete가 true이고 항목이 유효한 경우에만 대기 업무를 제시합니다. 같은 ID와 같은 상태는 한 번만 세고 상태가 충돌하면 중단합니다. 기대 결과는 DEMO-1 한 건입니다.

실제 업무에 맞춰 입력·판정·출력 및 실패 검사를 함께 바꾸세요. 현재 버전은 로컬 실무 입력, 외부 조회, 파일 저장을 지원하지 않습니다.
