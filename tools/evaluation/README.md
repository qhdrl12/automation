# 검증 전후를 짝지어 평가하기

같은 변경, 같은 원문 후보에서 시작해 독립 검증이 읽을 양과 탐지 결과를 어떻게 바꾸는지 비교합니다. 기존 방식은 문구와 위치가 완전히 같은 후보만 묶습니다. 개선 방식은 발생 조건과 원인, 영향이 같은 항목을 독립 검증자가 묶고 정적 근거와 반례를 함께 기록합니다. 한 명만 발견한 결함도 버리지 않습니다.

## 경계

- 검토는 로컬 전용입니다. 저장소 루트에서 실행합니다. [단건 스킬](../../.claude/skills/pr-automation/SKILL.md)의 검증 코드를 재사용합니다. 반복 평가에서 각 검토자와 채점자는 별도로 호출합니다. 파이썬 도구는 자료 준비, 검증 요청 생성, 판정의 완전성 검사와 점수 집계를 맡습니다. 자동으로 모델 API를 호출하거나 게시하지 않습니다.
- 사례 하나에 같은 공개 PR의 서로 다른 두 커밋이 필요합니다. 기준 버전은 검토하려는 변경이 있는 시점, 비교 버전은 수정 뒤의 시점입니다. 프로젝트와 버전은 사전에 정합니다. PR마다 자체 기준을 쓰며 점수를 서로 합치지 않습니다.
- 사례별 정답은 후보 생성·검증이 끝난 뒤에만 사용합니다. 정답이 없는 경우 빈 배열로 두고 점수를 산정하지 않습니다. 적중이 없다는 뜻의 0건과 구분합니다.
- 자료와 응답은 신뢰하는 작업자가 관리하는 전용 로컬 폴더에 두세요. 자료의 불일치 검사는 실수에 의한 변경을 찾으며, 폴더 전체를 수정할 수 있는 사람의 위변조를 인증하지는 않습니다.

## 준비

아래 형식의 개인 설정을 작성합니다. 입력 이름은 영문 소문자로 시작하는 48자 이내의 영문 소문자, 숫자, 밑줄, 하이픈 조합입니다. 실제 경로나 인증 값은 커밋하지 않습니다.

```json
{
  "repeats": 3,
  "cases": {
    "example": {
      "repo": "OWNER/REPO",
      "pr": 123,
      "root": "/path/to/local/clone",
      "a": "FULL_SHA_OF_EARLIER_REVISION",
      "b": "FULL_SHA_OF_LATER_REVISION"
    }
  }
}
```

```sh
python3 -IB tools/evaluation/pr_evaluate.py init .review-local/trial --config cases.local.json
```

공개 GitHub에서 PR 소속과 기준 커밋을 확인하고, 신뢰하는 로컬 Git 객체에서 변경을 추출합니다. 대상 코드는 실행하지 않습니다. 매번 새로운 폴더를 씁니다. 3회 반복에는 한 사례당 최초 검토 18회와 별도 검증 6회가 필요합니다.

## 읽기 전용 실행 순서

1. **독립 검토**. `runs/이름/a/1/` 등 각 폴더의 `contract.txt`, `flow.txt`, `tests.txt`를 각각 새 검토자에게 전달합니다. 해당 파일 하나만 읽고 그 안에 정의한 JSON을 같은 이름의 `.json`으로 한 번만 저장합니다. 버전이나 회차를 넘나들며 문맥을 공유하지 않습니다.
2. **검증 요청**. 아래 첫 명령으로 각 폴더에 `verify.txt`를 만듭니다. 초기 검토에 참여하지 않은 검증자에게 해당 파일 하나만 제공해 `verify.json`을 받습니다. 같은 원인과 영향인 후보만 묶습니다. 별도 확인한 누락은 `additional`에만 남깁니다.
3. **결과 확정**. 두 번째 명령으로 모든 회차의 후보가 한 번씩 판정됐는지 검사하고 로컬 `draft.txt`와 `frozen.json`을 만듭니다. 누락과 형식 오류는 중단 사유입니다. 미확인 근거는 미완료로 표시합니다.

```sh
python3 -IB tools/evaluation/pr_evaluate.py verify .review-local/trial
python3 -IB tools/evaluation/pr_evaluate.py freeze .review-local/trial
```

## 기준 대조와 자동 집계

비교하는 변경의 발생 조건과 사용자 영향이 담긴 근거만 남깁니다. 형식은 다음과 같습니다. 예시는 가상 자료입니다.

```json
{
  "example": [
    {"id":"empty-result","condition":"입력이 비어 있을 때","impact":"응답 규약과 달리 결과 필드가 누락됨"}
  ]
}
```

```sh
python3 -IB tools/evaluation/pr_evaluate.py judge .review-local/trial --references references.local.json
```

이전에 참여하지 않은 채점자에게 사례별 `judging/이름/judge.txt` 하나만 제공합니다. 버전, 역할, 검증 결론을 가린 후보 중 기준별로 발생 조건과 영향이 모두 같은 번호를 찾습니다. 응답을 같은 폴더의 `judge.json`으로 저장합니다. 후보 번호와 기준 누락을 확인한 뒤 집계합니다.

```sh
python3 -IB tools/evaluation/pr_evaluate.py score .review-local/trial --references references.local.json
```

도구가 `results.json`과 회차별 초안 링크가 있는 `summary.md`를 만듭니다. `a`와 `b`는 대상 코드의 두 시점입니다. 각 시점의 `before`는 기존 후보, `after`는 근거가 확인된 묶음의 대표 후보 기준입니다. 같은 기준은 회차당 최대 1회 적중합니다. `possible`은 보류 후보, `extra_hits`는 검증 중 추가로 발견한 후보에 대응한 기준입니다. 최초 탐지율에 합산하지 않습니다.

`with_extra`는 근거 확인과 추가 발견의 기준 적중을 합친 집합이며 같은 기준은 한 번만 셉니다. `promoted`는 관찰에서 이어진 추가 발견 수, `resolved`는 참고 문맥을 인용해 해소한 최초 미확인 수, `unresolved`는 남은 미확인 수입니다. 관찰 판정이 하나라도 미확인으로 남으면 그 회차는 미완료입니다.

`raw`는 원본 수, `unique`는 완전히 같은 지적을 정리한 수, `grouped`는 원인별 묶음 수입니다. 사람의 확인 대상은 `supported`, `uncertain`, `additional`을 합산합니다. `rejected`는 근거와 함께 따로 남깁니다. `incomplete` 회차는 미확인으로 표시하고 요약 지표에서 제외합니다. 두 버전이 모두 완료된 횟수는 `paired_complete`에서 확인합니다. 반증이나 기준 미일치가 곧 오탐을 뜻하지는 않습니다. 읽을 항목 감소가 실제 시간 절감인지도 따로 측정해야 합니다.
