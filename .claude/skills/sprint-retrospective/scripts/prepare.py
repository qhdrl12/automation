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
    items = records(d["items"])
    reasons = {
        "dependency": "외부 의존성",
        "review": "리뷰 대기",
        "scope": "범위 변경",
        "incident": "장애 대응",
    }
    for t in items:
        require(
            t["cohort"] in ("committed", "added") and t["outcome"] in ("done", "carried", "removed")
        )
        require(type(t["operations"]) is bool and (t["blocker"] is None or t["blocker"] in reasons))
    first = [x for x in items if x["cohort"] == "committed"]
    total = len(first)
    done = sum(t["outcome"] == "done" for t in first)
    rate = f"{done}/{total} ({done / total:.0%})" if total else "산정 불가"
    rows = [
        f"최초 약속 완료 {rate} · 중도 추가 {len(items) - total}건 · 운영 포함 {sum(x['operations'] for x in items)}건"
    ]
    for label, keys in (
        ("최초 약속", [t["id"] for t in first]),
        ("추가 업무", [t["id"] for t in items if t["cohort"] == "added"]),
        ("운영 업무", [t["id"] for t in items if t["operations"]]),
    ):
        rows.append(label + " · " + (", ".join(keys) or "없음"))
    for state, name in (("done", "전체 완료"), ("carried", "이월"), ("removed", "제외")):
        keys = [x["id"] for x in items if x["outcome"] == state]
        rows.append(f"{name} {len(keys)}건 " + ", ".join(keys))
    for k, label in reasons.items():
        keys = [t["id"] for t in items if t["blocker"] == k]
        if keys:
            rows.append(f"{label} {len(keys)}건 · " + ", ".join(keys))
    return "\n".join(rows)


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
