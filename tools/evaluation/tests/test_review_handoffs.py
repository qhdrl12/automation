import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pr_evaluate as evaluation
from pr_evaluate import r as review


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_atomic_publish_never_overwrites_a_competing_file(self):
        path = self.root / "result.json"
        real_link = os.link

        def race(start, final):
            path.write_bytes(b"concurrent")
            real_link(start, final)

        with patch("os.link", side_effect=race), self.assertRaises(review.Stop):
            evaluation.write_once(path, "answer")
        self.assertEqual(path.read_bytes(), b"concurrent")
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_failed_publish_is_retryable_and_no_partial_artifact_remains(self):
        path = self.root / "sealed.json"
        with patch("os.link", side_effect=OSError("full")), self.assertRaises(OSError):
            evaluation.write_once(path, "answer")
        self.assertFalse(list(self.root.iterdir()))
        evaluation.write_once(path, "answer")
        evaluation.write_once(path, "answer")
        with self.assertRaises(review.Stop):
            evaluation.write_once(path, "different")

    def test_references_not_opened_until_results_are_validated(self):
        path = self.root / "reference.json"
        path.write_text("{}")
        for action in ("score", "judge"):
            with (
                patch("sys.argv", ["tool", action, str(self.root), "--references", str(path)]),
                patch.object(Path, "read_bytes", side_effect=AssertionError("early read")),
            ):
                self.assertEqual(evaluation.main(), 2)

    def test_reference_keys_must_be_unique_at_all_depths(self):
        path = self.root / "reference.json"
        path.write_text('{"product":[]}')
        with patch.object(evaluation, "frozen", return_value={}):
            self.assertEqual(evaluation.load_references(self.root, path), {"product": []})
        for raw in ('{"product":[],"product":[]}', '{"product":[{"id":"a","id":"b"}]}'):
            path.write_text(raw)
            with (
                patch.object(evaluation, "frozen", return_value={}),
                self.assertRaisesRegex(review.Stop, "키 중복"),
            ):
                evaluation.load_references(self.root, path)

    def test_utf8_task_size_checked_before_handoff(self):
        data = {"digest": "frozen", "bundle": {"files": []}, "candidates": [], "probes": []}
        with (
            patch.object(review, "MAX_ARTIFACT_BYTES", 64, create=True),
            patch.object(review, "verify_prompt", return_value="한" * 23),
        ):
            with self.assertRaises(review.Stop):
                review.save_verification(self.root, data)
        self.assertFalse(list(self.root.iterdir()))
        pairs: dict[str, dict[str, list[dict]]] = {"product": {"a": [], "b": []}}
        refs = {"product": [dict(id="issue", condition="입력", impact="영향")]}
        with (
            patch.object(evaluation, "frozen", return_value=pairs),
            patch.object(review, "MAX_ARTIFACT_BYTES", 1000, create=True),
            patch.object(evaluation, "judge_task", return_value="한" * 334),
        ):
            with self.assertRaises(review.Stop):
                evaluation.queue_scoring(self.root, refs)
        self.assertFalse((self.root / "judging" / "product" / "binding.json").exists())

    def test_recover_interrupted_prompt_only_before_any_answer(self):
        data = {"digest": "frozen", "bundle": {"files": []}, "candidates": [], "probes": []}
        task = review.save_verification(self.root, data)
        original = task.read_bytes()
        task.unlink()
        review.save_verification(self.root, data)
        self.assertEqual(task.read_bytes(), original)
        task.unlink()
        (self.root / "verify.json").write_text("{}")
        with self.assertRaises(review.Stop):
            review.save_verification(self.root, data)
        self.assertFalse(task.exists())

    def test_candidate_order_does_not_depend_on_prior_severity(self):
        reports = {}
        snapshot = {
            "repo": "test/demo",
            "pr": 3,
            "revision": "1" * 40,
            "base": "2" * 40,
            "files": [dict(path="sample.py", lines=["+1 a", "+2 b"], targets=["R1", "R2"])],
        }
        ids = {role: str(n) * 24 for n, role in enumerate(review.ROLES, 1)}
        (self.root / "manifest.json").write_text(json.dumps(dict(**snapshot, request_ids=ids)))
        for role, key in ids.items():
            (self.root / (role + ".txt")).write_text(review.prompt(snapshot, role, key))
            probes = [
                dict(
                    check=name,
                    status="checked",
                    path="sample.py",
                    line="R1",
                    case="a",
                    observed="b",
                )
                for name in review.PROBES[role]
            ]
            reports[role] = dict(request_id=key, summary="result", probes=probes, findings=[])

        def ordered(severities):
            reports["contract"]["findings"] = [
                dict(
                    path="sample.py",
                    line=f"R{i}",
                    severity=v,
                    title=f"test {i}",
                    scenario="case",
                    effect="effect",
                    fix="fix",
                    test="test",
                )
                for i, v in enumerate(severities, 1)
            ]
            for role, data in reports.items():
                (self.root / (role + ".json")).write_text(json.dumps(data))
            return review.verify_prompt(review.collect(self.root, snapshot), "trial")

        self.assertEqual(ordered(["높음", "낮음"]), ordered(["낮음", "높음"]))
