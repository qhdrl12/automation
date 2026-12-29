"""Run each skill's tests in a clean interpreter with its own scripts/ directory."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".claude/skills"
REVIEW = SKILLS / "pr-automation"


def run_tests(folder):
    print(f"\n== {folder.name} ==", flush=True)
    if not any((folder / "tests").glob("test_*.py")):
        raise SystemExit(f"Missing test files: {folder.name}")
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
        cwd=folder,
        check=True,
    )


def check_skill(source):
    for file in ("SKILL.md", "references/usage.md"):
        if not (source / file).is_file():
            raise SystemExit(f"Missing {source.name}/{file}")
    # Reproduce a one-folder install. Never use local inputs or saved output.
    with tempfile.TemporaryDirectory(prefix="skill check ") as directory:
        skill = Path(directory) / source.name
        shutil.copytree(
            source,
            skill,
            ignore=shutil.ignore_patterns(".local", ".review-local", ".env*", "__pycache__"),
        )
        run_tests(skill)
        if skill.name == "morning-briefing":
            env = {"LANG": "C.UTF-8", "PATH": os.devnull}
            for name in ("run", "briefing_html"):
                subprocess.run(
                    [sys.executable, "-IB", skill / "scripts" / (name + ".py")],
                    cwd=directory,
                    env=env,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("skills", "review", "all"), default="all", nargs="?")
    args = parser.parse_args()
    if args.group in ("all", "skills"):
        check_skill(SKILLS / "morning-briefing")
        for folder in sorted(SKILLS.iterdir()):
            if (
                folder.is_dir()
                and folder.name not in ("pr-automation", "morning-briefing")
                and not folder.name.startswith(".")
            ):
                check_skill(folder)
        run_tests(ROOT / "starter")
    if args.group in ("all", "review"):
        check_skill(REVIEW)
        run_tests(ROOT / "tools/evaluation")
    if args.group == "all":
        print("\n== team week ==", flush=True)
        subprocess.run([sys.executable, "-IB", ROOT / "tools/test_team_week.py"], check=True)


if __name__ == "__main__":
    main()
