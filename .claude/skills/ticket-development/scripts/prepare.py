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
    fields = {"background": "배경", "scope": "범위", "exclusions": "제외 범위"}
    missing = []
    facts = [key(d["id"])]
    for k, label in fields.items():
        if d.get(k) in (None, ""):
            missing.append(label)
        else:
            facts.append(label + " · " + text(d[k]))
    risk_labels = {"low": "낮음", "medium": "중간", "high": "높음"}
    if "risk" not in d:
        missing.append("위험도")
    else:
        require(d["risk"] in risk_labels)
        facts.append("위험도 · " + risk_labels[d["risk"]])

    def table(k):
        return {x["id"]: text(x["note"]) for x in records(d.get(k, []))}

    cases = table("acceptance")
    checks = table("verification")
    if not cases:
        missing.append("완료 조건")
    if not checks:
        missing.append("검증 방법")
    for ident, note in cases.items():
        if ident not in checks:
            missing.append("검증 누락 " + ident)
        else:
            facts.append(f"{ident} · {note} → {checks[ident]}")
    for ident in checks:
        if ident not in cases:
            missing.append("완료 조건 누락 " + ident)
    if missing:
        return facts[0] + " · 보완 필요 · 착수 보류\n" + ", ".join(missing)
    return "\n".join(
        [
            "고위험 · 사람 판단 필요" if d["risk"] == "high" else "기본 항목 충족 · 초안 검토 필요",
            *facts,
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
