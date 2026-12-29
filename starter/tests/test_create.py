import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CreateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="create skill ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.skills = self.root / ".claude/skills"
        self.skills.mkdir(parents=True)
        shutil.copytree(Path(__file__).resolve().parents[1], self.root / "starter")

    def create(self, name):
        return subprocess.run(
            [sys.executable, "-IB", self.root / "starter/create.py", name],
            cwd=self.skills,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_template_runs_without_the_generator(self):
        result = self.create("example-check")
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.skills / "example-check"
        text = (folder / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn('name: "example-check"\n', text)
        self.assertNotIn("__SKILL_NAME__", text)
        shutil.rmtree(self.root / "starter")
        subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
            cwd=folder,
            check=True,
            timeout=15,
        )

    def test_invalid_names_and_existing_skill_do_not_change_destination(self):
        (self.skills / "existing").mkdir()
        for name in ("../escape", "invalid name", "UPPER", "a--b", "x" * 65, "existing"):
            with self.subTest(name=name):
                self.assertEqual(self.create(name).returncode, 2)
        self.assertEqual(list(self.skills.rglob("*")), [self.skills / "existing"])
        self.assertFalse((self.root / ".claude/escape").exists())

    def test_yaml_scalars_remain_string_names(self):
        for name in ("true", "null", "2026-01-01", "123"):
            with self.subTest(name=name):
                self.assertEqual(self.create(name).returncode, 0)
                value = (self.skills / name / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn(f'name: "{name}"\n', value)
