"""Render one offline briefing from checked synthetic data. No model or network calls."""

import sys
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
from string import Template
from typing import TYPE_CHECKING

if TYPE_CHECKING or __package__:
    from . import run
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import run

inputs = run.inputs
ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "assets/templates/briefing.html"
FIXTURE = ROOT / "assets/examples/dashboard.json"
OUTPUT = ROOT / ".review-local/morning-briefing.html"
GROUP = {"현재 스프린트": "sprint", "운영": "ops", "분류 확인 필요": "unknown"}
STATUS = {
    "incident": ("긴급 장애", "red"),
    "decision": ("결정 대기", "blue"),
    "blocked": ("차단", "orange"),
    "late": ("기한 초과", "red"),
    "mismatch": ("불일치 후보", "violet"),
    "stale": ("정체 후보", "slate"),
}
CHOICES = {
    "review_first": ("오늘 검토할까요?", "오늘 검토 / 일정 조정"),
    "scope": ("범위를 확정할까요?", "전체 반영 / 일부 보류"),
}
AGENDA = {
    "sprint": ("스프린트 점검", "선행 업무와 일정 조정안 준비"),
    "review": ("변경 검토", "열린 PR의 검사 결과와 보류할 범위 확인"),
    "ops": ("운영 점검", "미해결 문의와 대응 일정 확인"),
}
GOALS = {"workshop": "실습 준비 완료", "release": "배포 준비 완료"}
CHEVRON = '<span class="caret" aria-hidden="true">⌄</span>'


def title(ticket):
    return inputs.TOPICS.get(ticket["topic"], "주제 미확인")


def entry(ref, label, detail, marker=""):
    return (
        f'<div class="entry" {marker}><span class="ref">{escape(ref)}</span>'
        f'<div><strong>{escape(label)}</strong><div class="desc">{escape(detail)}</div></div></div>'
    )


def fold(items, empty, limit=3):
    if not items:
        return f'<p class="info">{empty}</p>'
    visible = "".join(items[:limit])
    if len(items) > limit:
        visible += (
            f'<details class="detailbox"><summary>나머지 {len(items) - limit}건 보기</summary>'
            + "".join(items[limit:])
            + "</details>"
        )
    return visible


def status(ticket, assessment):
    for code, value in STATUS.items():
        if code in assessment.signals:
            return value
    return inputs.TICKET_STATES[ticket["state"]], "slate"


def decision_text(ticket):
    decision = ticket["decision"]
    question, choices = CHOICES.get(
        decision.get("kind"), ("무엇을 결정해야 할까요?", "선택지 확인 필요")
    )
    deadline = decision["due"]
    return (
        question,
        choices,
        f"{deadline.month}월 {deadline.day}일까지" if deadline else "기한 미확인",
    )


def focus(b, rows, dependents):
    actions = [(row.action, n) for n, (_, _, row) in rows.items() if row.action]
    if not actions:
        return (
            '<div class="heroMeta"><b>조회 완료</b></div><h2>우선 조치 없음</h2><p class="impact">미확인 항목과 일정은 아래에서 확인하세요.</p>',
            "",
        )
    # Match the text briefing's priority, date and deterministic ticket ordering.
    actions.sort(key=lambda x: (x[0][0], x[0][1], x[1]))
    parts = []
    for index, ((priority, _, message), n) in enumerate(actions[:3]):
        ticket, row = b.tickets[n], rows[n][2]
        label, color = status(ticket, row)
        if 4 <= priority <= 6:
            label, color = "리뷰 대기", "blue"
        question, reason, advise = label, row.evidence, message
        if priority == 0:
            question, choices, deadline = decision_text(ticket)
            reason = deadline
            if dependents[n]:
                reason += (
                    " · 후속 업무 "
                    + ", ".join(dependents[n][:3])
                    + (f" 외 {len(dependents[n]) - 3}건" if len(dependents[n]) > 3 else "")
                )
            advise = (
                choices
                + " · 추천 "
                + run.decision_advice(ticket, b.linked.get(n, []), dependents[n])
            )
        if index == 0:
            proof = (
                row.reviews[0]
                if len(row.reviews) == 1
                else (f"연결 PR {len(row.reviews)}건" if row.reviews else "")
            )
            parts.append(
                f'<div class="heroMeta" data-first="{n}" data-focus="{n}"><b>{label}</b> · 티켓 {n}</div>'
                f'<h2>{title(ticket)}{"," if priority == 0 else ""} <em>{question}</em></h2><p class="impact">{escape(reason)}</p>'
                f'<div class="proof">{escape(proof)}</div>'
                f'<div class="insight"><b>{"선택지" if priority == 0 else "확인할 일"}</b><span>{escape(advise)}</span></div>'
            )
        else:
            parts.append(
                f'<article class="item" data-focus="{n}"><div><div class="head"><span class="badge {color}">{label}</span>'
                f"<h3>{title(ticket)}</h3></div><p>티켓 {n} · {escape(advise)}</p></div></article>"
            )
    return parts[0], "".join(parts[1:])


def approvals(b, rows, dependents):
    decisions, queue = [], []
    for n, (_, _, row) in rows.items():
        ticket = b.tickets[n]
        if "decision" in row.signals:
            _, choices, deadline = decision_text(ticket)
            impact = " · 후속 " + ", ".join(dependents[n]) if dependents[n] else ""
            advice = run.decision_advice(ticket, b.linked.get(n, []), dependents[n])
            decisions.append(
                (
                    ticket["decision"]["due"] or date.max,
                    n,
                    entry(
                        f"#{n}",
                        title(ticket),
                        f"{deadline} · {choices}{impact} · 추천 {advice}",
                        f'data-decision="{n}"',
                    ),
                )
            )
        for pr in b.linked.get(n, []):
            if pr["state"] != "open" or pr["review"] != "mine":
                continue
            high = pr["risk"] == "high"
            requested = pr["requested"]
            wait = "요청일 미확인"
            if requested:
                days = run.workdays(requested, b.stamp.date(), b.holidays)
                wait = (
                    f"{days}영업일 대기"
                    if days
                    else ("오늘 요청" if requested == b.stamp.date() else "1영업일 미만")
                )
            flags = []
            if dependents[n] and ticket["state"] != "done":
                flags.append("후속 업무 대기")
            priority = run.review_priority(pr, flags)
            if high:
                flags.append("높은 위험도")
            flags.extend([wait, "검사 " + inputs.CHECKS.get(pr["checks"], "미확인")])
            number = pr["number"]
            queue.append(
                (
                    priority,
                    not high,
                    requested or date.max,
                    number,
                    entry(
                        f"PR #{number}",
                        f"{title(ticket)} · 티켓 {n}",
                        " · ".join(flags),
                        f'data-review="{number}"',
                    ),
                )
            )
    return (
        [item[-1] for item in sorted(decisions)],
        [item[-1] for item in sorted(queue)],
        [item[3] for item in sorted(queue) if not item[1]],
    )


def sprint_progress(b, rows, goal):
    if b.active_sprint is None:
        return "스프린트 미설정", '<p class="info">목표 미확인</p>'
    members = {n: t for n, t in b.tickets.items() if t["sprint"] == b.active_sprint}
    done = {n for n, t in members.items() if t["state"] == "done"}
    total = len(members)
    label = f"스프린트 {b.active_sprint}"
    if not total:
        return label, '<p class="info">등록 업무 없음 · 목표 미확인</p>'
    percent = round(100 * len(done) / total)
    ops = sum(t["operations"] is True for t in members.values())
    html = (
        f'<div class="goal"><strong>{len(done)} / {total}</strong> 완료 <b>{percent}%</b></div>'
        f'<div class="meter"><i style="width:{percent}%"></i></div>'
        f'<div class="desc">티켓 수 기준 · 운영과 중복 {ops}건 포함</div>'
    )
    if goal is None:
        return (
            label,
            html + '<p class="goal-note">목표 미확인 · 목표 업무가 지정되지 않았습니다.</p>',
        )
    inputs.require(isinstance(goal, dict), "스프린트 목표 형식 오류")
    ids = goal.get("tickets")
    inputs.require(
        isinstance(ids, list)
        and ids
        and all(inputs.valid_id(x) and x in members for x in ids)
        and len(ids) == len(set(ids)),
        "목표 티켓 확인 필요",
    )
    name = inputs.known(goal.get("kind"), GOALS, "목표")
    end = inputs.parse_due(goal.get("end"))
    inputs.require(name and end, "목표와 종료일 확인 필요")
    label += f" · {end.month}월 {end.day}일 종료"
    pending = set(ids) - done
    flags = []
    if pending and end <= b.stamp.date():
        flags.append("종료일 도래")
    for n in sorted(ids):
        if n in rows:
            flags.extend(
                f"#{n} {STATUS[s][0]}"
                for s in ("incident", "blocked", "late", "mismatch")
                if s in rows[n][2].signals
            )
            if "unknown_dependency" in rows[n][2].signals:
                flags.append(f"#{n} 선행 관계 미확인")
    if flags:
        risk = '<span class="badge orange">달성 주의</span> ' + ", ".join(flags)
    elif not pending:
        risk = "목표 업무 완료"
    else:
        risk = f"목표 업무 {len(pending)}건 남음 · 확인된 차단·지연 없음"
    return (
        label,
        html
        + f'<div class="goal-note"><b>목표 · {GOALS[name]}</b><div class="desc">{risk}</div></div>',
    )


def meetings_today(b, meetings):
    if meetings is None:
        return '<p class="info">일정 미확인 · Jira 회의 자료가 없습니다.</p>'
    inputs.require(isinstance(meetings, list), "회의 목록 오류")
    agenda = []
    for meeting in meetings:
        inputs.require(isinstance(meeting, dict), "회의 항목 오류")
        kind = inputs.known(meeting.get("kind"), AGENDA, "회의")
        n = meeting.get("ticket")
        inputs.require(kind and inputs.valid_id(n) and n in b.tickets, "회의 연결 확인 필요")
        at = datetime.fromisoformat(meeting["at"])
        inputs.require(at.utcoffset() == inputs.KST.utcoffset(None), "회의 시각 오류")
        if at.date() != b.stamp.date():
            continue
        name, prep = AGENDA[kind]
        when = f"{at:%H:%M}"
        if at < b.stamp:
            when += " · 시각 경과"
        agenda.append((at, n, entry(when, name, f"티켓 {n} · {prep}")))
    return fold([item[-1] for item in sorted(set(agenda))], "오늘 Jira에 등록된 회의 없음")


def changes(data, b, rows):
    previous = data.get("previous")
    try:
        old = inputs.from_fixture(previous)
        inputs.require(
            b.stamp - old.stamp == timedelta(days=1)
            and data["jira"]["team"] == previous["jira"]["team"],
            "비교 범위 불일치",
        )
    except (inputs.Incomplete, TypeError, ValueError, KeyError):
        return (
            "비교 보류",
            '<p class="info">전날 자료 미확인 · 같은 팀과 전날 같은 시각의 두 출처가 필요합니다.</p>',
        )

    def signal_set(snapshot):
        return {n: row.signals for n, (_, _, row) in snapshot.items()}

    old_rows, _, _ = run.analyze(old, include_completed=True)
    prior, now = signal_set(old_rows), signal_set(rows)
    jira, github = [], []
    for n in sorted(rows):
        ticket = b.tickets[n]
        was = old.tickets.get(n) if n in prior else None
        if was is None:
            jira.append(f"티켓 {n} 비교 범위에 추가")
            continue
        if was["state"] != ticket["state"]:
            jira.append(f"티켓 {n} " + inputs.TICKET_STATES[ticket["state"]])
        if n in prior and n in now:
            for key, on, off in (
                ("blocked", "차단 발생", "차단 해소"),
                ("decision", "결정 대기", "결정 대기 해제"),
                ("incident", "긴급 장애", "긴급 표시 해제"),
            ):
                if key == "blocked" and "unknown_dependency" in now[n] and key not in now[n]:
                    if key in prior[n]:
                        jira.append(f"티켓 {n} 선행 관계 미확인")
                    continue
                if (key in prior[n]) != (key in now[n]):
                    jira.append(f"티켓 {n} " + (on if key in now[n] else off))
    lost = len(prior.keys() - now.keys())
    if lost:
        jira.append(f"비교 범위에서 빠진 티켓 {lost}건")

    def pulls(snapshot, visible=None):
        return {
            p["number"]: p
            for n, prs in snapshot.linked.items()
            if visible is None or n in visible
            for p in prs
        }

    def mine(pr):
        return pr.get("state") == "open" and pr.get("review") == "mine"

    # A change in sprint membership is not itself a change in review assignment.
    previous_prs = pulls(old)
    current = pulls(b, now)
    for n, p in sorted(current.items()):
        before = previous_prs.get(n, {})
        delta = []
        if mine(p) != mine(before):
            delta.append("리뷰 요청" if mine(p) else "리뷰 대기 해제")
        if p["state"] != before.get("state"):
            delta.append(inputs.PR_STATES[p["state"]])
        if before and p["checks"] != before["checks"]:
            delta.append("검사 " + inputs.CHECKS.get(p["checks"], "미확인"))
        if delta:
            github.append(f"PR #{n} " + " · ".join(delta))
    lost = len(pulls(old, prior).keys() - current.keys())
    if lost:
        github.append(f"비교 범위에서 빠진 PR {lost}건")

    def column(name, lines):
        return (
            f"<div><h3>{name}</h3>"
            + fold([f'<p class="desc">{line}</p>' for line in lines], "비교 항목 변화 없음")
            + "</div>"
        )

    return f"{old.stamp:%m.%d %H:%M} 대비 · 상태와 요청", '<div class="agenda">' + column(
        "Jira", jira
    ) + column("GitHub", github) + "</div>"


def task_row(b, n, group, active, row):
    ticket = b.tickets[n]
    badge, color = status(ticket, row)
    pr_lines = []
    for p in b.linked.get(n, []):
        pid = p["number"]
        text = inputs.PR_STATES[p["state"]] + " · 검사 " + inputs.CHECKS.get(p["checks"], "미확인")
        pr_lines.append(
            f'<span data-pull="{pid}"><strong>PR #{pid}</strong> <small>{text}</small></span>'
        )
    related = "".join(pr_lines) or "<small>—</small>"
    more = " / ".join(row.reviews) or "연결된 PR 없음"
    action = row.action[2] if row.action else "별도 우선 조치 없음"
    overlap = " · 스프린트 포함" if active and ticket["operations"] else ""
    return (
        f'<details class="{GROUP[group]}" data-ticket="{n}"><summary class="grid">'
        f'<span class="title"><span class="ticket">#{n}</span><b>{title(ticket)}</b></span>'
        f'<span class="state"><span class="badge {color}">{badge}</span></span>'
        f'<span class="evidence">{escape(row.evidence)}</span><span class="linkpr">{related}</span>'
        f'{CHEVRON}</summary><dl class="detail"><div><dt>확인된 사실 · {group}{overlap}</dt>'
        f"<dd>{escape(more)}</dd></div><div><dt>확인할 일</dt><dd>{escape(action)}</dd></div></dl></details>"
    )


def render(data, briefing=None):
    b = briefing or inputs.from_fixture(data)
    rows, exclusions, dependents = run.analyze(b, include_completed=True)
    signals = Counter(code for _, _, row in rows.values() for code in row.signals)
    groups = Counter(GROUP[group] for group, _, _ in rows.values())
    lead, other = focus(b, rows, dependents)
    decisions, reviews, high = approvals(b, rows, dependents)
    metrics = [
        ("결정 대기", len(decisions), "accent"),
        ("차단", signals["blocked"], "attn"),
        ("기한 초과", signals["late"], "attn"),
        ("내 리뷰", len(reviews), "accent"),
        ("정체 후보", signals["stale"], ""),
        ("불일치 후보", signals["mismatch"], ""),
    ]
    notices = []
    if signals["incident"]:
        notices.append(f"긴급 장애 {signals['incident']}건")
    if high:
        examples = ", ".join(f"PR #{n}" for n in high[:3])
        notices.append(
            f"내 리뷰 중 높은 위험도 {len(high)}건　{examples}"
            + (f" 외 {len(high) - 3}건" if len(high) > 3 else "")
        )
    if len(decisions) > 3:
        notices.append(f"결정 대기 총 {len(decisions)}건")
    sprint_title, progress = sprint_progress(b, rows, data["jira"].get("goal"))
    comparison, changes_html = changes(data, b, rows)
    unknown = groups["unknown"]
    stamp = b.stamp
    weekday = "월화수목금토일"[stamp.weekday()]
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        stamp=f'<time datetime="{stamp.isoformat()}">{stamp.year}년 {stamp.month}월 {stamp.day}일 {weekday}요일</time><span class="clock">{stamp:%H:%M} KST</span>',
        lead=lead,
        other=other,
        alert='<p class="alertline">' + " · ".join(notices) + "</p>" if notices else "",
        metrics="".join(
            f'<div class="metric {color if x else ""}">{label}<b>{x}</b></div>'
            for label, x, color in metrics
        ),
        decision_count=len(decisions),
        decisions=fold(decisions, "결정 대기 없음"),
        review_count=len(reviews),
        reviews=fold(reviews, "요청받은 열린 PR 없음"),
        sprint_title=sprint_title,
        progress=progress,
        meetings=meetings_today(b, data["jira"].get("meetings")),
        comparison=comparison,
        changes=changes_html,
        total=len(rows),
        sprint_count=groups["sprint"],
        ops_count=groups["ops"],
        unknown_input='<input class="sr" name="group" type="radio" id="unknown">'
        if unknown
        else "",
        unknown_tab=f'<label for="unknown">미분류 <b>{unknown}</b></label>' if unknown else "",
        rows="\n".join(task_row(b, n, *item) for n, item in rows.items())
        or '<p class="empty">진행 중인 업무 없음</p>',
        excluded="".join(
            f'<p class="footerNote">{group} · {escape(", ".join(lines))}</p>'
            for group, lines in exclusions.items()
        ),
        totals=f"Jira {b.jira_total}건 · GitHub PR {b.github_total}건 · 팀 조건 일치 {len(b.tickets)}건",
    )


def publish(path, html):
    if path.parent.is_symlink() or path.is_symlink():
        raise inputs.Incomplete("출력 경로 확인 필요")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staged = Path(tmp.name)
        try:
            tmp.write(html.encode("utf-8"))
            tmp.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


class PublicationError(Exception):
    """Keep local output failures separate from invalid input."""


def main(sample=FIXTURE, output=OUTPUT):
    def build(data):
        b = inputs.from_fixture(data)
        html = render(data, b)
        text = run.render_briefing(b)
        try:
            uri = output.resolve().as_uri()
            publish(output, html)
        except (OSError, RuntimeError, inputs.Incomplete) as exc:
            raise PublicationError from exc
        return text + f"\n\nHTML · {uri}"

    try:
        result = run.execute(sample, inputs.read_data, build)
    except PublicationError:
        print(
            "HTML 저장 실패 · 출력 경로와 쓰기 권한을 확인하세요. 이전 결과를 사용하지 마세요.",
            file=sys.stderr,
        )
        return 2
    if result == 2:
        try:
            publish(
                output,
                """<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>브리핑 중단</title>
<style>body{background:#f4f6f3;color:#142f39;font:1rem/1.65 sans-serif;padding:8vh 4%}
main{margin:auto;max-width:36rem;background:white;padding:2rem;border-top:4px solid #ac4238}
h1{font-size:1.7rem;color:#973830}</style></head><body><main>가상 자료 · 읽기 전용
<h1>브리핑 중단</h1><p>정상 브리핑을 만들지 못했습니다. 두 출처의 조회 상태와 입력 자료를 확인하세요.</p>
<p>표시할 수치와 우선순위가 없습니다. 자세한 원인은 실행 결과에서 확인하세요.</p></main></body></html>""",
            )
        except (OSError, inputs.Incomplete):
            print("HTML 갱신 실패 · 이전 결과를 사용하지 마세요.", file=sys.stderr)
    return result


if __name__ == "__main__":
    sys.exit(main())
