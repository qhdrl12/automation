"""가상 Jira와 GitHub를 한 번에 읽어 터미널에만 표시한다."""

import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from . import briefing_inputs as inputs
else:
    # Isolated script execution (-I) omits the script directory from sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import briefing_inputs as inputs

FIXTURE = Path(__file__).resolve().parents[1] / "assets/examples/morning.json"
Incomplete = inputs.Incomplete


def workdays(start, today, holidays):
    """시작일 다음 날부터 기준일까지의 근무일 수."""
    weeks, days = divmod((today - start).days, 7)
    extra = sum((start.weekday() + i) % 7 < 5 for i in range(1, days + 1))
    return weeks * 5 + extra - sum(start < d <= today and d.weekday() < 5 for d in holidays)


@dataclass(frozen=True)
class Assessment:
    action: tuple[int, date, str] | None
    evidence: str
    reviews: list[str]
    signals: set[str]


def review_priority(pr, blocking):
    """A lower value means the review should be considered first."""
    if blocking:
        return 4
    return 5 if pr.get("risk") == "high" else 6


def decision_advice(ticket, pulls, dependents):
    kind = ticket["decision"].get("kind")
    if kind not in ("review_first", "scope"):
        return "선택지가 없어 결정 근거부터 확인"
    pending = [p for p in pulls if p["state"] in ("open", "draft")]
    if ticket["incident"]:
        return "긴급 장애 대응을 우선하고 결정 시점 재확인"
    if any(p.get("checks") == "failure" for p in pending):
        return "검사 실패부터 확인하고 영향 범위 판단"
    if kind == "scope":
        return "배포 근거가 부족해 영향 범위와 보류 가능 항목부터 확인"
    if not any(p["state"] == "open" for p in pending):
        return "열린 변경이 없어 검토 대상부터 확인"
    if any(p.get("checks") != "success" or p["state"] == "draft" for p in pending):
        return "검사 또는 초안 상태를 확인한 뒤 검토 시점 결정"
    if dependents:
        return "후속 업무가 있어 오늘 검토"
    return "후속 대기가 확인되지 않아 검토 기한부터 확인"


def summarize(ticket, tickets, outside_states, pulls, dependents, today, holidays):
    state = ticket["state"]
    done = state == "done"
    details = []
    # 우선순위, 기한, 문안. 같은 일은 가장 시급한 한 가지 행동만 제시한다.
    actions = []
    signals: set[str] = set()
    if ticket["incident"] and not done:
        signals.add("incident")
        details.append("긴급 장애")
        actions.append((-1, today, "장애 영향과 복구 상황을 먼저 확인하세요."))
    decision = ticket.get("decision") or {}
    if not done and decision.get("state") == "pending":
        signals.add("decision")
        deadline = decision["due"]
        details.append(f"결정 대기 · {deadline}까지" if deadline else "결정 대기 · 기한 미확인")
        question = "결정할 내용과 선택지 확인 필요"
        if decision.get("kind") == "review_first":
            impact = ", ".join(dependents) + " 일정" if dependents else "확인 필요"
            question = f"오늘 먼저 검토할까요?\n   선택  오늘 검토 / 일정 조정   영향  {impact}"
        elif decision.get("kind") == "scope":
            question = "배포 범위를 확정할까요? — 전체 반영 / 일부 보류"
        question += "\n   추천  " + decision_advice(ticket, pulls, dependents)
        actions.append((0, deadline or date.max, question))
    if not done:
        blocked = state == "blocked"
        if blocked:
            details.append("차단 상태")
        for ref in sorted(set(ticket.get("blocked_by", []))):
            if ref in outside_states:
                if outside_states[ref] != "done":
                    details.append("차단 · 팀 밖 선행 업무 미완료")
                    blocked = True
            elif ref not in tickets:
                signals.add("unknown_dependency")
                details.append("선행 관계 미확인")
            elif tickets[ref]["state"] != "done":
                details.append(f"차단 · 선행 티켓 {ref} 미완료")
                blocked = True
        if blocked:
            signals.add("blocked")
            actions.append((1, today, "차단 사유와 해소 일정을 확인하세요."))
        due = ticket["due"]
        if due is not None and due < today:
            signals.add("late")
            details.append(f"지연 · 기한 {due}")
            actions.append(
                (
                    2,
                    due,
                    "회신 일정을 확인하세요."
                    if state == "waiting"
                    else "기한을 넘겼습니다. 남은 범위를 확인하세요.",
                )
            )

    pending = any(pr["state"] in ("open", "draft") for pr in pulls)
    merged = any(pr["state"] == "merged" for pr in pulls)
    if (done and pending) or (state == "active" and merged and not pending):
        signals.add("mismatch")
        details.append("불일치 후보 · " + ("완료 후 열린 PR" if done else "머지 후 진행 중"))
        actions.append((3, today, "남은 완료 조건을 확인하세요."))
    reviews = []
    for pr in pulls:
        checks = inputs.CHECKS.get(pr.get("checks"), "미확인")
        status = f"PR #{pr['number']} {inputs.PR_STATES[pr['state']]} · 검사 {checks}"
        if pr["state"] == "open" and pr.get("review") == "mine":
            if pr.get("risk") == "high":
                status += " · 높은 위험도"
            if pr.get("requested"):
                start = pr["requested"]
                days = workdays(start, today, holidays)
                if days:
                    status += f" · 리뷰 대기 {days}영업일"
                    priority = review_priority(pr, dependents and not done)
                    reason = {4: "후속 작업 대기", 5: "높은 위험도", 6: f"{days}영업일 대기"}[
                        priority
                    ]
                    actions.append((priority, start, f"PR #{pr['number']} 검토 · {reason}"))
                else:
                    status += " · 오늘 리뷰 요청" if start == today else " · 리뷰 대기 1영업일 미만"
            else:
                status += " · 리뷰 시점 미확인"
        reviews.append(status)
    if state == "active":
        history = [item.get("changed") for item in [ticket, *pulls]]
        if not all(history):
            details.append("이력 미확인")
        else:
            last = max(history)
            days = workdays(last, today, holidays)
            if days >= 3:
                signals.add("stale")
                details.append(f"정체 후보 · {days}영업일 변화 없음")
                actions.append((7, last, "계속 진행 중인지 확인하세요."))
    evidence = " · ".join(details) or inputs.TICKET_STATES[state]
    return Assessment(min(actions) if actions else None, evidence, reviews, signals)


def render(data):
    """Preserve the original combined-fixture entry point."""
    return render_briefing(inputs.from_fixture(data))


def analyze(briefing: inputs.BriefingInputs, *, include_completed=False):
    stamp = briefing.stamp
    tickets, linked = briefing.tickets, briefing.linked
    outside_states, holidays = briefing.outside_states, briefing.holidays
    rows: dict[int, tuple[str, bool, Assessment]] = {}
    exclusions: dict[str, list[str]] = {}
    dependents = defaultdict(list)
    skipped = {}
    for number, ticket in sorted(tickets.items()):
        if ticket["state"] != "done":
            for ref in set(ticket.get("blocked_by", [])):
                dependents[ref].append(f"티켓 {number}")
    for number, ticket in sorted(tickets.items()):
        active = briefing.active_sprint is not None and ticket["sprint"] == briefing.active_sprint
        operations = ticket.get("operations")
        pulls = linked.get(number, [])
        if operations is False and not active:
            skipped[number] = "스프린트·운영 범위 밖"
            continue
        if (
            not include_completed
            and ticket["state"] == "done"
            and not any(pr["state"] in ("open", "draft") for pr in pulls)
        ):
            skipped[number] = "완료된 업무"
            continue
        group = {True: "운영", False: "현재 스프린트", None: "분류 확인 필요"}[operations]
        assessment = summarize(
            ticket, tickets, outside_states, pulls, dependents[number], stamp.date(), holidays
        )
        rows[number] = (group, active, assessment)
    for ref, pulls in linked.items():
        if ref in skipped:
            group, reason = "진행 범위 밖 연결", skipped[ref]
        elif ref in outside_states:
            group, reason = "팀 범위 밖 연결", "팀 조건 밖"
        elif ref not in tickets:
            group, reason = "분류 확인 필요", "연결 미확인"
        else:
            continue  # 이미 팀 업무의 상세 근거로 표시했다.
        exclusions.setdefault(group, []).extend(f"  PR #{pr['number']} {reason}" for pr in pulls)
    return rows, exclusions, dependents


def render_briefing(briefing: inputs.BriefingInputs):
    rows, exclusions, _ = analyze(briefing)
    stamp, tickets = briefing.stamp, briefing.tickets
    groups: dict[str, list[str]] = {"현재 스프린트": [], "운영": [], "분류 확인 필요": []}
    actions = []
    for number, (group, active, result) in rows.items():
        ticket = tickets[number]
        both = " (스프린트 포함)" if active and ticket["operations"] else ""
        title = f"티켓 {number} {inputs.TOPICS.get(ticket['topic'], '주제 미확인')}"
        if result.action:
            priority, when, message = result.action
            actions.append((priority, when, number, f"{title} — {message}"))
        evidence = "\n      ".join([result.evidence, *result.reviews])
        groups[group].append(f"  {title}{both}  |  {evidence}")
    for group, messages in exclusions.items():
        groups.setdefault(group, []).extend(messages)
    lines = [
        f"아침 브리핑  ·  {stamp:%Y-%m-%d %H:%M} KST  ·  가상 자료 / 읽기 전용",
        f"조회 완료  Jira {briefing.jira_total}건 · GitHub PR {briefing.github_total}건 · 팀 조건 일치 {len(tickets)}건",
        f"텍스트 목록 {len(rows)}건 · 열린 PR이나 초안이 없는 완료 업무 제외",
        "",
        "오늘 먼저 볼 일",
    ]
    lines.extend(f"{i}. {a[-1]}" for i, a in enumerate(sorted(actions)[:3], 1))
    if not actions:
        lines.append(
            "  우선 조치 없음 · 아래 근거 참고" if any(groups.values()) else "  확인할 항목 없음"
        )
    for title, rows in groups.items():
        if title == "분류 확인 필요" and not rows:
            continue
        if title == "현재 스프린트" and briefing.active_sprint is None:
            lines.extend(["", "스프린트 미설정"])
            continue
        lines.extend(["", f"{title} {len(rows)}건", *rows])
    return "\n".join(lines)


def main(args):
    path = FIXTURE
    if len(args) == 2 and args[0] == "--fixture":
        path = Path(args[1])
    elif args:
        print("사용법  python3 -B scripts/run.py [--fixture 가상자료.json]")
        return 0 if args == ["--help"] else 2
    return execute(path, inputs.read_fixture, render_briefing)


def execute(path, read, render_output):
    retries = 0
    waits = (10, 30)
    try:
        while True:
            try:
                briefing = read(path)
                break
            except (TimeoutError, BlockingIOError):
                if retries == len(waits):
                    raise Incomplete("가상 자료 읽기 시간 초과") from None
                time.sleep(waits[retries])
                retries += 1
        output = render_output(briefing)
        if retries:
            print(f"가상 자료 조회 복구 · 재시도 {retries}회", file=sys.stderr)
        print(output)
        return 0
    except KeyboardInterrupt:
        print("사용자 중단 · 추가 조회 없음", file=sys.stderr)
        return 130
    except Incomplete as exc:
        reason = str(exc)
    except PermissionError:
        reason = "가상 자료 접근 거절"
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        reason = "가상 자료 형식 또는 접근 오류"
    now = datetime.now(inputs.KST)
    print(
        f"브리핑 중단 · {reason} · {now:%Y-%m-%d %H:%M:%S} KST · 재시도 {retries}회\n"
        "두 출처와 입력 형식을 확인한 뒤 다시 실행하세요.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
