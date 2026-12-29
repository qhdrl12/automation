"""Prepare local, redacted evidence for this skill. No remote access or writes."""

import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(ok):
    if not ok:
        raise ValueError


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def text(s):
    require(isinstance(s, str) and 0 < len(s) <= 500 and s.strip() and s.isprintable())
    require(
        not re.search(
            r"(?i)(?:gh[pousr]_|github_pat_|(?<![a-z0-9])sk-)[a-z0-9_-]{16,}"
            r"|(?:https?://|[\w.+-]+@[\w.-]+|bearer\s+|(?:password|secret|api[_-]?key|token)\s*[:=]|-----BEGIN )",
            s,
        )
    )
    return s.strip()


def key(s):
    require(isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", s))
    return text(s)


def records(rows, field="id"):
    require(isinstance(rows, list) and len(rows) <= 500)
    found: dict[str, dict] = {}
    for row in rows:
        ident = key(row[field])
        if ident in found:
            require(
                json.dumps(found[ident], sort_keys=True, allow_nan=False)
                == json.dumps(row, sort_keys=True, allow_nan=False)
            )
        else:
            found[ident] = row
    return list(found.values())


def calendar_day(value):
    parsed = date.fromisoformat(value)
    require(parsed.isoformat() == value)
    return parsed


def prepare(d, *, weekly=False):
    today = calendar_day(d["as_of"])
    days = d["holidays"]
    require(isinstance(days, list))
    off = {calendar_day(x) for x in days}
    issues = []
    events = []
    prs: dict[int, tuple[str, str]] = {}
    for t in records(d["tickets"]):
        k = t["id"]
        state = t["state"]
        require(state in ("active", "planned", "waiting", "blocked", "done"))
        changed = calendar_day(t["changed"]) if t["changed"] is not None else None
        deadline = calendar_day(t["due"]) if t["due"] is not None else None
        require(not changed or changed <= today)
        require(isinstance(t["acceptance"], list) and all(text(x) for x in t["acceptance"]))
        require(isinstance(t["blocked_by"], list) and k not in t["blocked_by"])
        refs = list(dict.fromkeys(key(x) for x in t["blocked_by"]))
        states = set()
        linked = {}
        require(isinstance(t["prs"], list))
        for p in t["prs"]:
            n = p["number"]
            require(
                type(n) is int and n > 0 and p["state"] in ("open", "draft", "merged", "closed")
            )
            require(prs.setdefault(n, (k, p["state"])) == (k, p["state"]))
            states.add(p["state"])
            linked[n] = p["state"]
        reasons = []
        pending = states.intersection({"open", "draft"})
        if state == "done":
            if pending:
                reasons.append("완료 후 열린 변경 확인")
        else:
            if refs or state == "blocked":
                reasons.append("차단 · " + (", ".join(refs) or "원인 미확인"))
            if "merged" in states and not pending:
                reasons.append("병합 후 잔여 조건 확인")
            if not t["acceptance"]:
                reasons.append("완료 조건 보완")
            if state == "active":
                if not changed:
                    reasons.append("변경 이력 미확인")
                else:
                    weeks, rest = divmod((today - changed).days, 7)
                    age = weeks * 5 + sum(
                        (changed.weekday() + i) % 7 < 5 for i in range(1, rest + 1)
                    )
                    age -= sum(changed < x <= today and x.weekday() < 5 for x in off)
                    if age >= 3:
                        reasons.append(f"정체 후보 {age}영업일")
        overdue = state != "done" and deadline is not None and deadline < today
        if state != "done" and deadline == today:
            reasons.append("오늘 기한")
        if reasons or overdue:
            if weekly:
                # A dated observation, never a new completion or an unresolved status.
                labels = [reason.split(" · ")[0] for reason in reasons]
                if overdue:
                    labels.append("기한 초과")
                digest = hashlib.sha256(k.encode()).hexdigest()[:24]
                events.append(
                    dict(
                        id=f"jira-{today}-{digest}",
                        ref=k,
                        date=str(today),
                        kind="risk",
                        note="Jira 점검 당시 " + ", ".join(labels),
                    )
                )
                continue
            label = "기한 초과" if overdue else "기한"
            reasons.append(f"{label} {deadline or '미확인'}")
            if t["acceptance"]:
                reasons.append(f"완료 조건 {len(t['acceptance'])}개")
            elif state == "done":
                reasons.append("완료 조건 미확인")
            if linked:
                reasons.append(", ".join(f"PR #{n} {linked[n]}" for n in sorted(linked)))
            issues.append(f"{k} [{state}] · " + " / ".join(reasons))
    if weekly:
        return json.dumps({"events": sorted(events, key=lambda e: e["ref"])}, ensure_ascii=False)
    return "\n".join([f"기준일 {today} · 확인 대상 {len(issues)}건", *issues])


def main():
    try:
        weekly = sys.argv[2:] == ["--weekly-events"]
        require((len(sys.argv) == 2 or weekly) and sys.argv[1] in ("--demo", "--local"))
        demo = sys.argv[1] == "--demo"
        path = ROOT / ("assets/examples/demo.json" if demo else ".local/input.json")
        require(
            not path.parent.is_symlink()
            and not path.is_symlink()
            and path.is_file()
            and path.stat().st_size <= 250000
        )
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
        require(data["complete"] is True)
        body = prepare(data, weekly=weekly)
        if not weekly:
            print(("가상 예시" if demo else "로컬 입력") + " · 초안 준비 · 외부 반영 없음")
        print(body)
        return 0
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        OSError,
        RecursionError,
    ):
        print(
            "준비 중단 · 실행 모드, 입력 경로, 데이터 형식·완전성과 민감 정보 여부를 확인하세요.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
