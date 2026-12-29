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
        self.write(
            "verify",
            dict(
                request_id=req,
                clusters=clusters,
                additional=[],
                observations=[
                    dict(id=i, status="expected", reason="계약에 따른 결과", context=[])
                    for i in range(1, 8)
                ],
            ),
        )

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

    def test_every_observation_requires_a_reason_and_a_valid_link(self):
        prompt = self.create()
        self.assertIn("observations", prompt)
        for change in (
            lambda rows: rows.pop(),
            lambda rows: rows[0].update(id=2),
            lambda rows: rows[0].update(reason=""),
            lambda rows: rows[0].update(status="additional", ref=1),
            lambda rows: rows[0].update(status="candidate", ref=42),
            lambda rows: rows[0].update(context=[777]),
        ):
            self.decision()
            data = review.read_json(self.dir, "verify")
            change(data["observations"])
            self.write("verify", data)
            with self.assertRaises(review.Stop):
                self.final()

    def test_observation_promoted_to_addition_is_separate(self):
        self.create()
        self.decision()
        data = review.read_json(self.dir, "verify")
        data["additional"] = [
            dict(
                path="sample.py",
                line="R2",
                title="효과 누락",
                scenario="동시 조건",
                effect="출력 없음",
                fix="효과 분리",
                test="조건 대조",
                evidence="한 경로만 실행",
                counter="조건 하나에서는 정상",
            )
        ]
        data["observations"][0].update(status="additional", ref=1, reason="두 번째 효과 누락")
        self.write("verify", data)
        result = self.final()
        self.assertEqual(result["before"], 2)
        self.assertEqual(result["observations"][0]["status"], "additional")
        self.assertEqual(len(result["additional"]), 1)
        self.assertIn("추가 확인", review.draft(self.dir, self.dir))

    def test_recovery_requires_valid_context_citation(self):
        self.snapshot["context"] = {
            "snippets": [dict(id=1, path="h.py", kind="정의", lines=["5 return 1"])],
            "gaps": [],
        }
        self.write("manifest", dict(**self.snapshot, request_ids=self.ids))
        report = review.read_json(self.dir, "flow")
        report["probes"][0]["status"] = "unknown"
        self.write("flow", report)
        prompt = self.create()
        self.assertIn("5 return 1", prompt)
        self.decision()
        data = review.read_json(self.dir, "verify")
        self.assertTrue(self.final()["incomplete"])
        data["observations"][2]["context"] = [1]
        self.write("verify", data)
        self.assertFalse(self.final()["incomplete"])
        data["observations"][2]["status"] = "unknown"
        self.write("verify", data)
        self.assertTrue(self.final()["incomplete"])

    def test_all_observations_not_applicable_is_incomplete(self):
        self.create()
        self.decision()
        data = review.read_json(self.dir, "verify")
        for row in data["observations"]:
            row["status"] = "na"
        self.write("verify", data)
        self.assertTrue(self.final()["incomplete"])
        self.assertIn("검토 미완료", review.draft(self.dir, self.dir))
        data["observations"][0]["status"] = "expected"
        self.write("verify", data)
        self.assertFalse(self.final()["incomplete"])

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

    def test_rejection_needs_disproof_for_the_same_condition_and_an_actual_reference(self):
        self.create()
        self.decision()
        record = review.read_json(self.dir, "verify")
        group = record["clusters"][0]
        group.update(verdict="rejected", evidence="이전에도 같은 결과", counter="의도된 경로")
        for proof in (
            None,
            dict(kind="preexisting", path="sample.py", line="R1"),
            dict(kind="intent", path="sample.py", line="R1"),
            dict(kind="effect", path="sample.py", line="R99"),
            dict(kind="condition", path="other.py", line="R1"),
            dict(kind="contract", context=1),
        ):
            with self.subTest(proof=proof), self.assertRaises(review.Stop):
                group["refutation"] = proof
                self.write("verify", record)
                self.final()
        group.pop("refutation")
        self.write("verify", record)
        with self.assertRaises(review.Stop):
            self.final()
        group["verdict"] = "uncertain"
        self.write("verify", record)
        self.assertEqual(self.final()["groups"][0]["verdict"], "uncertain")

    def test_archived_verification_is_bound_to_its_exact_original_instructions(self):
        self.create()
        self.decision()
        binding = review.read_json(self.dir, "binding")
        original = review.collect(self.dir, self.snapshot)
        old_text = review.verify_prompt(original, binding["request_id"], legacy=True)
        (self.dir / "verify.txt").write_text(old_text)
        with self.assertRaisesRegex(review.Stop, "검증 입력 변경"):
            self.final()
        binding.pop("policy")
        self.write("binding", binding)
        record = review.read_json(self.dir, "verify")
        record["clusters"][0]["verdict"] = "rejected"
        self.write("verify", record)
        self.assertNotIn("refutation", self.final()["groups"][0])
        self.assertEqual(self.create(), old_text)
        self.write("binding", dict(binding, policy="unknown"))
        with self.assertRaisesRegex(review.Stop, "검증 기준"):
            self.final()

    def test_refutation_cites_only_an_available_excerpt_and_appears_in_draft(self):
        self.snapshot["context"] = {
            "snippets": [dict(id=1, path="h.py", kind="정의", lines=["5 return 1"])],
            "gaps": [],
        }
        self.write("manifest", dict(**self.snapshot, request_ids=self.ids))
        prompt = self.create()
        self.assertIn("refutation", prompt)
        self.decision()
        record = review.read_json(self.dir, "verify")
        group = record["clusters"][0]
        group.update(verdict="rejected", evidence="항상 1 반환", counter="0이 되는 경로 없음")
        for ref in (True, 2):
            group["refutation"] = dict(kind="effect", context=ref)
            self.write("verify", record)
            with self.assertRaises(review.Stop):
                self.final()
        group["refutation"] = dict(kind="effect", context=1)
        self.write("verify", record)
        self.assertIn("영향 불성립 · 참고 문맥 1", review.draft(self.dir, self.dir))
        group["verdict"] = "supported"
        self.write("verify", record)
        with self.assertRaises(review.Stop):
            self.final()

    def test_rejected_non_lead_cannot_return_as_an_additional_finding(self):
        self.create()
        self.decision()
        data = review.read_json(self.dir, "verify")
        data["clusters"][0]["verdict"] = "rejected"
        data["clusters"][0]["refutation"] = dict(kind="condition", path="sample.py", line="R1")
        issue = review.collect(self.dir, self.snapshot)["candidates"][1]
        data["additional"] = [
            dict(issue, fix="다른 수정안", test="다른 검사", evidence="추가 근거", counter="대조")
        ]
        self.write("verify", data)
        with self.assertRaisesRegex(review.Stop, "기각"):
            self.final()
        data["additional"][0]["effect"] = "같은 줄의 별개 영향"
        self.write("verify", data)
        self.assertEqual(len(self.final()["additional"]), 1)

    def test_copying_rejected_verifier_input_cannot_change_escaped_identity(self):
        for role in review.ROLES:
            report = review.read_json(self.dir, role)
            report["findings"][0]["scenario"] = "first\nlast"
            self.write(role, report)
        prompt = self.create()
        copied = json.loads(prompt.split("\n후보\n")[1].splitlines()[0])[0]
        self.decision([[1]])
        data = review.read_json(self.dir, "verify")
        data["clusters"][0]["verdict"] = "rejected"
        data["clusters"][0]["refutation"] = dict(kind="effect", path="sample.py", line="R2")
        data["additional"] = [
            dict(copied, fix="수정", test="검사", evidence="추가 근거", counter="대조")
        ]
        self.write("verify", data)
        with self.assertRaisesRegex(review.Stop, "기각"):
            self.final()
        data["additional"][0]["scenario"] = r"first\nlast"
        self.write("verify", data)
        self.assertEqual(len(self.final()["additional"]), 1)

    def test_draft_is_gated_and_rejected_findings_are_audited_separately(self):
        with self.assertRaises(review.Stop):
            review.draft(self.dir, self.dir)
        self.create()
        self.decision([[1], [2]])
        self.assertIn("판단 보류", review.draft(self.dir, self.dir))
        record = review.read_json(self.dir, "verify")
        record["clusters"][0]["verdict"] = "supported"
        record["clusters"][1]["verdict"] = "rejected"
        record["clusters"][1]["refutation"] = dict(kind="contract", path="sample.py", line="R1")
        self.write("verify", record)
        text = review.draft(self.dir, self.dir)
        self.assertIn("명시적 허용 · sample.py R1", text)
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
