"""One synthetic team's week. No company access, copied inputs, or skill-to-skill imports."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / ".claude/skills"


def week():
    # Monday briefing snapshot followed by a new blocker reported at stand-up.
    dashboard = json.loads(
        (SKILLS / "morning-briefing/assets/examples/dashboard.json").read_bytes()
    )
    today = dashboard["jira"]["as_of"][:10]
    refs = {row["id"]: row for row in dashboard["jira"]["tickets"]}
    pulls = dashboard["github"]["pull_requests"]
    tickets = []
    for number, title, hours, priority in (
        (42, "실습 안내서", 24, 1),
        (43, "실습 준비", 28, 2),
        (44, "목록 검증", 16, 3),
        (51, "운영 문의", 12, 1),
    ):
        t = refs[number]
        linked = [p for p in pulls if p["ticket"] == number]
        tickets.append(
            dict(
                id=f"DEMO-{number}",
                title=title,
                hours=hours,
                priority=priority,
                state=t["state"],
                operations=t["operations"],
                changed=max([t["changed"], *(p["changed"] for p in linked)]),
                blocked_by=[f"DEMO-{k}" for k in t.get("blocked_by", [])],
                due=today if number == 42 else "2026-06-18",
                acceptance=["동작 확인"],
                prs=[dict(number=p["number"], state=p["state"]) for p in linked],
            )
        )
    tickets[0].update(blocked_by=["DEMO-43"], state="blocked", changed=today)
    tickets[2].update(blocked_by=["DEMO-43"], changed=today)
    jira = dict(complete=True, as_of=today, holidays=[], tickets=tickets)
    plan = dict(complete=True, as_of=today, capacity=80, reserve=20, resolved=[], items=tickets)
    return jira, plan


class TeamWeek(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def run_skill(self, name, script, *args, data=None, fail=False):
        src = SKILLS / name
        folder = self.root / name
        if not folder.exists():
            for part in ("scripts", "assets"):
                shutil.copytree(
                    src / part, folder / part, ignore=shutil.ignore_patterns("__pycache__")
                )
        if data is not None:
            path = folder / ".local/input.json"
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-IB", "-X", "utf8", folder / "scripts" / script, *args],
            cwd=self.root,
            env=dict(PATH=os.devnull, HOME=str(self.root), TMPDIR=str(self.root)),
            capture_output=True,
            encoding="utf-8",
            timeout=12,
        )
        self.assertEqual(proc.returncode, 2 if fail else 0, proc.stderr)
        if fail:
            self.assertEqual(proc.stdout, "")
        return proc.stdout.strip()

    def local(self, name, data, *opts, fail=False):
        return self.run_skill(name, "prepare.py", "--local", *opts, data=data, fail=fail)

    def test_monday_briefing_then_blocker_and_change_of_plan(self):
        text = self.run_skill("morning-briefing", "briefing_html.py")
        self.assertIn("후속 업무가 있어 오늘 검토", text)
        self.assertIn("PR #18", text)
        jira, plan = week()
        self.assertIn("차단 · DEMO-43", self.local("jira-maintenance", jira))
        before = self.local("sprint-planning", plan)
        for item in (
            "순환 2건 · 52시간",
            "순환 여파 1건 · 16시간",
            "운영 확보 20시간",
            "선정 0시간",
        ):
            self.assertIn(item, before)
        # A human confirms that the guide can be written before the workshop.
        meeting = dict(
            complete=True,
            date=jira["as_of"],
            segments=[
                dict(
                    id="M1",
                    order=1,
                    note="DEMO-42 안내서에서 실습 준비 선행 조건을 해제하기로 합의",
                ),
                dict(
                    id="M2", order=2, note="운영 문의에 30시간이 필요하다는 추정. 일정 변경은 미정"
                ),
            ],
        )
        self.assertIn("DEMO-42", self.local("meeting-actions", meeting))
        plan["items"][0].update(blocked_by=[], state="active")
        after = self.local("sprint-planning", plan)
        self.assertNotIn("순환", after)
        self.assertIn("선정 52시간 · 잔여 8시간", after)
        plan["items"][3]["hours"] = 30
        stressed = self.local("sprint-planning", plan)
        self.assertIn("운영 확보 30시간 · 계획 가능 50시간 · 선정 24시간", stressed)
        self.assertIn("2시간 부족", stressed)

    def test_weekly_snapshot_replay_and_end_of_week(self):
        jira, _ = week()
        output = self.local("jira-maintenance", jira, "--weekly-events")
        events = json.loads(output)["events"]
        self.assertIn("DEMO-42", {e["ref"] for e in events})
        later = [
            dict(id="P18", date="2026-06-16", kind="merged", ref="DEMO-42", note="PR 18 병합"),
            dict(id="D42", date="2026-06-17", kind="done", ref="DEMO-42", note="인수 확인"),
        ]
        report = dict(complete=True, start=jira["as_of"], end="2026-06-19", events=events + later)
        first = self.local("weekly-report", report)
        self.assertIn("완료 업무 1건 · 병합만 확인 0건", first)
        self.assertIn("Jira 점검 당시", first)
        report["events"] += json.loads(output)["events"]
        self.assertEqual(first, self.local("weekly-report", report))
        report["events"][-1]["note"] = "충돌"
        self.local("weekly-report", report, fail=True)
        retro = dict(
            complete=True,
            items=[
                dict(
                    id="DEMO-42", operations=False, cohort="committed", outcome="done", blocker=None
                ),
                dict(
                    id="DEMO-43",
                    operations=False,
                    cohort="committed",
                    outcome="carried",
                    blocker="dependency",
                ),
                dict(
                    id="DEMO-51",
                    operations=True,
                    cohort="added",
                    outcome="done",
                    blocker="incident",
                ),
            ],
        )
        result = self.local("sprint-retrospective", retro)
        self.assertIn("1/2 (50%)", result)
        self.assertIn("이월 1건 DEMO-43", result)

    def test_deadline_rule_from_ticket_to_review_and_wiki(self):
        ticket = dict(
            complete=True,
            id="DEMO-61",
            background="기한 판정 오류",
            scope="지연 조건",
            exclusions="배포",
            risk="medium",
            acceptance=[dict(id="C1", note="당일에는 지연 아님")],
            verification=[dict(id="C1", note="당일과 다음 날 비교")],
        )
        self.assertIn("당일에는 지연 아님", self.local("ticket-development", ticket))
        directory = Path(self.run_skill("pr-automation", "pr_review.py", "demo"))
        self.assertTrue(directory.resolve().is_relative_to(self.root))
        packet = json.loads((directory / "manifest.json").read_bytes())
        self.assertTrue(packet["demo"])
        self.assertIn("today >= due", str(packet["files"]))
        # A review finding cannot approve a change to a document.
        wiki = dict(
            complete=True,
            facts=[
                dict(
                    id="F1",
                    page="GUIDE-2",
                    documented="기한 다음 날부터 지연",
                    observed="당일부터 지연 처리",
                    evidence=ticket["id"],
                    approved=False,
                )
            ],
        )
        self.assertIn("보류 · F1", self.local("wiki-maintenance", wiki))

    def test_partial_snapshot_must_not_feed_a_report(self):
        jira, _ = week()
        jira["complete"] = False
        self.local("jira-maintenance", jira, "--weekly-events", fail=True)


if __name__ == "__main__":
    unittest.main()
