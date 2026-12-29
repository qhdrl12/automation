import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from pr_evaluate import r as review


class PairedEvaluation(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec("pr_evaluate"))
        import pr_evaluate

        self.app = pr_evaluate
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "bench"
        self.samples: dict[str, dict[str, dict]] = {"demo": {}}
        for rev, version in zip(("a", "b"), ("2", "3"), strict=True):
            self.samples["demo"][rev] = dict(
                repo="example/project",
                pr=8,
                base="1" * 40,
                revision=version * 40,
                files=[dict(path="module", lines=["@@", "+1 test"], targets=["R1"])],
            )
        self.gold = {
            "demo": [{"id": "failure", "condition": "비어 있는 입력", "impact": "요청 누락"}]
        }

    def start(self):
        self.app.initialize(self.path, self.samples, 3)
        steps = list(self.app.trials(self.path))
        self.assertEqual(len(steps), 6)
        for _name, side, run, directory, _snapshot in steps:
            ids = review.read_json(directory, "manifest")["request_ids"]
            for role in review.ROLES:
                issue = dict(
                    path="module",
                    line="R1",
                    title="이상",
                    severity="중간",
                    scenario="입력",
                    effect="누락",
                    fix="수정",
                    test="시험",
                )
                probes = [
                    dict(
                        check=key,
                        status="checked",
                        path="module",
                        line="R1",
                        case="조건",
                        observed="결과",
                    )
                    for key in review.PROBES[role]
                ]
                self.write(
                    directory / (role + ".json"),
                    dict(
                        request_id=ids[role],
                        summary="요약",
                        findings=[issue] if side == "a" or run == 1 else [],
                        probes=probes,
                    ),
                )
        return steps

    def write(self, path, obj):
        path.write_text(json.dumps(obj))

    def verified(self, *, all_supported=False):
        steps = self.start()
        self.app.queue_verification(self.path)
        for _, side, run, d, _ in steps:
            ticket = review.read_json(d, "binding")["request_id"]
            choice = "supported" if all_supported or side == "a" else "rejected"
            groups: list[dict] = [
                dict(members=[1], verdict=choice, evidence="분기", counter="조건 확인")
            ]
            if choice == "rejected":
                groups[0]["refutation"] = dict(kind="effect", path="module", line="R1")
            self.write(
                d / "verify.json",
                dict(
                    request_id=ticket,
                    observations=[
                        dict(id=i, status="expected", reason="계약 일치", context=[])
                        for i in range(1, 8)
                    ],
                    clusters=groups if side == "a" or run == 1 else [],
                    additional=[],
                ),
            )
        self.app.freeze(self.path)
        return steps

    def use_legacy_verification(self, step):
        _, _, _, d, snapshot = step
        binding = review.read_json(d, "binding")
        binding.pop("policy")
        self.write(d / "binding.json", binding)
        data = review.collect(d, snapshot)
        prompt = review.verify_prompt(data, binding["request_id"], legacy=True)
        (d / "verify.txt").write_text(prompt)

    def test_interrupted_old_suite_cannot_issue_new_policy_requests(self):
        steps = self.start()
        for step in steps[:3]:
            _, _, _, d, snapshot = step
            review.save_verification(d, review.collect(d, snapshot))
            self.use_legacy_verification(step)
        with self.assertRaisesRegex(review.Stop, "검증 기준"):
            self.app.queue_verification(self.path)
        for _, _, _, d, _ in steps[3:]:
            self.assertFalse((d / "binding.json").exists())
            self.assertFalse((d / "verify.txt").exists())

    def test_mixed_policy_is_rejected_even_when_responses_and_scores_are_unchanged(self):
        steps = self.verified()
        for step in steps[:3]:
            self.use_legacy_verification(step)
        for method in (self.app.queue_verification, self.app.freeze, self.app.frozen):
            with (
                self.subTest(method=method.__name__),
                self.assertRaisesRegex(review.Stop, "검증 기준"),
            ):
                method(self.path)

    def test_late_inconsistent_prompt_never_leaves_earlier_requests_behind(self):
        steps = self.start()
        first = steps[0][3]
        *_, last, snapshot = steps[-1]
        data = review.collect(last, snapshot)
        review.save_verification(last, data)
        binding = review.read_json(last, "binding")
        old_text = review.verify_prompt(data, binding["request_id"], legacy=True)
        (last / "verify.txt").write_text(old_text)
        for lose_binding in (False, True):
            with self.subTest(lose_binding=lose_binding):
                if lose_binding:
                    (last / "binding.json").unlink()
                with self.assertRaises(review.Stop):
                    self.app.queue_verification(self.path)
                self.assertFalse((first / "binding.json").exists())
                self.assertFalse((first / "verify.txt").exists())

    def test_seal_covers_the_verified_policy_even_if_all_findings_were_supported(self):
        steps = self.verified(all_supported=True)
        for step in steps:
            self.use_legacy_verification(step)
        with self.assertRaisesRegex(review.Stop, "확정 후"):
            self.app.frozen(self.path)

    def test_automatic_aggregation_uses_paired_runs_and_retains_denominators(self):
        self.verified()
        self.app.queue_scoring(self.path, self.gold)
        grade = self.path / "judging" / "demo"
        meta = review.read_json(grade, "binding")
        self.write(
            grade / "judge.json",
            dict(
                request_id=meta["request_id"],
                matches=[dict(id="failure", found=[1], basis="같은 조건과 영향")],
            ),
        )
        report = self.app.score(self.path, self.gold)["demo"]
        self.assertEqual(report["a"]["before"], [1, 1, 1])
        self.assertEqual(report["a"]["after"], [1, 1, 1])
        self.assertEqual(report["b"]["before"], [1, 0, 0])
        self.assertEqual(report["b"]["after"], [0, 0, 0])
        self.assertEqual(report["a"]["raw"], [3, 3, 3])
        self.assertEqual(report["comparisons"], 3)
        self.assertIn("관찰", self.app.markdown({"demo": report}))
        markdown = self.app.markdown({"demo": report})
        self.assertIn("3/3", markdown)
        self.assertIn("0/3", markdown)
        self.assertIn("runs/demo/b/1/draft.txt", markdown)

    def test_refuse_incomplete_or_swapped_rounds(self):
        steps = self.start()
        first, second = steps[0][3], steps[1][3]
        for p in first.iterdir():
            (second / p.name).write_bytes(p.read_bytes())
        with self.assertRaises(review.Stop):
            self.app.queue_verification(self.path)
        with self.assertRaises(review.Stop):
            self.app.queue_scoring(self.path, self.gold)

    def test_unseen_references_cannot_change_frozen_reports(self):
        steps = self.verified()
        self.app.queue_scoring(self.path, self.gold)
        for _, _, _, d, _ in steps:
            for role in (*review.ROLES, "verify"):
                self.assertNotIn("요청 누락", (d / (role + ".txt")).read_text())
        (steps[0][3] / "verify.json").write_text("{}")
        with self.assertRaises(review.Stop):
            self.app.score(self.path, self.gold)

    def test_missing_grades_are_never_scored_as_zero(self):
        self.verified()
        self.app.queue_scoring(self.path, self.gold)
        with self.assertRaises(review.Stop):
            self.app.score(self.path, self.gold)
        grade = self.path / "judging" / "demo"
        meta = review.read_json(grade, "binding")
        self.write(grade / "judge.json", dict(request_id=meta["request_id"], matches=[]))
        with self.assertRaises(review.Stop):
            self.app.score(self.path, self.gold)

    def test_minimum_repetition_and_distinct_versions(self):
        with self.assertRaises(review.Stop):
            self.app.initialize(self.path, self.samples, 2)
        self.samples["demo"]["b"] = self.samples["demo"]["a"]
        with self.assertRaises(review.Stop):
            self.app.initialize(self.path, self.samples, 3)

    def test_no_grade_for_no_reference(self):
        self.verified()
        self.app.queue_scoring(self.path, {"demo": []})
        report = self.app.score(self.path, {"demo": []})["demo"]
        self.assertIsNone(report["a"]["before"])
        self.assertEqual(report["references"], 0)
        self.assertIn("기준 없음", self.app.markdown({"demo": report}))

    def test_other_experiment_inputs_cannot_replace_a_complete_round(self):
        steps = self.start()
        target = steps[0][3]
        another = self.path.parent / "independent"
        self.app.initialize(another, self.samples, 3)
        for p in (another / target.relative_to(self.path)).iterdir():
            (target / p.name).write_bytes(p.read_bytes())
        with self.assertRaisesRegex(review.Stop, "식별자"):
            list(self.app.trials(self.path))

    def test_cannot_drop_references_after_freeze_and_judge(self):
        self.verified()
        self.app.queue_scoring(self.path, self.gold)
        with self.assertRaises(review.Stop):
            self.app.score(self.path, {"demo": []})

    def test_incomplete_trials_do_not_masquerade_as_failed_detection(self):
        steps = self.start()
        path = steps[0][3] / "flow.json"
        obj = json.loads(path.read_text())
        obj["probes"][0]["status"] = "unknown"
        self.write(path, obj)
        self.app.queue_verification(self.path)
        for _, side, run, d, _ in steps:
            ticket = review.read_json(d, "binding")["request_id"]
            g = [dict(members=[1], verdict="supported", evidence="분기", counter="반례")]
            self.write(
                d / "verify.json",
                dict(
                    request_id=ticket,
                    clusters=g if side == "a" or run == 1 else [],
                    additional=[],
                    observations=[
                        dict(id=i, status="expected", reason="계약 일치", context=[])
                        for i in range(1, 8)
                    ],
                ),
            )
        self.app.freeze(self.path)
        self.app.queue_scoring(self.path, self.gold)
        grade = self.path / "judging" / "demo"
        meta = review.read_json(grade, "binding")
        self.write(
            grade / "judge.json",
            dict(
                request_id=meta["request_id"], matches=[dict(id="failure", found=[1], basis="일치")]
            ),
        )
        result = self.app.score(self.path, self.gold)["demo"]
        self.assertEqual(result["a"]["before"], [None, 1, 1])
        self.assertEqual(result["a"]["after"], [None, 1, 1])
        self.assertEqual(result["a"]["valid"], 2)
        self.assertEqual(result["paired_complete"], 2)
        self.assertIn("미완료", self.app.markdown({"demo": result}))

    def test_summary_counts_uncertain_once_and_keeps_extras_separate(self):
        record = dict(
            before=["x", "y"],
            after=["y"],
            possible=["x", "y"],
            raw=6,
            unique=5,
            grouped=4,
            supported=2,
            uncertain=1,
            rejected=1,
            additional=2,
            incomplete=False,
        )
        stats = self.app.totals([record, dict(record, incomplete=True)], 3)
        self.assertEqual(stats["review"], 5)
        self.assertEqual(stats["retained"], 2)
        self.assertEqual(stats["denominator"], 3)
        self.assertEqual(stats["unique"], 5)
        self.assertEqual(stats["valid"], 1)

    def test_rejected_candidate_is_not_credited_through_additions(self):
        rows = [
            dict(path="module", line="R1", title=title, scenario="조건", effect="결과")
            for title in ("대표", "다른 표현")
        ]
        run = dict(
            raw=2,
            before=2,
            candidates=rows,
            observations=[],
            incomplete=False,
            groups=[dict(members=[1, 2], verdict="rejected")],
            additional=[dict(rows[1], evidence="나중에 추가")],
        )
        index = {review.fingerprint(row): i for i, row in enumerate(rows, 1)}
        with self.assertRaisesRegex(review.Stop, "기각"):
            self.app.measure(run, index, {"target": {2}})
        for verdict in ("supported", "uncertain"):
            run["groups"] = [dict(members=[1, 2], verdict=verdict)]
            self.assertEqual(
                self.app.measure(run, index, {"target": {2}})["with_extra"], ["target"]
            )

    def test_newly_discovered_issue_has_separate_credit_and_never_doubles_a_hit(self):
        rows = [
            dict(path="module", line="R1", title=title, scenario="조건", effect="결과")
            for title in ("기존", "추가")
        ]
        run = {
            "raw": 1,
            "before": 1,
            "candidates": rows[:1],
            "groups": [dict(members=[1], verdict="supported")],
            "additional": rows[1:],
            "incomplete": False,
            "observations": [
                dict(status="additional", ref=1, original="checked", unresolved=False),
                dict(status="additional", ref=1, original="checked", unresolved=False),
                dict(status="expected", original="unknown", unresolved=False),
            ],
        }
        index = {review.fingerprint(r): i for i, r in enumerate(rows, 1)}
        result = self.app.measure(run, index, {"one": {1, 2}, "two": {2}})
        self.assertEqual(result["after"], ["one"])
        self.assertEqual(result["with_extra"], ["one", "two"])
        self.assertEqual(result["promoted"], 1)
        self.assertEqual(result["resolved"], 1)
