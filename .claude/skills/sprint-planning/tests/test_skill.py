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
