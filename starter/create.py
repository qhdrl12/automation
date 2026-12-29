"""Create one project skill without replacing a previous installation."""

import argparse
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = (
    "SKILL.md.in",
    ".gitignore",
    "references/usage.md",
    "scripts/prepare.py",
    "assets/examples/demo.json",
    "tests/test_skill.py",
)


def main():
    parser = argparse.ArgumentParser(description="업무용 스킬 템플릿 복사")
    parser.add_argument("name")
    args = parser.parse_args()
    name = args.name
    if len(name) > 64 or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
        parser.error("이름은 영문 소문자와 숫자를 하이픈 하나로 연결한 1~64자여야 합니다.")
    claude = HERE.parent / ".claude"
    skills = claude / "skills"
    if claude.is_symlink() or skills.is_symlink() or not skills.is_dir():
        parser.error("패키지의 .claude/skills 폴더를 확인하세요.")
    template = HERE / "skill-template"
    contents = {}
    for rel in FILES:
        src = template / rel
        if not src.is_file() or src.resolve() != src:
            parser.error("템플릿이 없거나 파일 경로가 변경됐습니다.")
        contents[rel.removesuffix(".in")] = src.read_text(encoding="utf-8").replace(
            "__SKILL_NAME__", name
        )
    dest = skills / name
    try:
        dest.mkdir(mode=0o700)
    except FileExistsError:
        parser.error("기존 스킬은 변경하지 않습니다.")
    # Publish the entry point last so a partial copy cannot be invoked.
    for rel in sorted(contents, key=lambda path: path == "SKILL.md"):
        target = dest / rel
        target.parent.mkdir(exist_ok=True, parents=True)
        with target.open("x", encoding="utf-8") as handle:
            handle.write(contents[rel])
    print(f"생성 완료 · .claude/skills/{name}")
    print("가상 예시 전용입니다. 실제 배포 전 업무 설명, 입력과 검증 사례를 바꾸세요.")


if __name__ == "__main__":
    main()
