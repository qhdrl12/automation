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
        self.d = json.loads((ROOT / "assets/examples/demo.json").read_text())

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
                [sys.executable, "-IB", str(target), mode],
                cwd=home.parent,
                capture_output=True,
                text=True,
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
            [sys.executable, "-IB", str(SCRIPT), "--demo"], cwd=ROOT.parent, text=True
        )
        self.assertIn("가상 예시", text)
        for word in ["DEMO-42", "병합", "DEMO-43", "3영업일"]:
            self.assertIn(word, text)

    def test_repeatable_local_read(self):
        d = self.d
        self.assertEqual(self.invoke(d), self.invoke(d))

    def test_no_fallback(self):
        self.invoke(fail=True)
        self.invoke(self.d, mode="HIDDEN", fail=True)

    def test_invalid_values(self):
        d = self.d
        d["tickets"][0]["changed"] = "2026-07-01"
        self.invoke(d, fail=True)

    def test_incomplete_or_duplicated_json(self):
        self.d["complete"] = 1
        self.invoke(self.d, fail=True)
        self.invoke(raw='{"complete":true,"complete":true}', fail=True)

    def test_duplicate_record_and_conflict(self):
        lst = self.d["tickets"]
        original = self.invoke(self.d)
        lst.append(lst[0].copy())
        self.assertEqual(self.invoke(self.d), original)
        lst[-1]["note"] = "HIDDEN"
        self.invoke(self.d, fail=True)

    def test_hide_unused_fields(self):
        self.d["raw"] = "HIDDEN"
        self.d["tickets"][0]["comments"] = "HIDDEN"
        self.assertNotIn("HIDDEN", self.invoke(self.d))

    def test_same_day_and_holiday(self):
        d = self.d
        d["holidays"] = ["2026-06-11"]
        d["tickets"][0]["due"] = d["as_of"]
        result = self.invoke(d)
        self.assertNotIn("기한 초과", result)
        self.assertNotIn("정체 후보", result)
        self.assertIn("병합", result)

    def test_merge_evidence_on_planned_ticket(self):
        d = self.d
        d["tickets"][0].update(state="planned", due=None, acceptance=["조건"])
        out = self.invoke(d)
        self.assertIn("PR #18 merged", out)
        self.assertIn("병합 후", out)

    def test_credential_shaped_id_is_refused(self):
        for prefix in ("ghp" + "_", "github" + "_pat_"):
            with self.subTest(prefix=prefix):
                self.d["tickets"][0]["id"] = prefix + "HIDDEN" * 4
                self.invoke(self.d, fail=True)
