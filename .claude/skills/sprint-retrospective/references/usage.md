# 스프린트 회고

아래 명령은 SKILL.md가 있는 스킬 루트에서 실행합니다.

스프린트 종료 기록에서 최초 약속, 중도 추가, 이월, 운영 부담과 반복 병목을 구분하고 개선 실험 하나를 제안한다.

## 빠른 시작

이 스킬 폴더를 기준으로 Python 3.11 이상을 사용합니다.

- 데모 · `/sprint-retrospective demo` 또는 `python3 -IB scripts/prepare.py --demo`
- 검증 · `python3 -B -m unittest discover -s tests`
- 승인된 정제 자료 · `/sprint-retrospective local` 또는 `python3 -IB scripts/prepare.py --local`

예시 형식은 [demo.json](../assets/examples/demo.json)입니다. 직접 쓸 때는 새 파일 `.local/input.json`을 이 폴더 안에서만 관리하세요. 입력은 UTF-8 JSON이며 complete는 전체 자료 확인 후 true로 지정합니다. 원문, 이름, 이메일, 외부 주소, 운영 데이터, 인증 정보를 넣지 마세요. 파일이 없거나 잘못돼도 데모로 전환하지 않습니다.

items의 id는 업무 키, cohort는 committed 또는 added, outcome은 done/carried/removed, operations는 불리언, blocker는 dependency/review/scope/incident 또는 null입니다. blocker는 기록으로 확인한 주된 차단 요인 한 가지입니다.

Python은 입력을 검증하고 가공한 근거를 표준 출력에만 씁니다. 모델은 승인된 환경에서만 사용하세요. 추가 해석과 **이월 근거와 다음 스프린트 실험**은 Claude Code가 작성합니다. 결과를 게시하거나 외부 시스템을 변경하지 않습니다.

## 인수 기준

- 최초 약속 대비 완료를 기준으로 삼고 중도 추가와 제외를 별도로 표시한다. 운영 업무가 겹쳐도 총계를 더하지 않는다. 차단 요인은 관찰 결과로만 쓰고 개인별 순위나 성과 평가를 금지한다. 비교 자료 없이 지난번 대비 추세를 단정하지 않는다.
- 예시에서 근거로 확인할 내용은 1/4, 이월 2건, 중도 추가 1건, 외부 의존성 2건입니다.
- 중복 ID와 내용이 모두 일치하면 한 번만 사용합니다. 충돌이 있거나 필수 정보가 잘못된 경우 실행을 중단합니다.

[가상 입력으로 만든 Claude Code 응답](../assets/examples/result.md)
