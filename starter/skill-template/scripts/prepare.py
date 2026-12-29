"""Small offline example. Replace the schema and rule when adding a real skill."""

import json
import re
import sys
from pathlib import Path

SAMPLE = Path(__file__).resolve().parents[1] / "assets/examples/demo.json"


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def pending(data):
    if data["complete"] is not True or not isinstance(data["items"], list):
        raise ValueError
    seen: dict[str, str] = {}
    for item in data["items"]:
        key, state = item["id"], item["state"]
        if not re.fullmatch(r"[A-Z][A-Z0-9]{0,15}-[0-9]{1,8}", key) or state not in (
            "waiting",
            "done",
        ):
            raise ValueError
        if seen.setdefault(key, state) != state:
            raise ValueError
    return sorted(k for k, v in seen.items() if v == "waiting")


def main():
    try:
        if sys.argv[1:] != ["--demo"]:
            raise ValueError
        rows = pending(json.loads(SAMPLE.read_text(encoding="utf-8"), object_pairs_hook=unique))
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print("실행 중단 · 가상 입력과 실행 인자를 확인하세요.", file=sys.stderr)
        return 2
    print(f"가상 예시 · 대기 {len(rows)}건 · 외부 반영 없음")
    for key in rows:
        print(key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
