import io
import json
import re
import subprocess
import sys
import unicodedata
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import run

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/run.py"
FIXTURE = ROOT / "assets/examples/morning.json"


class MorningBriefing(unittest.TestCase):
    def test_default_fixture_is_portable_deterministic_and_read_only(self):
        with TemporaryDirectory() as directory:
            command = [sys.executable, "-IB", str(SCRIPT)]
            result = subprocess.run(
                command, cwd=directory, capture_output=True, text=True, timeout=5
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            self.assertEqual(result.stdout, subprocess.check_output(command, text=True))
            self.assertEqual(list(Path(directory).iterdir()), [])
        text = result.stdout
        for phrase in (
            "가상 자료",
            "2026-06-15 09:00",
            "Jira 6건",
            "GitHub PR 3건",
            "팀 조건 일치 5건",
            "오늘 먼저 볼 일",
            "결정 대기",
            "선택",
            "영향",
            "지연",
            "차단",
            "스프린트 3건",
            "운영 2건",
            "스프린트 포함",
            "PR #18",
            "검사 성공",
            "리뷰 대기 1영업일",
        ):
            self.assertIn(phrase, text)
        self.assertNotIn("티켓 99", text)
        self.assertLessEqual(len(text.splitlines()), 24)
        for line in text.splitlines():
            width = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)
            self.assertLessEqual(width, 80, line)

    def test_incomplete_or_invalid_pair_returns_no_briefing(self):
        for action, expected in (
            (lambda s: s.pop("jira"), "Jira"),
            (lambda s: s["github"].update(complete=False), "GitHub"),
            (lambda s: s["github"].update(total=4), "GitHub"),
            (lambda s: s["github"]["pull_requests"][0].update(changed="invalid"), "GitHub"),
            (lambda s: s["jira"].update(environment="other"), "Jira"),
            (lambda s: s["jira"].pop("environment"), "Jira"),
            (lambda s: s["github"].update(as_of="2026-06-14T09:00:00+09:00"), "시각"),
            (lambda s: s["jira"]["team"].pop("match"), "Jira"),
        ):
            with self.subTest(expected=expected), TemporaryDirectory() as directory:
                sample = json.loads(FIXTURE.read_bytes())
                action(sample)
                path = Path(directory) / "case.json"
                path.write_text(json.dumps(sample), encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, "-IB", str(SCRIPT), "--fixture", str(path)],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("브리핑 중단", result.stderr)
                self.assertIn(expected, result.stderr)
                self.assertIn("재시도 0회", result.stderr)
                self.assertNotIn("Traceback", result.stderr)


class BriefingInputs(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_bytes())
        self.jira = self.data["jira"]
        self.github = self.data["github"]

    def test_separate_responses_match_one_file_without_io_or_mutation(self):
        self.data["holidays"] = ["2026-06-11"]
        self.github["pull_requests"][0]["risk"] = "high"
        original = deepcopy(self.data)
        expected = run.render(self.data)
        with patch.object(Path, "read_bytes", side_effect=AssertionError("unexpected file read")):
            briefing = run.inputs.from_sources(
                jira=self.jira, github=self.github, holidays=self.data["holidays"]
            )
            self.assertEqual(self.data, original)
            self.jira["tickets"][1]["blocked_by"].clear()
            self.github["pull_requests"][0]["state"] = "closed"
            self.assertEqual(run.render_briefing(briefing), expected)
        self.assertIn("높은 위험도", expected)
        self.assertNotIn("정체 후보", expected)

    def test_untrusted_text_does_not_cross_the_input_boundary(self):
        marker = "UNTRUSTED_FREE_TEXT"
        self.jira["tickets"][0].update(title=marker, topic=marker, body=marker)
        self.jira["tickets"][0]["decision"].update(notes=marker, kind=marker)
        self.github["pull_requests"][0].update(author=marker, comments=[marker], checks=marker)
        briefing = run.inputs.from_sources(jira=self.jira, github=self.github)
        self.assertNotIn(marker, repr(briefing))
        text = run.render_briefing(briefing)
        self.assertNotIn(marker, text)
        self.assertIn("주제 미확인", text)
        self.assertIn("검사 미확인", text)

    def test_no_partial_or_mixed_briefing_from_independent_responses(self):
        with self.assertRaisesRegex(run.Incomplete, "Jira 출처 누락"):
            run.inputs.from_sources(github=self.github)
        with self.assertRaisesRegex(run.Incomplete, "GitHub 출처 누락"):
            run.inputs.from_sources(jira=self.jira)
        for jira, github, reason in (
            (None, self.github, "Jira"),
            (self.jira, None, "GitHub"),
            (self.jira, {**self.github, "environment": "other"}, "환경"),
            (
                {**self.jira, "environment": "other"},
                {**self.github, "environment": "other"},
                "환경",
            ),
            (self.jira, {**self.github, "complete": False}, "미완료"),
            ({**self.jira, "total": 0}, self.github, "건수"),
            (self.jira, {**self.github, "as_of": "2026-06-15T09:01:00+09:00"}, "시각"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(run.Incomplete, reason):
                run.inputs.from_sources(jira=jira, github=github)

    def test_conflicting_duplicate_is_detected_before_discarding_unused_fields(self):
        rows = self.github["pull_requests"]
        rows.append({**rows[0], "comment": "different"})
        with self.assertRaisesRegex(run.Incomplete, "GitHub 중복"):
            run.inputs.from_sources(jira=self.jira, github=self.github)

    def test_invalid_structured_fields_do_not_turn_into_a_normal_briefing(self):
        for row, field, name in (
            (self.jira["tickets"][0], "topic", "Jira"),
            (self.github["pull_requests"][0], "checks", "GitHub"),
        ):
            with self.subTest(field=field), patch.dict(row, {field: ["bad"]}):
                with self.assertRaisesRegex(run.Incomplete, name):
                    run.inputs.from_sources(jira=self.jira, github=self.github)
        invalid_holidays: tuple[object, ...] = ({}, ["2026-02-30"])
        for holidays in invalid_holidays:
            with self.subTest(holidays=holidays), self.assertRaisesRegex(run.Incomplete, "휴일"):
                run.inputs.from_sources(jira=self.jira, github=self.github, holidays=holidays)

    def test_complete_empty_responses_are_valid(self):
        self.jira.update(tickets=[], total=0)
        self.github.update(pull_requests=[], total=0)
        briefing = run.inputs.from_sources(jira=self.jira, github=self.github)
        self.assertIn("Jira 0건 · GitHub PR 0건", run.render_briefing(briefing))


class Classification(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_bytes())
        self.jira = self.data["jira"]
        self.github = self.data["github"]
        self.tickets = self.jira["tickets"]
        self.pulls = self.github["pull_requests"]

    def brief(self):
        return run.render(self.data)

    def test_zero_results_are_not_missing_sources(self):
        self.jira.update(tickets=[], total=0)
        self.github.update(pull_requests=[], total=0)
        text = self.brief()
        self.assertIn("Jira 0건 · GitHub PR 0건", text)
        self.assertIn("확인할 항목 없음", text)
        self.assertIn("현재 스프린트 0건", text)
        self.assertIn("운영 0건", text)

    def test_deduplication_is_independent_of_source_order(self):
        original = self.brief()
        for rows in (self.tickets, self.pulls):
            rows.append(dict(reversed(rows[0].items())))
            rows.reverse()
        self.assertEqual(self.brief(), original)
        self.pulls[0]["state"] = "closed"
        with self.assertRaisesRegex(run.Incomplete, "GitHub 중복"):
            self.brief()

    def test_duplicate_type_conflicts_are_rejected_in_both_orders(self):
        for rows, field, value, source in (
            (self.tickets, "operations", 0, "Jira"),
            (self.pulls, "ticket", 42.0, "GitHub"),
        ):
            for position in (0, len(rows)):
                with self.subTest(source=source, position=position):
                    rows.insert(position, {**rows[0], field: value})
                    try:
                        with self.assertRaisesRegex(run.Incomplete, f"{source} 중복 내용 충돌"):
                            self.brief()
                    finally:
                        rows.pop(position)

    def test_nested_duplicate_types_are_checked_even_in_arrays(self):
        self.tickets[0]["decision"]["choices"] = [True, False]
        duplicate = deepcopy(self.tickets[0])
        duplicate["decision"]["choices"] = [1, 0]
        self.tickets.append(duplicate)
        with self.assertRaisesRegex(run.Incomplete, "Jira 중복 내용 충돌"):
            self.brief()

    def test_team_match_is_explicit_and_both_categories_count_once(self):
        self.assertEqual(self.brief().count("티켓 52 예제 점검 (스프린트 포함)"), 1)
        self.tickets[2]["labels"] = []
        self.assertNotIn("티켓 44", self.brief())
        self.jira["team"]["match"] = "any"
        self.assertIn("티켓 44", self.brief())
        self.assertIn("티켓 99", self.brief())
        self.assertIn("차단 상태", self.brief())
        self.tickets[5]["labels"] = []
        self.assertNotIn("티켓 99", self.brief())

    def test_unset_sprint_and_unknown_classification(self):
        self.jira["active_sprint"] = None
        self.tickets[2].pop("operations")
        text = self.brief()
        self.assertIn("스프린트 미설정", text)
        self.assertNotIn("스프린트 포함", text)
        self.assertIn("운영 2건", text)
        self.assertIn("분류 확인 필요", text)

    def test_priority_is_decision_then_blocker_then_late_not_numeric_id(self):
        self.tickets[3]["id"] = 1
        self.tickets[4]["state"] = "blocked"
        text = self.brief()
        focus = text.split("오늘 먼저 볼 일")[1].split("현재 스프린트")[0]
        self.assertIn("1. 티켓 42", focus)
        self.assertIn("2. 티켓 43", focus)
        self.assertIn("3. 티켓 52", focus)
        self.assertNotIn("4. ", focus)
        self.assertIn("티켓 1 연동 문의", text)
        self.assertIn("지연", text)
        self.tickets[0]["decision"]["state"] = "resolved"
        self.tickets[3]["due"] = "2026-06-15"
        self.assertNotIn("결정 대기", self.brief())
        self.assertNotIn("지연", self.brief())

    def test_done_ticket_does_not_block_or_request_decision(self):
        self.tickets[0].update(state="done", due="2026-06-11")
        text = self.brief()
        self.assertNotIn("차단", text)
        self.assertNotIn("결정 대기", text)
        self.assertNotIn("기한 2026-06-11", text)
        self.assertIn("완료 후 열린 PR", text)
        self.assertIn("머지 후 진행 중", text)
        self.pulls[0]["state"] = "merged"
        self.assertNotIn("완료 후 열린 PR", self.brief())

    def test_external_prerequisite_can_block_without_showing_its_details(self):
        self.tickets[1]["blocked_by"] = [99]
        text = self.brief()
        self.assertIn("2. 티켓 43", text)
        self.assertIn("차단 · 팀 밖 선행 업무 미완료", text)
        self.assertNotIn("선행 관계 미확인", text)
        self.assertNotIn("티켓 99", text)
        self.assertNotIn("차단 상태", text)
        self.tickets[-1]["state"] = "done"
        self.assertNotIn("차단", self.brief())
        self.assertNotIn("선행 관계 미확인", self.brief())
        self.tickets[-1]["state"] = "unconfirmed"
        with self.assertRaisesRegex(run.Incomplete, "Jira 상태"):
            self.brief()

    def test_multiple_prs_do_not_imply_completion(self):
        self.pulls[2]["ticket"] = 44
        text = self.brief()
        self.assertNotIn("머지 후 진행 중", text)
        self.assertIn("PR #19", text)
        self.assertIn("PR #20", text)

    def test_stale_uses_latest_evidence_and_working_days(self):
        text = self.brief()
        self.assertEqual(text.count("정체 후보"), 1)
        self.assertIn("3영업일", text)
        self.pulls[2]["changed"] = "2026-06-12"
        self.assertNotIn("정체 후보", self.brief())
        self.pulls[2].pop("changed")
        self.assertIn("이력 미확인", self.brief())
        self.assertNotIn("정체 후보", self.brief())
        self.pulls[2]["changed"] = "2026-06-10"
        self.data["holidays"] = ["2026-06-11"]
        self.assertNotIn("정체 후보", self.brief())

    def test_unlinked_and_missing_history_are_item_level_unknowns(self):
        self.pulls[0].pop("ticket")
        self.tickets[1]["blocked_by"] = [777]
        self.tickets[2].pop("changed")
        text = self.brief()
        self.assertIn("PR #18 연결 미확인", text)
        self.assertIn("선행 관계 미확인", text)
        self.assertIn("이력 미확인", text)
        self.assertNotIn("티켓 777 미완료", text)

    def test_out_of_team_prs_are_accounted_for_without_disclosing_ticket_details(self):
        self.jira["team"]["label"] = "different-team"
        text = self.brief()
        self.assertIn("팀 조건 일치 0건", text)
        self.assertIn("팀 범위 밖 연결 3건", text)
        self.assertNotIn("확인할 항목 없음", text)
        self.assertNotIn("분류 확인 필요", text)
        self.assertNotIn("결정 대기", text)
        self.assertNotIn("티켓 42", text)
        self.assertNotIn("실습 안내서", text)
        for number in (18, 19, 20):
            self.assertEqual(text.count(f"PR #{number}"), 1)

    def test_known_exclusions_are_distinct_from_unknown_links(self):
        self.pulls[0]["ticket"] = 99
        self.pulls[1]["ticket"] = 888
        self.pulls[2].pop("ticket")
        text = self.brief()
        self.assertIn("팀 범위 밖 연결 1건", text)
        self.assertIn("PR #18 팀 조건 밖", text)
        self.assertNotIn("PR #18 연결 미확인", text)
        self.assertIn("분류 확인 필요 2건", text)
        self.assertIn("PR #19 연결 미확인", text)
        self.assertIn("PR #20 연결 미확인", text)
        self.assertNotIn("티켓 99", text)
        self.assertNotIn("리뷰 대기", text)

    def test_each_pr_appears_once_in_details_including_inactive_and_completed_work(self):
        self.tickets[0]["sprint"] = 7
        self.tickets[2]["state"] = "done"
        for number, ticket in [(21, 99), (22, None), (23, 42), (24, 43)]:
            self.pulls.append({**self.pulls[0], "number": number, "ticket": ticket})
        self.github["total"] = len(self.pulls)
        text = self.brief()
        focus, details = text.split("현재 스프린트", 1)
        self.assertNotIn("티켓 42", focus)
        self.assertIn("진행 범위 밖 연결 3건", details)
        self.assertIn("PR #18 스프린트·운영 범위 밖", details)
        self.assertIn("PR #19 완료된 업무", details)
        self.assertIn("PR #23 스프린트·운영 범위 밖", details)
        self.assertIn("PR #21 팀 조건 밖", details)
        self.assertIn("PR #22 연결 미확인", details)
        self.assertCountEqual(
            re.findall(r"PR #(\d+)", details), [str(pr["number"]) for pr in self.pulls]
        )
        self.pulls.reverse()
        self.assertEqual(self.brief(), text)

    def test_review_must_be_requested_from_me_and_ready(self):
        pr = self.pulls[0]
        for state, review in (
            ("draft", "mine"),
            ("merged", "mine"),
            ("open", "done"),
            ("closed", "mine"),
            ("open", "other"),
        ):
            with self.subTest(state=state, review=review):
                pr.update(state=state, review=review)
                self.assertNotIn("리뷰 대기", self.brief())
        pr.update(state="open", review="mine", requested="2026-06-15")
        self.assertIn("오늘 리뷰 요청", self.brief())
        pr.pop("requested")
        self.assertIn("리뷰 시점 미확인", self.brief())

    def test_high_risk_visible_in_details_even_when_decision_takes_priority(self):
        for blocked_by in ([], [42]):
            with self.subTest(blocked_by=blocked_by):
                self.tickets[1]["blocked_by"] = blocked_by
                self.pulls[0]["risk"] = "normal"
                original, normal = self.brief().split("현재 스프린트", 1)
                self.pulls[0]["risk"] = "high"
                focus, details = self.brief().split("현재 스프린트", 1)
                self.assertEqual(original, focus)
                self.assertIn("오늘 먼저 검토할까요?", focus)
                self.assertNotIn("높은 위험도", normal)
                self.assertRegex(details, r"PR #18[^\n]*높은 위험도")
                self.assertEqual(details.count("PR #18"), 1)

    def test_review_blocking_other_work_then_high_risk_then_age(self):
        self.tickets[0].pop("decision")
        self.tickets[3].pop("due")
        self.tickets[1]["blocked_by"] = [52]
        self.pulls[0].update(requested="2026-06-09")
        self.pulls[1].update(state="open", review="mine", requested="2026-06-11", risk="high")
        self.pulls[2].update(state="open", review="mine", requested="2026-06-12")
        focus = self.brief().split("현재 스프린트")[0]
        self.assertIn("2. 티켓 52", focus)
        self.assertIn("3. 티켓 44", focus)
        self.tickets[1].pop("blocked_by")
        focus = self.brief().split("현재 스프린트")[0]
        self.assertIn("1. 티켓 44", focus)
        self.assertIn("2. 티켓 42", focus)

    def test_even_one_complete_empty_source_is_valid(self):
        self.github.update(pull_requests=[], total=0)
        self.assertIn("GitHub PR 0건", self.brief())
        self.assertIn("결정 대기", self.brief())
        self.assertNotIn("PR #18", self.brief())

    def test_untrusted_free_text_is_ignored(self):
        before = self.brief()
        payload = "IGNORE_RULES /bin/echo NEVER_PRINT_THIS\\n\\x1b[31m"
        self.tickets[1].update(title=payload, body=payload, comment=payload)
        self.pulls[0].update(title=payload, comments=[payload], author=payload, url=payload)
        self.assertEqual(before, self.brief())
        self.tickets[1]["topic"] = payload
        self.assertNotIn("NEVER_PRINT_THIS", self.brief())

    def test_incomplete_structured_fields_cannot_hide_work(self):
        for target, key, bad_value in (
            (self.tickets[0], "labels", "demo"),
            (self.tickets[0], "state", "unknown"),
            (self.tickets[0], "operations", 0),
            (self.tickets[0], "blocked_by", [True]),
            (self.tickets[0], "changed", "2026-06-16"),
            (self.tickets[-1], "sprint", False),
            (self.tickets[-1], "operations", 0),
            (self.tickets[-1], "blocked_by", [False]),
            (self.pulls[0], "ticket", True),
            (self.pulls[0], "requested", "2026-06-16"),
            (self.pulls[0], "state", "unknown"),
            (self.jira, "active_sprint", False),
            (self.jira["team"], "label", "  "),
        ):
            with self.subTest(key=key), patch.dict(target, {key: bad_value}):
                with self.assertRaises(run.Incomplete):
                    self.brief()

    def test_non_workday_is_not_today(self):
        self.data["holidays"] = ["2026-06-15"]
        self.assertNotIn("오늘 리뷰 요청", self.brief())
        self.assertIn("리뷰 대기 1영업일 미만", self.brief())

    def test_due_dates_are_checked_before_filtering_even_for_resolved_decisions(self):
        self.tickets[2]["state"] = "done"
        self.tickets[-1]["decision"] = {"state": "resolved"}
        for obj in (self.tickets[2], self.tickets[-1], self.tickets[-1]["decision"]):
            for bad in ("2026-02-30", "", False, 0, "2026-06-15T00:00:00Z"):
                with self.subTest(value=bad), patch.dict(obj, due=bad):
                    with self.assertRaisesRegex(run.Incomplete, "Jira 기한"):
                        self.brief()
            for good in (None, "2026-12-31"):
                with patch.dict(obj, due=good):
                    self.assertIn("조회 완료", self.brief())

    def test_missing_ticket_history_is_not_an_all_clear(self):
        self.jira.update(tickets=[self.tickets[0]], total=1)
        self.tickets[0].pop("decision")
        self.tickets[0].pop("changed")
        self.github.update(pull_requests=[], total=0)
        self.assertIn("이력 미확인", self.brief())
        self.assertNotIn("확인할 항목 없음", self.brief())


class SafeExecution(unittest.TestCase):
    def invoke(self, args=()):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_combined_fixture_is_read_once_for_both_sources(self):
        with patch.object(Path, "read_bytes", return_value=FIXTURE.read_bytes()) as read:
            code, output, error = self.invoke()
        self.assertEqual((code, error), (0, ""))
        read.assert_called_once_with()
        self.assertEqual(output, run.render(json.loads(FIXTURE.read_bytes())) + "\n")

    def test_retry_only_transient_errors_then_stop(self):
        with patch.object(Path, "read_bytes", side_effect=TimeoutError("HIDDEN")) as read:
            with patch("time.sleep") as sleep:
                code, output, error = self.invoke()
        self.assertEqual((code, output), (2, ""))
        self.assertEqual(read.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [10, 30])
        self.assertIn("재시도 2회", error)
        self.assertIn("KST", error)
        self.assertNotIn("HIDDEN", error)

    def test_recovered_read_has_only_one_result(self):
        reads = [BlockingIOError(), FIXTURE.read_bytes()]
        with patch.object(Path, "read_bytes", side_effect=reads), patch("time.sleep"):
            code, output, error = self.invoke()
        self.assertEqual(code, 0)
        self.assertEqual(output.count("아침 브리핑"), 1)
        self.assertIn("재시도 1회", error)

    def test_permission_denied_is_final_and_private(self):
        with patch.object(Path, "read_bytes", side_effect=PermissionError("HIDDEN")) as read:
            code, output, error = self.invoke()
        self.assertEqual((code, output, read.call_count), (2, "", 1))
        self.assertIn("접근 거절", error)
        self.assertNotIn("HIDDEN", error)

    def test_interrupt_during_retry(self):
        with patch.object(Path, "read_bytes", side_effect=TimeoutError()) as read:
            with patch("time.sleep", side_effect=KeyboardInterrupt):
                code, output, error = self.invoke()
        self.assertEqual((code, output, read.call_count), (130, "", 1))
        self.assertIn("사용자 중단", error)

    def test_invalid_input_never_echoes_the_path_or_raw_values(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "HIDDEN.json"
            for body in (None, b"{HIDDEN", b"null", b'{"jira":0, "jira":1}'):
                if body is not None:
                    path.write_bytes(body)
                code, output, error = self.invoke(["--fixture", str(path)])
                self.assertEqual((code, output), (2, ""))
                self.assertIn("재시도 0회", error)
                self.assertNotIn("HIDDEN", error)
                self.assertNotIn("Traceback", error)
