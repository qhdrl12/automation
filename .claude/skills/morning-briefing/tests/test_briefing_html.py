import json
import re
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts import briefing_html as dashboard
from scripts import briefing_inputs as inputs

SAMPLE = Path(__file__).resolve().parents[1] / "assets/examples/dashboard.json"


def scenario(name):
    data = json.loads(SAMPLE.read_bytes())
    jira, github = data["jira"], data["github"]
    tasks, prs = jira["tickets"], github["pull_requests"]
    if name == "normal":
        return data
    data.pop("previous")
    if name == "volume":
        for number in range(100, 141):
            tasks.append(dict(tasks[2], id=number))
        for number in range(101, 116):
            prs.append(dict(prs[0], number=number, ticket=100 + number % 5, risk="high"))
    elif name == "incident":
        tasks[-2].update(incident=True)
    elif name == "decisions":
        for number in range(101, 106):
            tasks.append(dict(tasks[2], id=number, decision={"state": "pending"}))
    elif name == "operations":
        operational = tasks[-2]
        for number in range(101, 111):
            tasks.append(dict(operational, id=number))
    elif name == "quiet":
        for task in tasks:
            task["state"] = "done"
        for pr in prs:
            pr["state"] = "merged"
        jira["meetings"] = []
    elif name == "failed":
        github["complete"] = False
    else:
        raise ValueError(name)
    jira["total"], github["total"] = len(tasks), len(prs)
    return data


class Dashboard(unittest.TestCase):
    def test_cancel_during_retry_preserves_last_good_report(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "dashboard.html"
            output.write_text("previous")
            err = StringIO()
            with (
                patch.object(inputs, "read_data", side_effect=TimeoutError),
                patch("time.sleep", side_effect=KeyboardInterrupt),
                redirect_stderr(err),
            ):
                self.assertEqual(dashboard.main(SAMPLE, output), 130)
            self.assertEqual(output.read_text(), "previous")
            self.assertIn("사용자 중단", err.getvalue())

    def test_publish_failure_reports_output_error_without_overwriting_or_leaking(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "dashboard.html"
            output.write_text("previous")
            out, err = StringIO(), StringIO()
            with (
                patch.object(Path, "replace", side_effect=PermissionError("HIDDEN")) as replace,
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                self.assertEqual(dashboard.main(SAMPLE, output), 2)
            self.assertIn("HTML 저장 실패", err.getvalue())
            self.assertIn("출력 경로", err.getvalue())
            self.assertNotIn("HIDDEN", err.getvalue())
            self.assertNotIn("입력 형식", err.getvalue())
            self.assertEqual(out.getvalue(), "")
            self.assertEqual(output.read_text(), "previous")
            self.assertEqual(replace.call_count, 1)
            self.assertEqual(list(Path(temp).iterdir()), [output])

    def test_report_link_matches_actual_output_from_subdirectory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            child = root / "subdir"
            child.mkdir()
            output = root / "보고서 (예시) #1.html"
            out = StringIO()
            with chdir(child), redirect_stdout(out):
                self.assertEqual(dashboard.main(SAMPLE, output), 0)
            self.assertTrue(output.is_file())
            self.assertEqual(out.getvalue().splitlines()[-1], f"HTML · {output.as_uri()}")

    def test_text_and_dashboard_explain_different_completed_ticket_counts(self):
        sample = scenario("normal")
        for extra_open, expected in ((False, 7), (True, 8)):
            if extra_open:
                sample["github"]["pull_requests"][2]["ticket"] = 45
            with self.subTest(extra_open=extra_open):
                text = dashboard.run.render(sample)
                self.assertIn("팀 조건 일치 9건", text)
                self.assertIn(f"텍스트 목록 {expected}건", text)
                self.assertIn("열린 PR이나 초안이 없는 완료 업무 제외", text)
                self.assertIn("HTML 목록 9건 · 완료 포함", dashboard.render(sample))

    def test_existing_review_entering_sprint_is_not_a_new_request(self):
        data = scenario("normal")
        data["previous"]["jira"]["tickets"][2]["sprint"] = 7
        for day in (data, data["previous"]):
            day["github"]["pull_requests"][1].update(
                state="open", review="mine", requested="2026-06-12"
            )
        html = dashboard.render(data)
        self.assertNotIn("PR #19 리뷰 요청", html)
        self.assertIn('data-review="19"', html)
        self.assertIn("티켓 44 비교 범위에 추가", html)
        self.assertNotIn("비교 범위에서 빠진 PR", html)
        data["previous"]["github"]["pull_requests"][1]["review"] = "other"
        self.assertIn("PR #19 리뷰 요청", dashboard.render(data))

    def page(self, name):
        return dashboard.render(scenario(name))

    def test_regular_day(self):
        html = self.page("normal")
        self.assertIn("2 / 8", html)
        self.assertIn("실습 준비 완료", html)
        self.assertIn("달성 주의", html)
        self.assertIn("티켓 45 완료", html)
        self.assertIn("PR #21 리뷰 요청", html)
        self.assertIn("티켓 46 결정 대기", html)
        self.assertIn("10:00", html)
        self.assertIn("14:00", html)
        self.assertEqual(re.findall('data-review="(\\d+)"', html), ["18", "21", "22"])
        self.assertEqual(re.findall('data-decision="(\\d+)"', html), ["42", "46"])
        self.assertEqual(html, self.page("normal"))

    def test_fifty_tickets_twenty_prs(self):
        html = self.page("volume")
        self.assertEqual(len(set(re.findall('data-ticket="(\\d+)"', html))), 50)
        self.assertEqual(len(set(re.findall('data-pull="(\\d+)"', html))), 20)
        self.assertEqual(html.count('data-review="'), 18)
        self.assertIn("높은 위험도 16건", html)

    def test_incident_overrides_decisions(self):
        html = self.page("incident")
        self.assertIn('data-first="51"', html)
        self.assertIn("긴급 장애", html)
        self.assertEqual(html.count('data-decision="'), 2)

    def test_seven_decisions(self):
        html = self.page("decisions")
        self.assertEqual(html.count('data-decision="'), 7)
        self.assertIn("나머지 4건", html)
        self.assertEqual(html.count('data-focus="'), 3)

    def test_operational_surge_counts_a_dual_ticket_once(self):
        html = self.page("operations")
        self.assertEqual(html.count('data-ticket="52"'), 1)
        self.assertEqual(html.count('class="ops"'), 12)
        self.assertIn("2 / 8", html)
        self.assertIn("운영과 중복 1건", html)

    def test_quiet_day(self):
        html = self.page("quiet")
        self.assertIn("우선 조치 없음", html)
        self.assertIn("8 / 8", html)
        self.assertIn("목표 업무 완료", html)
        self.assertIn("등록된 회의 없음", html)
        self.assertNotIn('data-focus="', html)
        self.assertNotIn("AI 제안", html)

    def test_partial_failure_replaces_old_dashboard_and_stops(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample, page = root / "case.json", root / "dashboard.html"
            for key in ("jira", "github"):
                with self.subTest(key=key):
                    page.write_text(self.page("normal"))
                    data = scenario("normal")
                    data[key]["complete"] = False
                    sample.write_text(json.dumps(data))
                    out, err = StringIO(), StringIO()
                    with redirect_stdout(out), redirect_stderr(err):
                        self.assertEqual(dashboard.main(sample, page), 2)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("조회 미완료", err.getvalue())
                    html = page.read_text()
                    self.assertIn("브리핑 중단", html)
                    for stale in ("조회 완료", "PR #18", "우선 조치 없음", "티켓 42"):
                        self.assertNotIn(stale, html)

    def test_optional_evidence_is_not_invented(self):
        html = dashboard.render(json.loads((SAMPLE.parent / "morning.json").read_bytes()))
        for label in ("목표 미확인", "전날 자료 미확인", "일정 미확인"):
            self.assertIn(label, html)
        data = scenario("normal")
        data["previous"]["github"]["complete"] = False
        self.assertIn("전날 자료 미확인", dashboard.render(data))

    def test_untrusted_strings_never_reach_the_document(self):
        data = scenario("normal")
        before = dashboard.render(data)
        marker = "<script>alert(1)</script>"
        data["jira"]["meetings"][0]["title"] = marker
        data["jira"]["goal"]["notes"] = marker
        data["jira"]["tickets"][0].update(title=marker, description=marker)
        data["github"]["pull_requests"][0]["comments"] = [marker]
        self.assertEqual(dashboard.render(data), before)
        self.assertNotIn("<script", before)
        self.assertNotIn("https://", before)

    def test_changes_cover_blockers_review_release_and_departures(self):
        data = scenario("normal")
        data["jira"]["tickets"][0]["state"] = "done"
        data["github"]["pull_requests"][0]["review"] = "done"
        data["github"]["pull_requests"].pop()
        data["github"]["total"] -= 1
        html = dashboard.render(data)
        for label in ("티켓 43 차단 해소", "PR #18 리뷰 대기 해제", "비교 범위에서 빠진 PR 1건"):
            self.assertIn(label, html)
        data["previous"]["jira"]["team"]["match"] = "any"
        self.assertIn("전날 자료 미확인", dashboard.render(data))

    def test_multiple_urgent_and_older_prs_do_not_disappear(self):
        data = scenario("normal")
        for task in data["jira"]["tickets"][:4]:
            task.update(incident=True, state="active")
        html = dashboard.render(data)
        self.assertIn("긴급 장애 4건", html)
        self.assertIn("PR #21", html.split('class="alertline"')[1].split("</p>")[0])
        self.assertEqual(html.count('data-focus="'), 3)

    def test_meetings_require_a_known_team_ticket_and_kst(self):
        data = scenario("normal")
        meetings = data["jira"]["meetings"]
        meetings.append(dict(meetings[0], at="2026-06-16T19:00:00+09:00"))
        self.assertNotIn("19:00", dashboard.render(data))
        for fields in (dict(at="2026-06-15T10:00:00Z"), dict(ticket=12345)):
            meetings[0].update(fields)
            with self.assertRaises(inputs.Incomplete):
                dashboard.render(data)
            meetings[0] = scenario("normal")["jira"]["meetings"][0]

    def test_report_does_not_write_through_output_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "keep"
            original.write_text("original")
            output = Path(tmp) / "dashboard.html"
            output.symlink_to(original)
            with redirect_stderr(StringIO()), redirect_stdout(StringIO()):
                self.assertEqual(dashboard.main(SAMPLE, output), 2)
            self.assertEqual(original.read_text(), "original")

    def test_missing_blocker_never_claims_resolution(self):
        data = scenario("normal")
        data["jira"]["tickets"].pop(0)
        data["jira"]["total"] -= 1
        data["jira"]["goal"]["tickets"].remove(42)
        html = dashboard.render(data)
        self.assertIn("선행 관계 미확인", html)
        self.assertNotIn("티켓 43 차단 해소", html)

    def test_excluded_pr_does_not_leak_through_previous_comparison(self):
        data = scenario("normal")
        for day in (data, data["previous"]):
            day["jira"]["tickets"][2]["sprint"] = 7
        data["github"]["pull_requests"][1].update(state="open", review="mine")
        html = dashboard.render(data)
        self.assertIn("PR #19 스프린트·운영 범위 밖", html)
        self.assertNotIn("PR #19 리뷰 요청", html)

    def test_high_risk_breaks_a_tie_between_two_blocking_reviews(self):
        data = scenario("normal")
        data["jira"]["tickets"][1]["blocked_by"] = [42, 47]
        self.assertEqual(
            re.findall('data-review="(\\d+)"', dashboard.render(data)), ["21", "18", "22"]
        )

    def test_invalid_and_mixed_data_stop(self):
        for section, field, value in (
            ("jira", "environment", "other"),
            ("github", "as_of", "2026-06-14T09:00:00+09:00"),
        ):
            data = scenario("normal")
            data[section][field] = value
            with self.assertRaises(inputs.Incomplete):
                dashboard.render(data)
        data = scenario("normal")
        data["jira"]["tickets"].append(deepcopy(data["jira"]["tickets"][0]))
        data["jira"]["tickets"][-1]["incident"] = True
        with self.assertRaisesRegex(inputs.Incomplete, "중복"):
            dashboard.render(data)

    def test_decision_guidance_respects_checks_and_dependents(self):
        d = scenario("normal")
        self.assertIn("후속 업무가 있어 오늘 검토", dashboard.render(d))
        d["github"]["pull_requests"][0]["checks"] = "failure"
        self.assertIn("검사 실패부터 확인", dashboard.render(d))
        self.assertNotIn("후속 업무가 있어 오늘 검토", dashboard.render(d))
        self.assertIn("검사 실패부터 확인", dashboard.run.render(d))

    def test_unknown_choice_is_not_invented(self):
        d = scenario("decisions")
        page = dashboard.render(d)
        self.assertIn("선택지 확인 필요", page)
        self.assertIn("결정 근거부터 확인", page)
