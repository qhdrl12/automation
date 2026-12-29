# 위키 최신화

아래 명령은 SKILL.md가 있는 스킬 루트에서 실행합니다.

코드와 결정 기록에 근거해 위키의 오래된 설명을 식별하고 수정 전후 및 게시 전 검토 사항을 작성한다.

## 빠른 시작

이 스킬 폴더를 기준으로 Python 3.11 이상을 사용합니다.

- 데모 · `/wiki-maintenance demo` 또는 `python3 -IB scripts/prepare.py --demo`
- 검증 · `python3 -B -m unittest discover -s tests`
- 승인된 정제 자료 · `/wiki-maintenance local` 또는 `python3 -IB scripts/prepare.py --local`

예시 형식은 [demo.json](../assets/examples/demo.json)입니다. 직접 쓸 때는 새 파일 `.local/input.json`을 이 폴더 안에서만 관리하세요. 입력은 UTF-8 JSON이며 complete는 전체 자료 확인 후 true로 지정합니다. 원문, 이름, 이메일, 외부 주소, 운영 데이터, 인증 정보를 넣지 마세요. 파일이 없거나 잘못돼도 데모로 전환하지 않습니다.

facts의 각 id는 문서 내 한 주제의 고유 키입니다. page는 문서 키, documented는 현재 문구, observed는 실제 확인된 동작, evidence는 근거 키, approved는 해당 동작이 확정된 상태인지 여부입니다. 근거가 없으면 null을 씁니다.

Python은 입력을 검증하고 가공한 근거를 표준 출력에만 씁니다. 모델은 승인된 환경에서만 사용하세요. 추가 해석과 **문서별 수정 제안과 근거**은 Claude Code가 작성합니다. 결과를 게시하거나 외부 시스템을 변경하지 않습니다.

## 인수 기준

- 문구 차이는 후보에 불과하다. 의미가 같으면 변경 제안에서 빼고 이유를 남긴다. 근거가 없거나 아직 결정되지 않았으면 확인만 요청한다. 설계 결정을 대신 내리지 않는다. 기존 문서의 관련 문단만 바꾸는 최소안을 작성한다.
- 예시에서 근거로 확인할 내용은 GUIDE-2, DEMO-61, F2, 보류입니다.
- 중복 ID와 내용이 모두 일치하면 한 번만 사용합니다. 충돌이 있거나 필수 정보가 잘못된 경우 실행을 중단합니다.

[가상 입력으로 만든 Claude Code 응답](../assets/examples/result.md)
