"""Offline public demo must never contact a Git host, including on replay."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import pr_review as review


class DemoTests(unittest.TestCase):
    def test_offline_packet_has_a_reviewable_change(self):
        with patch.object(review, "command", side_effect=AssertionError("unexpected command")):
            packet = review.demo_packet()
            self.assertIn("R3", packet["files"][0]["targets"])
            self.assertTrue(packet["demo"])
            self.assertEqual(packet, review.demo_packet())

    def test_neither_mode_accepts_the_other_manifest(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(review, "command", side_effect=AssertionError("unexpected command")),
        ):
            directory = Path(tmp)
            manifest = directory / "manifest.json"
            manifest.write_text(json.dumps(review.demo_packet()))
            with self.assertRaises(review.Stop):
                review.current_snapshot(directory, directory)
            manifest.write_text(json.dumps({"repo": "other/project", "pr": 2}))
            with self.assertRaises(review.Stop):
                review.current_snapshot(directory, directory, demo=True)
