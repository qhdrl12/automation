import subprocess
import sys
import unittest
from pathlib import Path

from scripts.prepare import pending


class SkillTests(unittest.TestCase):
    def test_demo(self):
        entry = Path(__file__).resolve().parents[1] / "scripts/prepare.py"
        output = subprocess.check_output([sys.executable, "-IB", str(entry), "--demo"], text=True)
        self.assertIn("대기 1건", output)
        self.assertIn("DEMO-1", output)
        self.assertNotIn("DEMO-2", output)

    def test_missing_is_not_zero(self):
        with self.assertRaises(ValueError):
            pending({"complete": False, "items": []})
        self.assertEqual(pending({"complete": True, "items": []}), [])

    def test_duplicated_item(self):
        item = {"id": "DEMO-1", "state": "waiting"}
        self.assertEqual(pending({"complete": True, "items": [item, item]}), ["DEMO-1"])
        with self.assertRaises(ValueError):
            pending({"complete": True, "items": [item, dict(item, state="done")]})
