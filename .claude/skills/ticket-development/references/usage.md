# 티켓 개발 인계

아래 명령은 SKILL.md가 있는 스킬 루트에서 실행합니다.

개발 착수 전 티켓의 여섯 필수 항목을 검증하고 GitHub 이슈 초안, 구현 범위와 테스트 계획을 작성한다.

## 빠른 시작

이 스킬 폴더를 기준으로 Python 3.11 이상을 사용합니다.

- 데모 · `/ticket-development demo` 또는 `python3 -IB scripts/prepare.py --demo`
- 검증 · `python3 -B -m unittest discover -s tests`
- 승인된 정제 자료 · `/ticket-development local` 또는 `python3 -IB scripts/prepare.py --local`

예시 형식은 [demo.json](../assets/examples/demo.json)입니다. 직접 쓸 때는 새 파일 `.local/input.json`을 이 폴더 안에서만 관리하세요. 입력은 UTF-8 JSON이며 complete는 전체 자료 확인 후 true로 지정합니다. 원문, 이름, 이메일, 외부 주소, 운영 데이터, 인증 정보를 넣지 마세요. 파일이 없거나 잘못돼도 데모로 전환하지 않습니다.

id는 업무 키입니다. background는 배경, scope는 포함할 변경, exclusions는 제외 범위, acceptance와 verification은 각각 동일한 id로 대응하는 완료 조건과 검증 방법 목록입니다. 각 항목은 id와 note를 가집니다. risk는 low/medium/high입니다. 빠진 항목은 질문 대상으로 남깁니다.

Python은 입력을 검증하고 가공한 근거를 표준 출력에만 씁니다. 모델은 승인된 환경에서만 사용하세요. 추가 해석과 **착수 가능 여부와 이슈·개발 계획**은 Claude Code가 작성합니다. 결과를 게시하거나 외부 시스템을 변경하지 않습니다.

## 인수 기준

- 필수 항목과 검증 대응이 누락되면 질문만 남기고 이슈 작성과 구현을 중단한다. 위험도가 높거나 설계 결정이 필요하면 사람의 판단을 요청한다. 요구사항과 추정한 구현 방식을 섞지 않는다. 같은 업무 키의 기존 이슈·PR 확인을 다음 단계로 명시한다.
- 예시에서 근거로 확인할 내용은 DEMO-61, C1, C2, 중간입니다.
- 중복 ID와 내용이 모두 일치하면 한 번만 사용합니다. 충돌이 있거나 필수 정보가 잘못된 경우 실행을 중단합니다. 티켓의 보완 질문은 정상적인 초안 결과입니다.

[가상 입력으로 만든 Claude Code 응답](../assets/examples/result.md)
