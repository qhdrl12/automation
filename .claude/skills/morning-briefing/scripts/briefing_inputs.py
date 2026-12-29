"""가상 입력의 파일 형식과 출처별 규칙을 브리핑 판단에서 분리한다."""

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))

# 입력의 제목, 본문, 사용자명, URL은 출력에 사용하지 않는다.
TOPICS = {
    "guide": "실습 안내서",
    "workshop": "실습 준비",
    "catalog": "목록 조회",
    "request": "연동 문의",
    "examples": "예제 점검",
    "setup": "실습 환경",
    "scope": "배포 범위",
    "test": "부하 테스트",
    "api": "API 명세",
}
CHECKS = {"success": "성공", "pending": "대기", "failure": "실패"}
PR_STATES = {"open": "검토 중", "draft": "초안", "merged": "머지", "closed": "종료"}
TICKET_STATES = {
    "active": "진행 중",
    "blocked": "차단 상태",
    "waiting": "계획 대기",
    "done": "완료",
    "planned": "시작 전",
}


@dataclass(frozen=True)
class BriefingInputs:
    stamp: datetime
    holidays: frozenset[date]
    active_sprint: int | None
    jira_total: int
    github_total: int
    tickets: dict[int, dict]
    outside_states: dict[int, str]
    linked: dict[int | None, list[dict]]


class Incomplete(Exception):
    """원본 값 대신 정해진 오류 사유만 표시한다."""


def require(condition, reason):
    if not condition:
        raise Incomplete(reason)


def valid_id(value):
    return type(value) is int and 0 < value < 1_000_000


def valid_text(value):
    return isinstance(value, str) and bool(value.strip())


def known(value, choices, name):
    require(value is None or isinstance(value, str), f"{name} 코드 형식 오류")
    return value if value in choices else None


def source(part, name, collection, identifier):
    require(isinstance(part, dict), f"{name} 출처 누락")
    require(part.get("environment") == "synthetic", f"{name} 가상 환경 미확인")
    require(part.get("complete") is True and not part.get("error"), f"{name} 조회 미완료")
    try:
        stamp = datetime.fromisoformat(part.get("as_of"))
    except (TypeError, ValueError):
        raise Incomplete(f"{name} 기준 시각 오류") from None
    require(stamp.utcoffset() == KST.utcoffset(None), f"{name} 한국 기준 시각 미확인")
    rows = part.get(collection)
    require(isinstance(rows, list), f"{name} 목록 누락")
    unique: dict[int, dict] = {}
    for row in rows:
        require(isinstance(row, dict) and valid_id(row.get(identifier)), f"{name} 식별자 오류")
        number = row[identifier]
        if number in unique:
            # 객체 키 순서는 무시하되 중첩된 값에서도 false와 0 등을 구분한다.
            previous = json.dumps(unique[number], sort_keys=True, allow_nan=False)
            current = json.dumps(row, sort_keys=True, allow_nan=False)
            require(previous == current, f"{name} 중복 내용 충돌")
        else:
            unique[number] = row
    require(
        type(part.get("total")) is int and part["total"] == len(unique), f"{name} 전체 건수 불일치"
    )
    # Compare original records before normalizing dates or dropping unused fields.
    for number, row in unique.items():
        normalized = row.copy()
        for field in ("changed", "requested"):
            if row.get(field) is not None:
                try:
                    changed = date.fromisoformat(row[field])
                except (ValueError, TypeError):
                    raise Incomplete(f"{name} 이력 날짜 오류") from None
                require(changed <= stamp.date(), f"{name} 미래 이력")
                normalized[field] = changed
        unique[number] = normalized
    return unique, stamp


def parse_due(value):
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise Incomplete("Jira 기한 날짜 오류") from None


def read_jira(part):
    tickets, stamp = source(part, "Jira", "tickets", "id")
    team = part.get("team")
    require(
        isinstance(team, dict)
        and team.get("match") in ("all", "any")
        and valid_text(team.get("component"))
        and valid_text(team.get("label")),
        "Jira 팀 조건 미확인",
    )
    require(
        "active_sprint" in part
        and (part["active_sprint"] is None or valid_id(part["active_sprint"])),
        "Jira 스프린트 조회 오류",
    )
    match = all if team["match"] == "all" else any
    selected = {}
    outside_states = {}
    for number, ticket in tickets.items():
        for field in ("components", "labels"):
            require(
                isinstance(ticket.get(field), list) and all(map(valid_text, ticket[field])),
                "Jira 팀 분류 오류",
            )
        require(known(ticket.get("state"), TICKET_STATES, "Jira"), "Jira 상태 미확인")
        due = parse_due(ticket.get("due"))
        decision = ticket.get("decision")
        if decision is not None:
            require(
                isinstance(decision, dict) and decision.get("state") in ("pending", "resolved"),
                "Jira 결정 상태 미확인",
            )
            decision = {
                "state": decision["state"],
                "due": parse_due(decision.get("due")),
                "kind": known(decision.get("kind"), ("review_first", "scope"), "Jira"),
            }
        require(
            "sprint" in ticket and (ticket["sprint"] is None or valid_id(ticket["sprint"])),
            "Jira 스프린트 정보 오류",
        )
        require(
            ticket.get("operations") is None or type(ticket["operations"]) is bool,
            "Jira 운영 분류 오류",
        )
        require(type(ticket.get("incident", False)) is bool, "Jira 장애 표시 오류")
        refs = ticket.get("blocked_by", [])
        require(
            isinstance(refs, list) and all(map(valid_id, refs)) and number not in refs,
            "Jira 선행 관계 오류",
        )
        matches = (team["component"] in ticket["components"], team["label"] in ticket["labels"])
        if match(matches):
            selected[number] = {
                "topic": known(ticket.get("topic"), TOPICS, "Jira"),
                "sprint": ticket["sprint"],
                "operations": ticket.get("operations"),
                "state": ticket["state"],
                "changed": ticket.get("changed"),
                "blocked_by": tuple(refs),
                "incident": ticket.get("incident", False),
                "due": due,
                "decision": decision,
            }
        else:
            outside_states[number] = ticket["state"]
    return selected, outside_states, stamp


def read_github(part):
    pulls, stamp = source(part, "GitHub", "pull_requests", "number")
    linked: dict[int | None, list[dict]] = defaultdict(list)
    for number in sorted(pulls):
        pr = pulls[number]
        require(pr.get("ticket") is None or valid_id(pr["ticket"]), "GitHub 연결 키 오류")
        require(known(pr.get("state"), PR_STATES, "GitHub"), "GitHub PR 상태 미확인")
        require(pr.get("review") in ("mine", "other", "done", "none"), "GitHub 리뷰 상태 미확인")
        linked[pr.get("ticket")].append(
            {
                "number": number,
                "state": pr["state"],
                "review": pr["review"],
                "checks": known(pr.get("checks"), CHECKS, "GitHub"),
                "risk": "high" if pr.get("risk") == "high" else None,
                "requested": pr.get("requested"),
                "changed": pr.get("changed"),
            }
        )
    return dict(linked), stamp


def from_sources(*, jira=None, github=None, holidays=()) -> BriefingInputs:
    """Validate two independent synthetic responses before returning any result."""
    tickets, outside_states, stamp = read_jira(jira)
    linked, github_stamp = read_github(github)
    require(stamp == github_stamp, "두 출처의 기준 시각 불일치")
    require(isinstance(holidays, (list, tuple)), "휴일 목록 오류")
    try:
        days_off = frozenset(date.fromisoformat(day) for day in holidays)
    except (TypeError, ValueError):
        raise Incomplete("휴일 날짜 오류") from None
    return BriefingInputs(
        stamp=stamp,
        holidays=days_off,
        active_sprint=jira["active_sprint"],
        jira_total=jira["total"],
        github_total=github["total"],
        tickets=tickets,
        outside_states=outside_states,
        linked=linked,
    )


def unique_fields(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "가상 자료 필드 중복")
    return obj


def from_fixture(data) -> BriefingInputs:
    require(isinstance(data, dict), "가상 자료 형식 오류")
    return from_sources(
        jira=data.get("jira"), github=data.get("github"), holidays=data.get("holidays", ())
    )


def read_data(path: Path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_fields)


def read_fixture(path: Path) -> BriefingInputs:
    return from_fixture(read_data(path))
