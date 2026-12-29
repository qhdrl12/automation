import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "prepare.py"


class Skill(unittest.TestCase):
    def setUp(self):
        self.d = json.loads((ROOT / "assets/examples/demo.json").read_text(encoding="utf-8"))

    def invoke(self, data=None, *, raw=None, mode="--local", fail=False):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            target = home / "scripts/prepare.py"
            target.parent.mkdir()
            target.write_bytes(SCRIPT.read_bytes())
            path = home / ".local/input.json"
            if data is not None or raw is not None:
                path.parent.mkdir()
                path.write_text(raw if raw is not None else json.dumps(data), encoding="utf-8")
            before = set(home.rglob("*"))
            output = subprocess.run(
                [sys.executable, "-IB", "-X", "utf8", str(target), mode],
                cwd=home.parent,
                capture_output=True,
                encoding="utf-8",
                timeout=6,
            )
            self.assertEqual(set(home.rglob("*")), before)
            if fail:
                self.assertEqual(output.returncode, 2)
                self.assertEqual(output.stdout, "")
                self.assertNotIn("HIDDEN", output.stderr)
                self.assertNotIn("Traceback", output.stderr)
            else:
                self.assertEqual(output.returncode, 0, output.stderr)
                self.assertIn("로컬 입력", output.stdout)
            return output.stdout

    def test_demo(self):
        text = subprocess.check_output(
            [sys.executable, "-IB", "-X", "utf8", str(SCRIPT), "--demo"],
            cwd=ROOT.parent,
            encoding="utf-8",
        )
        self.assertIn("가상 예시", text)
        for word in ["계획 가능 60시간", "선정 52시간", "8시간", "EXT-3"]:
            self.assertIn(word, text)

    def test_repeatable_local_read(self):
        d = self.d
        self.assertEqual(self.invoke(d), self.invoke(d))

    def test_no_fallback(self):
        self.invoke(fail=True)
        self.invoke(self.d, mode="HIDDEN", fail=True)

    def test_invalid_values(self):
        d = self.d
        d["items"][0]["hours"] = True
        self.invoke(d, fail=True)

    def test_incomplete_or_duplicated_json(self):
        self.d["complete"] = 1
        self.invoke(self.d, fail=True)
        self.invoke(raw='{"complete":true,"complete":true}', fail=True)

    def test_duplicate_record_and_conflict(self):
        lst = self.d["items"]
        original = self.invoke(self.d)
        lst.append(lst[0].copy())
        self.assertEqual(self.invoke(self.d), original)
        lst[-1]["note"] = "HIDDEN"
        self.invoke(self.d, fail=True)

    def test_hide_unused_fields(self):
        self.d["raw"] = "HIDDEN"
        self.d["items"][0]["comments"] = "HIDDEN"
        self.assertNotIn("HIDDEN", self.invoke(self.d))

    def test_ops_exceed_capacity_and_cycle(self):
        self.d["capacity"] = 10
        self.assertIn("계획 가능 0시간", self.invoke(self.d))
        self.d["capacity"] = 90
        self.d["items"][1]["depends_on"] = ["DEMO-43"]
        self.assertIn("선행 대기", self.invoke(self.d))

    def test_selection_shows_dependency(self):
        d = self.d
        a = self.invoke(d)
        self.assertIn("DEMO-42(이번 계획)", a)
        d["items"][2]["depends_on"] = []
        self.assertNotEqual(a, self.invoke(d))

    def test_credential_shaped_id_is_refused(self):
        for prefix in ("ghp" + "_", "github" + "_pat_"):
            with self.subTest(prefix=prefix):
                self.d["items"][0]["id"] = prefix + "HIDDEN" * 4
                self.invoke(self.d, fail=True)

    def test_ops_dependency_uses_final_plan(self):
        self.d["items"][0]["depends_on"] = ["DEMO-42"]
        out = self.invoke(self.d)
        operation = next(line for line in out.splitlines() if line.startswith("운영 ·"))
        self.assertIn("DEMO-42(이번 계획)", operation)
        self.assertNotIn("선행 대기", operation)

    def test_cycle_excludes_downstream_and_unrelated_work(self):
        ops, a, b, c, free = self.d["items"]
        a["depends_on"] = [b["id"]]
        c["depends_on"] = [a["id"], b["id"]]
        free["depends_on"] = []
        out = self.invoke(self.d)
        self.assertIn("순환 2건 · 52시간 · DEMO-42, DEMO-43", out)
        self.assertIn("순환 여파 1건 · 16시간 · DEMO-44", out)
        self.assertIn("선정 · DEMO-45", out)
        self.assertIn("선행 대기", out)
        self.assertIn("추천", out)
        self.assertIn("대안", out)
        self.d["items"].reverse()
        self.assertEqual(out, self.invoke(self.d))

    def test_cycle_includes_operations_without_double_counting(self):
        ops, a, b, c, last = self.d["items"]
        ops["depends_on"] = [b["id"]]
        a["depends_on"] = [ops["id"]]
        c["depends_on"] = [a["id"]]
        last["depends_on"] = [c["id"]]
        out = self.invoke(self.d)
        self.assertIn("순환 3건 · 64시간", out)
        self.assertIn("순환 여파 2건 · 22시간", out)
        self.assertIn("계획 가능 60시간 · 선정 0시간", out)

    def test_two_cycles_and_one_shared_descendant(self):
        a, b, c, d, e = self.d["items"]
        for x, y in ((a, b), (b, a), (c, d), (d, c)):
            x["depends_on"] = [y["id"]]
        e["depends_on"] = [b["id"], c["id"]]
        out = self.invoke(self.d)
        self.assertEqual(out.count("순환 2건"), 2)
        self.assertIn("순환 여파 1건 · 6시간 · DEMO-45", out)

    def test_external_blocker_and_duplicates_are_not_a_cycle(self):
        a, b = self.d["items"][1:3]
        a["depends_on"] = ["EXT-3", "EXT-3"]
        out = self.invoke(self.d)
        self.assertNotIn("순환", out)
        self.assertIn("병목 EXT-3 · 후속 3건 · 58시간", out)
        self.d["resolved"] = ["EXT-3"]
        self.assertNotIn("병목 EXT-3", self.invoke(self.d))

    def test_jira_dependencies_and_dates(self):
        self.d["as_of"] = "2026-06-15"
        a, b = self.d["items"][1:3]
        b["blocked_by"] = b.pop("depends_on")
        a["due"], b["due"] = "2026-06-14", "2026-06-15"
        out = self.invoke(self.d)
        self.assertIn("기한 초과 · DEMO-42", out)
        self.assertIn("오늘 기한 · DEMO-43", out)
        self.assertIn("DEMO-42(이번 계획)", out)
        b["depends_on"] = ["OTHER-1"]
        self.invoke(self.d, fail=True)

    def test_unexplained_block_and_completed_work_not_selected(self):
        a = self.d["items"][1]
        a.update(state="blocked", blocked_by=[])
        out = self.invoke(self.d)
        self.assertIn("차단 원인 미확인", out)
        self.assertNotIn("선정 · DEMO-42", out)
        a.update(state="done")
        self.invoke(self.d, fail=True)

    def test_reject_unanchored_or_bad_dates(self):
        self.d["items"][1]["due"] = "2026-06-15"
        self.invoke(self.d, fail=True)
        self.d["as_of"] = "2026-06-15"
        self.d["items"][1]["due"] = "2026-W25-1"
        self.invoke(self.d, fail=True)

    def test_capacity_shortfall_is_not_additional_available_time(self):
        out = self.invoke(self.d)
        self.assertIn("DEMO-44", out)
        self.assertIn("8시간 부족", out)
        self.assertIn("잔여 8시간", out)

    def test_cycle_summary_and_snapshot_time_are_unambiguous(self):
        self.d["as_of"] = "2026-06-15"
        self.d["items"][1].update(due=self.d["as_of"], depends_on=["DEMO-43"])
        self.d["items"][3]["depends_on"] = ["DEMO-43"]
        self.d["items"].pop()
        out = self.invoke(self.d)
        self.assertIn("판단 기준일 2026-06-15", out)
        self.assertIn("순환 관련 전체 3건 · 68시간", out)
        self.assertNotIn("독립 업무를 먼저 진행", out)
