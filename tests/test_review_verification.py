import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import pr_review as review


class IndependentReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.snapshot = dict(
            repo="owner/name",
            pr=19,
            base="1" * 40,
            revision="2" * 40,
            files=[
                {
                    "path": "sample.py",
                    "lines": ["@@", "+1 x = 0", "+2 y = 5"],
                    "targets": ["R1", "R2"],
                }
            ],
        )
        self.ids = {role: str(i) * 24 for i, role in enumerate(review.ROLES, 1)}
        self.write("manifest", dict(**self.snapshot, request_ids=self.ids))
        for i, role in enumerate(review.ROLES):
            case = "초기값이 비어 있음" if i < 2 else "초기 조건이 없음"
            found = dict(
                path="sample.py",
                line="R1",
                severity="중간",
                title="초기 조건 오류",
                scenario=case,
                effect="요청이 무시됨",
                fix="초깃값 처리",
                test="빈 입력 검사",
            )
            probes = [
                dict(
                    check=k,
                    status="checked",
                    path="sample.py",
                    line="R1",
                    case="경계 입력",
                    observed="조건 확인",
                )
                for k in review.PROBES[role]
            ]
            self.write(
                role,
                dict(request_id=self.ids[role], summary="검토", findings=[found], probes=probes),
            )
            prompt = review.prompt(self.snapshot, role, self.ids[role])
            (self.dir / (role + ".txt")).write_text(prompt)
        mocked = patch.object(review, "prepare", return_value=self.snapshot)
        mocked.start()
        self.addCleanup(mocked.stop)

    def write(self, label, value):
        (self.dir / f"{label}.json").write_text(json.dumps(value))

    def create(self):
        self.assertTrue(
            hasattr(review, "verification_task"), "independent verification stage missing"
        )
        review.verification_task(self.dir, self.dir)
        return (self.dir / "verify.txt").read_text()

    def decision(self, groups=None):
        req = review.read_json(self.dir, "binding")["request_id"]
        clusters = [
            {
                "members": indexes,
                "verdict": "uncertain",
                "evidence": "계약 미확인",
                "counter": "기본값이 허용될 수 있음",
            }
            for indexes in (groups if groups is not None else [[1, 2]])
        ]
        self.write("verify", dict(request_id=req, clusters=clusters, additional=[]))

    def final(self):
        return review.verified(self.dir, self.dir)

    def test_exact_then_semantic_group_preserves_provenance_and_does_not_pass_unverified(self):
        prompt = self.create()
        self.assertNotIn("owner/name", prompt)
        for role in self.ids:
            self.assertNotIn(self.ids[role], prompt)
        self.decision()
        result = self.final()
        self.assertEqual(result["before"], 2)
        self.assertEqual(result["raw"], 3)
        self.assertEqual(len(result["groups"]), 1)
        self.assertEqual(len(result["groups"][0]["sources"]), 3)
        self.assertEqual(result["groups"][0]["verdict"], "uncertain")

    def test_every_candidate_exactly_once(self):
        self.create()
        for seats in [[], [[1]], [[1, 1], [2]], [[1], [2], [3]], [[True, 2]], [[1, 2], []]]:
            with self.subTest(seats=seats):
                self.decision(seats)
                with self.assertRaises(review.Stop):
                    self.final()

    def test_missing_proof_unknown_verdict_or_wrong_run_stops(self):
        self.create()
        for field, value in (
            ("counter", ""),
            ("evidence", ""),
            ("verdict", "ok"),
            ("request_id", "old"),
        ):
            self.decision()
            record = review.read_json(self.dir, "verify")
            (record if field == "request_id" else record["clusters"][0])[field] = value
            self.write("verify", record)
            with self.assertRaises(review.Stop):
                self.final()

    def test_changes_to_source_or_opinions_invalidate_verification(self):
        self.create()
        self.decision()
        old = review.read_json(self.dir, "flow")
        self.write("flow", dict(old, summary="다른 결과"))
        with self.assertRaises(review.Stop):
            self.final()
        self.write("flow", old)
        (self.dir / "verify.txt").write_text("modified")
        with self.assertRaises(review.Stop):
            self.final()

    def test_repeat_preparation_is_idempotent(self):
        first = self.create()
        self.decision()
        self.assertEqual(self.create(), first)
        self.assertEqual(self.final(), self.final())

    def test_different_failures_on_same_line_are_not_merged_by_location(self):
        self.create()
        self.decision([[1], [2]])
        self.assertEqual(len(self.final()["groups"]), 2)

    def test_draft_is_gated_and_rejected_findings_are_audited_separately(self):
        with self.assertRaises(review.Stop):
            review.draft(self.dir, self.dir)
        self.create()
        self.decision([[1], [2]])
        self.assertIn("판단 보류", review.draft(self.dir, self.dir))
        record = review.read_json(self.dir, "verify")
        record["clusters"][0]["verdict"] = "supported"
        record["clusters"][1]["verdict"] = "rejected"
        self.write("verify", record)
        text = review.draft(self.dir, self.dir)
        self.assertIn("근거 확인 1건", text)
        self.assertIn("반증 1건", text)
        self.assertIn("검증 근거", text)
        self.assertIn("게시 안 함", text)
        self.assertNotIn(self.final()["candidates"][1]["scenario"], text)

    def test_verifier_can_flag_observations_but_not_count_them_as_initial_hits(self):
        self.create()
        self.decision()
        record = review.read_json(self.dir, "verify")
        item = dict(
            path="sample.py",
            line="R2",
            title="누락",
            scenario="입력",
            effect="출력 누락",
            fix="처리 추가",
            test="회귀",
            evidence="분기",
            counter="허용 조건 없음",
        )
        record["additional"] = [item]
        self.write("verify", record)
        self.assertEqual(self.final()["before"], 2)
        self.assertIn("추가 확인", review.draft(self.dir, self.dir))
        item["line"] = "R99"
        self.write("verify", record)
        with self.assertRaises(review.Stop):
            self.final()
