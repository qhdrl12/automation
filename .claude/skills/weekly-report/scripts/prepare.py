"""Prepare local, redacted evidence for this skill. No remote access or writes."""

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


def prepare(d):
    start, end = map(date.fromisoformat, [d["start"], d["end"]])
    require(0 <= (end - start).days < 7)
    labels = {
        "done": "완료",
        "merged": "병합",
        "operations": "운영",
        "risk": "위험",
        "decision": "결정",
        "next": "다음 계획",
    }
    groups: dict[str, list[str]] = {k: [] for k in labels}
    completed, merged = set(), set()
    for e in records(d["events"]):
        stamp = date.fromisoformat(e["date"])
        kind = e["kind"]
        require(kind in labels)
        ref, note = key(e["ref"]), text(e["note"])
        if start <= stamp <= end:
            if kind == "done":
                completed.add(ref)
            elif kind == "merged":
                merged.add(ref)
            groups[kind].append(f"{stamp} · {ref} [{e['id']}] {note}")
    lines = [f"{start} ~ {end} · 기간 내 사건 {sum(map(len, groups.values()))}건"]
    lines.append(
        f"완료 업무 {len(completed)}건 · 병합만 확인 {len(merged - completed)}건 (기간 내 업무 키 기준)"
    )
    for k, entries in groups.items():
        if entries:
            lines.extend([labels[k], *sorted(entries)])
    return "\n".join(lines)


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
