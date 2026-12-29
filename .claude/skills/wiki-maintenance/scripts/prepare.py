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
    facts = []
    observations: dict[tuple[str, str], set[str]] = {}
    for t in records(d["facts"]):
        page = key(t["page"])
        before = text(t["documented"])
        after = text(t["observed"])
        require(type(t["approved"]) is bool)
        proof = key(t["evidence"]) if t["evidence"] is not None else None
        observations.setdefault((page, before), set()).add(after)
        facts.append((t["id"], page, before, after, proof, t["approved"]))

    lines = []
    for fact_id, page, before, after, proof, approved in facts:
        conflict = len(observations[page, before]) > 1
        if conflict:
            status = "보류"
        elif before == after:
            status = "일치"
        elif not proof or not approved:
            status = "보류"
        else:
            status = "수정 후보"
        reason = " · 같은 페이지의 동일 문구에 관찰 충돌" if conflict else ""
        lines.append(f"{status} · {fact_id} · {page} · 근거 {proof or '미확인'}{reason}")
        if status != "일치":
            lines.append(f"문서 {before} / 관찰 {after}")
    return "\n".join(lines) or "비교 대상 없음"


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
