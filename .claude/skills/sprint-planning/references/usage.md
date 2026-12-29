# 스프린트 계획

아래 명령은 SKILL.md가 있는 스킬 루트에서 실행합니다.

팀 가용 시간에서 운영 대응 여유와 선행 조건을 반영해 스프린트에 넣을 업무와 보류할 업무를 제안한다.

## 빠른 시작

이 스킬 폴더를 기준으로 Python 3.11 이상을 사용합니다.

- 데모 · `/sprint-planning demo` 또는 `python3 -IB scripts/prepare.py --demo`
- 검증 · `python3 -B -m unittest discover -s tests`
- 승인된 정제 자료 · `/sprint-planning local` 또는 `python3 -IB scripts/prepare.py --local`

예시 형식은 [demo.json](../assets/examples/demo.json)입니다. 직접 쓸 때는 새 파일 `.local/input.json`을 이 폴더 안에서만 관리하세요. 입력은 UTF-8 JSON이며 complete는 전체 자료 확인 후 true로 지정합니다. 원문, 이름, 이메일, 외부 주소, 운영 데이터, 인증 정보를 넣지 마세요. 파일이 없거나 잘못돼도 데모로 전환하지 않습니다.

capacity는 팀 전체의 가용 시간, reserve는 운영 최소 확보 시간입니다. items에 id, title, hours(양의 정수), priority(작을수록 먼저), operations(불리언), depends_on(선행 키 목록)을 둡니다. resolved에는 이미 충족된 선행 키만 넣습니다. 모든 시간은 동일 단위입니다.

Python은 입력을 검증하고 가공한 근거를 표준 출력에만 씁니다. 모델은 승인된 환경에서만 사용하세요. 추가 해석과 **투입 가능 범위와 보류 사유**은 Claude Code가 작성합니다. 결과를 게시하거나 외부 시스템을 변경하지 않습니다.

## 인수 기준

- 운영 예약분과 이미 잡힌 운영 시간 중 큰 값을 한 번만 차감한다. 운영으로 분류한 항목은 계획 업무에서 제외한다. 수치와 보류 사유는 그대로 쓴다. 선행 작업은 완료 또는 이번 계획에 포함된 경우에만 계획 후보로 인정한다. 선택은 우선순위 기준의 제안이며 최적해를 보장하지 않는다.
- 예시에서 근거로 확인할 내용은 계획 가능 60시간, 선정 52시간, 8시간, EXT-3입니다.
- 중복 ID와 내용이 모두 일치하면 한 번만 사용합니다. 충돌이 있거나 필수 정보가 잘못된 경우 실행을 중단합니다.

[가상 입력으로 만든 Claude Code 응답](../assets/examples/result.md)
