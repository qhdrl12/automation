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
        for word in ["DEMO-61", "C1", "C2", "중간"]:
            self.assertIn(word, text)

    def test_repeatable_local_read(self):
        d = self.d
        self.assertEqual(self.invoke(d), self.invoke(d))

    def test_no_fallback(self):
        self.invoke(fail=True)
        self.invoke(self.d, mode="HIDDEN", fail=True)

    def test_invalid_values(self):
        d = self.d
        d["acceptance"][0]["note"] = 42
        self.invoke(d, fail=True)

    def test_incomplete_or_duplicated_json(self):
        self.d["complete"] = 1
        self.invoke(self.d, fail=True)
        self.invoke(raw='{"complete":true,"complete":true}', fail=True)

    def test_duplicate_record_and_conflict(self):
        lst = self.d["acceptance"]
        original = self.invoke(self.d)
        lst.append(lst[0].copy())
        self.assertEqual(self.invoke(self.d), original)
        lst[-1]["note"] = "HIDDEN"
        self.invoke(self.d, fail=True)

    def test_hide_unused_fields(self):
        self.d["raw"] = "HIDDEN"
        self.d["acceptance"][0]["comments"] = "HIDDEN"
        self.assertNotIn("HIDDEN", self.invoke(self.d))

    def test_mismatched_test_and_risk(self):
        d = self.d
        d["verification"].pop()
        self.assertIn("검증 누락", self.invoke(d))
        del d["risk"]
        self.assertIn("위험도", self.invoke(d))

    def test_credential_shaped_id_is_refused(self):
        for prefix in ("ghp" + "_", "github" + "_pat_"):
            with self.subTest(prefix=prefix):
                self.d["acceptance"][0]["id"] = prefix + "HIDDEN" * 4
                self.invoke(self.d, fail=True)

    def test_invalid_risk_does_not_produce_questions(self):
        invalid: tuple[object, ...] = ("urgent", "", None, False, 0, [], {})
        for risk in invalid:
            with self.subTest(risk=risk):
                self.d["risk"] = risk
                self.invoke(self.d, fail=True)

    def test_omitted_risk_requests_clarification(self):
        del self.d["risk"]
        out = self.invoke(self.d)
        self.assertIn("착수 보류", out)
        self.assertIn("위험도", out)
        self.assertNotIn("기본 항목 충족", out)
        self.d["risk"] = "high"
        self.assertIn("고위험 · 사람 판단 필요", self.invoke(self.d))
