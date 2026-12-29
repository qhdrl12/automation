"""Prepare local, redacted evidence for this skill. No remote access or writes."""

import json
import re
import sys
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


def prepare(d):
    cap, reserve = d["capacity"], d["reserve"]
    require(all(type(x) is int and x >= 0 for x in [cap, reserve]))
    require(isinstance(d["resolved"], list))
    resolved = {key(x) for x in d["resolved"]}
    ready = resolved.copy()
    items = records(d["items"])
    for t in items:
        require(all(type(t[k]) is int and t[k] > 0 for k in ("priority", "hours")))
        require(type(t["operations"]) is bool and isinstance(t["depends_on"], list))
        require(t["id"] not in ready and t["id"] not in t["depends_on"])
        for ref in t["depends_on"]:
            key(ref)
        text(t["title"])
    items.sort(key=lambda t: (t["priority"], t["id"]))
    ops = [x for x in items if x["operations"]]
    held = max(reserve, sum(x["hours"] for x in ops))
    free = max(0, cap - held)
    left = free

    def label(t):
        refs = []
        for k in sorted(set(t["depends_on"])):
            reason = "완료" if k in resolved else ("이번 계획" if k in ready else "대기")
            refs.append(f"{k}({reason})")
        return f"{t['id']} {t['title']} · {t['hours']}시간 · 순위 {t['priority']} · 선행 " + (
            ", ".join(refs) or "없음"
        )

    def pending(t):
        return sorted(set(t["depends_on"]) - ready)

    selected = []
    remaining = [x for x in items if not x["operations"]]
    while remaining:
        best = next((x for x in remaining if not pending(x) and x["hours"] <= left), None)
        if not best:
            break
        selected.append(best)
        ready.add(best["id"])
        remaining.remove(best)
        left -= best["hours"]
    rows = []
    if held > cap:
        rows.append(f"운영 용량 초과 {held - cap}시간 · 리드 조정 필요")
    for t in ops:
        wait = pending(t)
        rows.append("운영 · " + label(t) + (" / 선행 대기 " + ", ".join(wait) if wait else ""))
    rows.extend("선정 · " + label(t) for t in selected)
    for t in remaining:
        wait = pending(t)
        rows.append(
            "보류 · " + label(t) + " / " + ("선행 대기 " + ", ".join(wait) if wait else "용량 부족")
        )
    return "\n".join(
        [
            f"운영 최소 {reserve}시간 · 현재 운영 합계 {sum(t['hours'] for t in ops)}시간",
            f"가용 {cap}시간 · 운영 확보 {held}시간 · 계획 가능 {free}시간 · 선정 {free - left}시간 · 잔여 {left}시간",
            *rows,
        ]
    )


def main():
    try:
        require(len(sys.argv) == 2 and sys.argv[1] in ("--demo", "--local"))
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
        body = prepare(data)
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
