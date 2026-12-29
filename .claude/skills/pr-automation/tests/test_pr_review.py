import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/pr_review.py"


class CommandTests(unittest.TestCase):
    def test_prepare_requires_explicit_target(self):
        run = subprocess.run(
            [sys.executable, "-IB", str(SCRIPT), "prepare"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        self.assertEqual(run.returncode, 2)
        self.assertIn("--repo", run.stderr)
        self.assertIn("--pr", run.stderr)


class PacketTests(unittest.TestCase):
    def setUp(self):
        from scripts import pr_review

        self.review = pr_review
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.git("init", "-q")
        self.git("commit", "--allow-empty", "-qm", "private base note")
        self.base = self.git("rev-parse", "HEAD")
        self.head = self.commit("a.py", "print('source')\n")
        self.latest = self.commit("a.py", "print('later code')\n")
        self.target = ("owner/project", 17)

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test" + "@" + "example.invalid",
                *args,
            ],
            cwd=self.repo,
            text=True,
        ).strip()

    def commit(self, name, text):
        (self.repo / name).write_text(text, encoding="utf-8")
        self.git("add", "--", name)
        self.git("commit", "-qm", "private change note")
        return self.git("rev-parse", "HEAD")

    def packet(self, rev=None):
        with patch.object(
            self.review, "remote", return_value=(self.base, self.latest, [self.head, self.latest])
        ):
            return self.review.prepare(self.repo, *self.target, rev)

    def test_historical_snapshot_excludes_later_code_and_repository_metadata(self):
        (self.repo / "untracked").write_text("local notes")
        bundle = self.packet(self.head)
        self.assertEqual(bundle["revision"], self.head)
        text = self.review.prompt(bundle, "contract", "trial")
        self.assertIn("print('source')", text)
        for forbidden in (
            "later code",
            "local notes",
            "private change note",
            self.head,
            self.latest,
            "owner/project",
            "private base note",
        ):
            self.assertNotIn(forbidden, text)
        self.assertIn("later code", self.review.prompt(self.packet(), "contract", "trial"))

    def test_not_a_pr_commit_is_refused(self):
        with self.assertRaises(self.review.Stop):
            self.packet(self.base)

    def test_context_uses_only_selected_commit_and_cannot_be_a_finding_anchor(self):
        code = "def helper(value):\n    return value * 7\n" + "\n" * 14
        self.base = self.commit("a.py", code + "def render(x):\n    return x\n")
        self.latest = self.commit("a.py", code + "def render(x):\n    return helper(x)\n")
        (self.repo / "a.py").write_text("raise Exception('working tree')")
        packet = self.packet()
        self.assertIn("context", packet)
        support = json.dumps(packet["context"])
        self.assertIn("value * 7", support)
        self.assertNotIn("working tree", support)
        self.assertNotIn("value * 7", self.review.prompt(packet, "flow", "trial"))
        self.assertNotIn("R2", packet["files"][0]["targets"])
        self.assertEqual(self.packet(), packet)

    def test_context_keeps_both_ends_of_multiline_expressions_at_window_edges(self):
        leading = "before = (\n    original\n    if configured\n    else fallback\n)\n"
        trailing = "after = (\n    active\n    if allowed\n    else alternative\n)\n"
        code = leading + "\n" * 15 + "limit = 1\n" + "\n" * 15 + trailing + "unrelated = 3\n"
        self.base = self.commit("a.py", code)
        self.latest = self.commit("a.py", code.replace("limit = 1", "limit = 2"))
        packet = self.packet()
        self.assertEqual(packet["files"][0]["targets"], ["L21", "R21"])
        context = packet["context"]
        lines = [line for section in context["snippets"] for line in section["lines"]]
        self.assertIn("1 before = (", lines)
        self.assertIn("40     else alternative", lines)
        self.assertIn("41 )", lines)
        self.assertNotIn("42 unrelated = 3", lines)
        self.assertEqual(len(lines), len(set(lines)))
        self.assertFalse(context["gaps"])

    def test_oversized_multiline_statement_is_marked_partial(self):
        code = "limit = 1\n" + "\n" * 15 + "values = [\n" + "    0,\n" * 60 + "    71,\n]\n"
        self.base = self.commit("a.py", code)
        self.latest = self.commit("a.py", code.replace("limit = 1", "limit = 2"))
        context = self.packet()["context"]
        self.assertIn("긴 구문 일부 발췌", context["gaps"])
        self.assertNotIn("71,", json.dumps(context["snippets"]))

    def test_window_includes_condition_delimiters_but_not_the_unrelated_body(self):
        for keyword, start in (("if", 19), ("while", 17)):
            with self.subTest(keyword=keyword):
                code = "limit = 1\n" + "\n" * (start - 2)
                code += f"{keyword} (\n    ok\n    and valid\n):\n    unrelated()\n"
                self.base = self.commit("a.py", code)
                self.latest = self.commit("a.py", code.replace("limit = 1", "limit = 2"))
                context = self.packet()["context"]
                lines = [line for section in context["snippets"] for line in section["lines"]]
                self.assertIn(f"{start + 3} ):", lines)
                self.assertNotIn(f"{start + 4}     unrelated()", lines)
                self.assertFalse(context["gaps"])

    def test_context_includes_an_imported_helper_but_not_unrelated_files(self):
        self.commit("other.py", "def double(x):\n    return 'wrong module'\n")
        self.base = self.commit("helpers.py", "def double(x):\n    return x + x\n")
        self.latest = self.commit("a.py", "from helpers import double\nprint(double(8))\n")
        packet = self.packet()
        self.assertIn("context", packet)
        support = json.dumps(packet["context"])
        self.assertIn("x + x", support)
        self.assertNotIn("wrong module", support)
        self.assertLessEqual(len(support.encode()), 45_000)

    def test_relative_import_collects_sibling_definition_from_selected_commit(self):
        (self.repo / "pkg").mkdir()
        self.commit("helper.py", "def scale(value):\n    return 'wrong scope'\n")
        self.base = self.commit("pkg/helper.py", "def scale(value):\n    return value * 7\n")
        self.latest = self.commit("pkg/use.py", "from . import helper\nprint(helper.scale(3))\n")
        (self.repo / "pkg/helper.py").write_text("def scale(value):\n    return 'local copy'\n")
        context = self.packet()["context"]
        self.assertIn("value * 7", json.dumps(context["snippets"]))
        self.assertNotIn("wrong scope", json.dumps(context))
        self.assertNotIn("local copy", json.dumps(context))
        self.assertFalse(context["gaps"])

    def test_from_import_alias_finds_original_function_in_src_layout(self):
        (self.repo / "src/pkg").mkdir(parents=True)
        self.base = self.commit("src/pkg/mod.py", "def scale(value):\n    return value * 11\n")
        self.latest = self.commit("a.py", "from pkg.mod import scale as s\nprint(s(4))\n")
        context = self.packet()["context"]
        self.assertIn("value * 11", json.dumps(context["snippets"]))
        self.assertFalse(context["gaps"])

    def test_unresolved_relative_target_reports_a_gap(self):
        (self.repo / "pkg").mkdir()
        self.base = self.commit("pkg/helper.py", "def unrelated():\n    return 1\n")
        for module in ("missing", "helper"):
            with self.subTest(module=module):
                self.latest = self.commit(
                    "pkg/use.py", f"from . import {module} as h\nprint(h.unknown())\n"
                )
                context = self.packet()["context"]
                self.assertTrue(context["gaps"])
                self.assertFalse(context["snippets"])

    def test_import_only_change_follows_unchanged_usage(self):
        (self.repo / "pkg").mkdir()
        self.commit("pkg/helpers.py", "async def adjust(x):\n    return x + 13\n")
        for original, replacement, call in (
            ("from . import legacy as h", "from . import helpers as h", "h.adjust(2)"),
            ("from .legacy import adjust as fn", "from .helpers import adjust as fn", "fn(2)"),
        ):
            with self.subTest(replacement=replacement):
                self.base = self.commit("pkg/use.py", f"{original}\n{call}\n")
                self.latest = self.commit("pkg/use.py", f"{replacement}\n{call}\n")
                packet = self.packet()
                self.assertEqual(packet["files"][0]["targets"], ["L1", "R1"])
                self.assertIn("x + 13", json.dumps(packet["context"]["snippets"]))

    def test_sibling_attribute_does_not_match_unrelated_method_or_nested_function(self):
        (self.repo / "pkg").mkdir()
        self.base = self.commit(
            "pkg/helpers.py",
            "class Other:\n    def adjust(self): return 0\n"
            "def outer():\n    def adjust(): return 1\n",
        )
        self.latest = self.commit("pkg/use.py", "from . import helpers\nhelpers.adjust()\n")
        context = self.packet()["context"]
        self.assertEqual(context["snippets"], [])
        self.assertTrue(context["gaps"])

    def test_local_alias_does_not_select_same_named_unrelated_function(self):
        self.base = self.commit(
            "helpers.py", "def scale(x): return x + 7\ndef s(x): return 'unrelated'\n"
        )
        self.latest = self.commit("a.py", "from helpers import scale as s\nprint(s(1))\n")
        snippets = json.dumps(self.packet()["context"]["snippets"])
        self.assertIn("x + 7", snippets)
        self.assertNotIn("unrelated", snippets)

    def test_relative_module_from_repository_root_package(self):
        self.commit("__init__.py", "# root package\n")
        self.base = self.commit("helpers.py", "def scale(x): return x * 19\n")
        self.latest = self.commit("a.py", "from . import helpers as h\nprint(h.scale(2))\n")
        context = self.packet()["context"]
        self.assertIn("x * 19", json.dumps(context["snippets"]))

    def test_second_import_does_not_reintroduce_an_unrelated_alias(self):
        self.base = self.commit(
            "mod.py",
            "def scale(x): return x * 7\ndef lower(x): return x - 1\ndef s(x): return 33\n",
        )
        self.latest = self.commit(
            "a.py", "from mod import scale as s\nfrom mod import lower\nprint(s(lower(1)))\n"
        )
        snippets = json.dumps(self.packet()["context"]["snippets"])
        self.assertIn("return x * 7", snippets)
        self.assertIn("return x - 1", snippets)
        self.assertNotIn("return 33", snippets)

    def test_direct_constructor_selects_only_the_imported_class_method(self):
        self.base = self.commit(
            "helpers.py",
            "class Other:\n    def scale(self, x): return 'wrong class'\n"
            "def scale(x): return 'wrong function'\n"
            "class Client:\n    def scale(self, x): return x * 23\n",
        )
        for binding, receiver in (("Client", "Client"), ("Client as C", "C")):
            with self.subTest(receiver=receiver):
                self.latest = self.commit(
                    "a.py", f"from helpers import {binding}\nprint({receiver}().scale(1))\n"
                )
                context = self.packet()["context"]
                snippets = json.dumps(context["snippets"])
                self.assertIn("x * 23", snippets)
                self.assertNotIn("wrong", snippets)
                self.assertFalse(context["gaps"])

    def test_module_level_control_flow_keeps_conditional_imports_in_scope(self):
        (self.repo / "pkg").mkdir()
        self.base = self.commit(
            "pkg/helpers.py",
            "if True:\n    def scale(x): return x * 29\n"
            "try:\n    async def offset(x): return x + 31\nexcept ImportError:\n    pass\n"
            "class Other:\n    def scale(self, x): return 'wrong class'\n"
            "def wrap():\n    def offset(x): return 'wrong scope'\n",
        )
        for source in (
            "from .helpers import scale as s, offset as o\ns(o(1))\n",
            "from . import helpers as h\nh.scale(h.offset(1))\n",
        ):
            with self.subTest(source=source):
                self.latest = self.commit("pkg/use.py", source)
                context = self.packet()["context"]
                snippets = json.dumps(context["snippets"])
                self.assertIn("x * 29", snippets)
                self.assertIn("x + 31", snippets)
                self.assertNotIn("wrong", snippets)
                self.assertFalse(context["gaps"])

    def test_sensitive_or_symbolic_dependency_is_not_included(self):
        body = "def double(x):\n    return x\n" + "TOKEN" + " = 'do-not-print'\n"
        self.base = self.commit("helpers.py", body)
        self.latest = self.commit("a.py", "from helpers import double\nprint(double(8))\n")
        packet = self.packet()
        self.assertIn("context", packet)
        self.assertNotIn("do-not-print", json.dumps(packet))
        self.assertTrue(packet["context"]["gaps"])

    def test_long_caller_leaves_room_for_other_definitions_and_retains_call_site(self):
        source = (
            "def caller():\n"
            + "    x = 1\n" * 300
            + "    return act()\n"
            + "def utility():\n    return 'secondary'\n"
            + "\n" * 30
            + "def act():\n    return "
        )
        self.base = self.commit("a.py", source + "42\n")
        self.latest = self.commit("a.py", source + "utility()\n")
        context = self.packet()["context"]
        self.assertTrue(context["gaps"])
        content = json.dumps(context)
        self.assertIn("secondary", content)
        self.assertIn("return act()", content)
        self.assertNotIn("336 ", content)

    def test_empty_revision_is_not_an_implicit_latest_request(self):
        with self.assertRaisesRegex(self.review.Stop, "커밋"):
            self.packet("")
        self.assertEqual(self.packet()["revision"], self.latest)

    def test_explicit_old_revision_has_actionable_diagnostic(self):
        directory = self.results(self.head)
        with self.assertRaisesRegex(self.review.Stop, "--historical"):
            self.draft(directory)

    def test_latest_mismatch_stops_before_reading_a_new_unavailable_snapshot(self):
        directory = self.results(self.head)
        with patch.object(self.review, "snapshot", side_effect=AssertionError("unexpected read")):
            with self.assertRaisesRegex(self.review.Stop, "--historical"):
                self.draft(directory)

    def test_empty_files_have_visible_metadata_but_no_line_anchors(self):
        self.latest = self.commit("marker", "")
        added = self.packet()["files"]
        self.assertEqual(len(added), 2)
        marker = next(item for item in added if item["path"] == "marker")
        self.assertEqual(marker["targets"], [])
        self.assertIn("빈 파일 추가", marker["lines"][0])
        self.base = self.latest
        self.git("rm", "-q", "marker")
        self.git("commit", "-qm", "delete marker")
        self.latest = self.git("rev-parse", "HEAD")
        removed = self.packet()["files"][0]
        self.assertIn("빈 파일 삭제", removed["lines"][0])
        self.assertEqual(removed["targets"], [])

    def test_only_empty_files_support_explained_nonapplicability_not_invented_lines(self):
        self.base = self.latest
        self.latest = self.commit("empty.txt", "")
        directory = self.results()
        for role in self.review.ROLES:
            path = directory / (role + ".json")
            data = json.loads(path.read_bytes())
            data["findings"] = []
            for row in data["probes"]:
                row.update(path="empty.txt", line="FILE", status="na", observed="빈 파일")
            path.write_text(json.dumps(data))
        output = self.draft(directory)
        self.assertIn("검토 미완료", output)
        self.assertIn("빈 파일 추가", output)
        data["probes"][0]["status"] = "checked"
        path.write_text(json.dumps(data))
        with self.assertRaises(self.review.Stop):
            self.draft(directory)

    def test_empty_metadata_change_mixed_with_text_still_requires_manual_review(self):
        self.latest = self.commit("py.typed", "")
        directory = self.results()
        output = self.draft(directory)
        self.assertIn("검토 미완료", output)
        self.assertIn("py.typed [빈 파일 추가]", output)
        self.assertIn("수동 확인", output)
        self.assertIn("a.py R1", output)

    def test_environment_coverage_is_required_even_when_the_language_changes(self):
        self.latest = self.commit("sample.rs", "fn example() {}\n")
        bundle = self.packet()
        text = self.review.prompt(bundle, "tests", "sample")
        self.assertIn('"check": "environment"', text)
        self.assertIn("운영체제", text)
        self.assertIn("복구", text)
        directory = self.results()
        path = directory / "tests.json"
        data = json.loads(path.read_bytes())
        data["probes"] = [p for p in data["probes"] if p["check"] != "environment"]
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(self.review.Stop, "tests 점검"):
            self.draft(directory)

    def test_mode_only_is_not_treated_as_empty_file(self):
        self.base = self.latest
        self.git("update-index", "--chmod=+x", "a.py")
        self.git("commit", "-qm", "mode")
        self.latest = self.git("rev-parse", "HEAD")
        with self.assertRaises(self.review.Stop):
            self.packet()

    def test_whitespace_variants_remain_distinct_and_single_line(self):
        samples = ("A B", "A\tB", "A\u00a0B", r"A\tB", "A\nB", "A\rB", "A\u2028B", "A\u2029B")
        rendered = [self.review.safe_text(value) for value in samples]
        self.assertEqual(len(set(rendered)), len(samples))
        self.assertIn(r"A\tB", rendered)
        self.assertIn(r"A\u00a0B", rendered)
        for value in rendered:
            self.assertEqual(value.splitlines(), [value])
        directory = self.results()
        for role, sample in zip(self.review.ROLES, samples[:3], strict=True):
            file = directory / (role + ".json")
            data = json.loads(file.read_bytes())
            data["findings"][0]["scenario"] = sample
            data["probes"][0]["case"] = sample
            file.write_text(json.dumps(data))
        self.assertIn("후보 3건", self.draft(directory))

    def test_blocked_field_reports_only_safe_metadata(self):
        directory = self.results()
        path = directory / "flow.json"
        report = json.loads(path.read_bytes())
        private = "Bearer " + "X" * 14
        report["findings"][0]["effect"] = private
        path.write_text(json.dumps(report))
        with self.assertRaises(self.review.Stop) as raised:
            self.draft(directory)
        message = str(raised.exception)
        self.assertIn("flow.findings[1].effect", message)
        self.assertIn("인증 헤더", message)
        self.assertNotIn(private, message)
        self.assertNotIn("X" * 4, message)

    def test_sensitive_scan_near_size_cap_is_bounded(self):
        code = (
            "from scripts.pr_review import SENSITIVE, MAX_BYTES\n"
            "for unit in ('a', 'a+', '._-', 'b:'):\n"
            "    assert SENSITIVE.search(unit * (MAX_BYTES // len(unit))) is None\n"
        )
        subprocess.run(
            [sys.executable, "-B", "-c", code], cwd=SCRIPT.parents[1], timeout=5, check=True
        )

    def test_sensitive_patterns_still_stop_at_long_delimited_fields(self):
        for text in (
            "a" * 300 + "@" + "example.invalid",
            "scheme+db://" + "name:" + "x:y" + "@server",
            "prefix " + "Bearer " + "w" * 18,
            "Password" + " = " + "y" * 16,
        ):
            with self.assertRaises(self.review.Stop):
                self.review.safe_text(text)

    def test_each_perspective_has_its_own_inspection_contract(self):
        bundle = self.packet()
        prompts = [self.review.prompt(bundle, role, "trial") for role in self.review.ROLES]
        self.assertTrue(all('"probes"' in prompt for prompt in prompts))
        for word in ("보존", "참조", "검증 순서"):
            self.assertEqual(sum(word in prompt for prompt in prompts), 1)

    def test_unrelated_subjects_use_the_same_review_rules(self):
        original = self.packet()
        self.latest = self.commit("different.txt", "arbitrary public text\n")
        another = self.packet()
        for role in self.review.ROLES:
            first = self.review.prompt(original, role, "trial")
            second = self.review.prompt(another, role, "trial")
            self.assertEqual(first.split("--- 검토 자료")[0], second.split("--- 검토 자료")[0])
            self.assertNotIn("arbitrary public text", first)
            self.assertIn("arbitrary public text", second)

    def test_incomplete_or_unsupported_probe_cannot_pass_as_reviewed(self):
        directory = self.results()
        file = directory / "flow.json"
        original = json.loads(file.read_text())
        self.assertIn("probes", original)
        for change in (
            lambda p: p.pop(0),
            lambda p: p.append(p[0]),
            lambda p: p[0].update(line="R404"),
            lambda p: p[0].update(path="wrong.py"),
            lambda p: p[0].update(case=""),
            lambda p: p[0].update(observed=""),
            lambda p: p[0].update(status="invalid"),
            lambda p: p[0].update(check="nonexistent"),
        ):
            report = json.loads(json.dumps(original))
            change(report["probes"])
            file.write_text(json.dumps(report))
            with self.subTest(mutation=change), self.assertRaises(self.review.Stop):
                self.draft(directory)

    def test_partial_coverage_is_explicit_even_when_no_findings(self):
        directory = self.results()
        for role in self.review.ROLES:
            file = directory / (role + ".json")
            report = json.loads(file.read_text())
            self.assertIn("probes", report)
            report["findings"] = []
            report["probes"][0]["status"] = "unknown"
            report["probes"][1]["status"] = "na"
            file.write_text(json.dumps(report))
        output = self.draft(directory)
        self.assertIn("미확인 3건", output)
        self.assertIn("해당 없음 3건", output)
        self.assertIn("검토 미완료", output)

    def test_probe_and_finding_text_are_checked_after_line_formatting(self):
        directory = self.results()
        file = directory / "tests.json"
        original = file.read_text()
        for section, key in (("probes", "observed"), ("findings", "effect")):
            with self.subTest(section=section):
                report = json.loads(original)
                report[section][0][key] = "Bearer" + "\n" + "x" * 12
                file.write_text(json.dumps(report))
                with self.assertRaisesRegex(self.review.Stop, "민감 정보"):
                    self.draft(directory)

    def test_significant_spaces_preserved_in_evidence_and_deduplication(self):
        directory = self.results()
        for index, role in enumerate(self.review.ROLES):
            file = directory / (role + ".json")
            report = json.loads(file.read_text())
            sample = "A  B" if index == 0 else "A B"
            report["probes"][0]["case"] = sample
            report["findings"][0]["scenario"] = sample
            file.write_text(json.dumps(report))
        text = self.draft(directory)
        self.assertIn("후보 2건", text)
        self.assertIn("A  B →", text)

    def test_deleted_and_added_lines_but_not_context_are_valid_targets(self):
        hunk = self.review.changes("demo.py", "same\nold\nend\n", "same\nnew\nend\n")
        self.assertEqual(hunk["targets"], ["L2", "R2"])
        self.assertIn(" 1 same", hunk["lines"])
        self.assertIn("-2 old", hunk["lines"])
        self.assertIn("+2 new", hunk["lines"])

    def test_git_lines_are_lf_delimited_and_retain_the_final_newline_change(self):
        hunk = self.review.changes("x.py", "", "v='a\u2028b'\nsecond()\n")
        self.assertEqual(hunk["targets"], ["R1", "R2"])
        self.assertIn("+2 second()", hunk["lines"])
        changed = self.review.changes("x.py", "a\nb\n", "c\nb")
        self.assertIn("L2", changed["targets"])
        self.assertIn("R2", changed["targets"])
        self.assertTrue(any("No newline" in line for line in changed["lines"]))

    def test_no_partial_review_on_size_limits_or_special_files(self):
        with patch.object(self.review, "MAX_BYTES", 5), self.assertRaises(self.review.Stop):
            self.packet()
        (self.repo / "alias").symlink_to("a.py")
        self.git("add", "alias")
        self.git("commit", "-qm", "alias")
        self.latest = self.git("rev-parse", "HEAD")
        with self.assertRaises(self.review.Stop):
            self.packet()

    def test_no_hidden_mismatch_in_responses(self):
        directory = self.results()
        path = directory / "flow.json"
        for body in ('{"summary":"ok","findings":[],"findings":[]}', '{"summary": "oops"'):
            with self.subTest(body=body):
                path.write_text(body)
                with self.assertRaisesRegex(self.review.Stop, "flow"):
                    self.draft(directory)

    def test_changed_base_stops_even_if_revision_unchanged(self):
        directory = self.results()
        with patch.object(
            self.review, "remote", return_value=(self.head, self.latest, [self.latest])
        ):
            with self.assertRaises(self.review.Stop):
                self.review.draft(self.repo, directory)

    def test_empty_findings_not_a_review_approval(self):
        directory = self.results()
        for role in self.review.ROLES:
            file = directory / (role + ".json")
            report = json.loads(file.read_text())
            report["findings"] = []
            file.write_text(json.dumps(report))
        self.assertIn("후보 0건", self.draft(directory))
        self.assertIn("자동 승인·게시·머지 없음", self.draft(directory))

    def test_wrong_role_or_previous_run_is_rejected(self):
        first, second = self.results(), self.results()
        for source in (first / "tests.json", second / "flow.json"):
            with self.subTest(role=source.name):
                shutil.copyfile(source, first / "flow.json")
                with self.assertRaisesRegex(self.review.Stop, "식별자"):
                    self.draft(first)

    def test_no_partial_packet_for_sensitive_binary_or_unreadable_content(self):
        for body in (
            "hello\x00there",
            "TOKEN" + " = 'do-not-print'",
            "bad\u202etext",
            "Authorization: " + "Bearer " + "x" * 24,
            "postgres://" + "demo:example" + "@localhost/dev",
            "AKIA" + "Z" * 16,
            "test" + "@" + "example.invalid",
        ):
            with self.subTest(body=body):
                self.latest = self.commit("a.py", body)
                with self.assertRaises(self.review.Stop):
                    self.packet()

    def test_key_prefix_inside_an_ordinary_word_is_not_a_secret(self):
        for name in ("task-management-dashboard.py", "risk-assessment-framework.md"):
            with self.subTest(name=name):
                self.latest = self.commit(name, f"See {name}\n")
                self.assertIn(name, [item["path"] for item in self.packet()["files"]])
        key = "sk" + "-" + "z" * 24
        for body in (key, f'"{key}"', f"KEY_{key}", f"x={key}", f"a\\n{key}", f"a\\t{key}"):
            with self.subTest(body=body):
                self.assertTrue(self.review.SENSITIVE.search(body))

    def test_deleting_a_file_differs_from_emptying_it(self):
        self.base = self.latest
        emptied = self.latest = self.commit("a.py", "")
        first = self.packet()
        self.git("rm", "-q", "a.py")
        self.git("commit", "-qm", "delete source")
        self.latest = self.git("rev-parse", "HEAD")
        second = self.packet()
        self.assertNotEqual(emptied, self.latest)
        self.assertEqual(first["files"][0]["targets"], second["files"][0]["targets"])
        self.assertIn("[파일 수정]", self.review.prompt(first, "flow", "trial"))
        self.assertIn("[파일 삭제]", self.review.prompt(second, "flow", "trial"))

    def test_only_projected_read_calls(self):
        with patch.object(
            self.review,
            "command",
            side_effect=[
                f"{self.base} {self.latest} 2 public public",
                f"{self.head}\n{self.latest}\n",
                f"{self.base} {self.latest} 2 public public",
            ],
        ) as call:
            self.assertEqual(
                self.review.remote(*self.target), (self.base, self.latest, [self.head, self.latest])
            )
        for item in call.call_args_list:
            cmd = item.args[0]
            self.assertEqual(cmd[:4], ["gh", "api", "--method", "GET"])
            self.assertIn("--jq", cmd)
            self.assertNotRegex(" ".join(cmd), "comments|reviews|\\.body|message|issues")

    def test_nonpublic_repo_and_incomplete_history_stop(self):
        for visibility, count in (("private", 2), ("public", 3)):
            meta = f"{self.base} {self.latest} {count} {visibility} public"
            with (
                patch.object(
                    self.review,
                    "command",
                    side_effect=[
                        meta,
                        f"{self.head}\n{self.latest}\n",
                        meta,
                    ],
                ),
                self.assertRaises(self.review.Stop),
            ):
                self.review.remote(*self.target)

    def results(self, revision=None):
        bundle = self.packet(revision)
        directory = self.review.save_packet(bundle)
        self.addCleanup(shutil.rmtree, directory)
        issue = dict(
            path="a.py",
            line="R1",
            severity="중간",
            title="결과 오류",
            scenario="입력 예시",
            effect="동작 설명",
            fix="수정안",
            test="확인 방법",
        )
        ids = json.loads((directory / "manifest.json").read_text())["request_ids"]
        for role in self.review.ROLES:
            self.assertIn(ids[role], (directory / (role + ".txt")).read_text())
            probes = [
                dict(
                    check=key,
                    status="checked",
                    path="a.py",
                    line="R1",
                    case="최소 조건",
                    observed="관찰 결과",
                )
                for key in self.review.PROBES[role]
            ]
            obj = {
                "request_id": ids[role],
                "summary": "검토 결과",
                "probes": probes,
                "findings": [issue],
            }
            (directory / (role + ".json")).write_text(json.dumps(obj))
        return directory

    def draft(self, directory, historical=False):
        with patch.object(
            self.review, "remote", return_value=(self.base, self.latest, [self.head, self.latest])
        ):
            return self.review.baseline(self.repo, directory, historical)

    def test_draft_consolidates_identical_reports_and_never_posts(self):
        directory = self.results()
        output = self.draft(directory)
        self.assertIn("초안", output)
        self.assertEqual(output.count("결과 오류"), 1)
        self.assertIn("a.py", output)
        self.assertIn(self.latest, output)
        self.assertEqual(output, self.draft(directory))

    def test_historical_context_must_match_a_reconstructed_legacy_window_exactly(self):
        code = "limit = 1\n" + "\n" * 15 + "data = (\n    foo\n    if ok\n    else bar\n)\n"
        self.base = self.commit("a.py", code)
        self.latest = self.commit("a.py", code.replace("limit = 1", "limit = 2"))
        directory = self.results()
        path = directory / "manifest.json"
        manifest = json.loads(path.read_text())
        section = manifest["context"]["snippets"][-1]
        section["lines"] = [line for line in section["lines"] if int(line.split()[0]) <= 19]
        path.write_text(json.dumps(manifest))
        with self.assertRaises(self.review.Stop):
            self.draft(directory)
        self.assertIn("초안", self.draft(directory, historical=True))
        section["lines"].pop()
        path.write_text(json.dumps(manifest))
        with self.assertRaises(self.review.Stop):
            self.draft(directory, historical=True)

    def test_changed_head_only_allowed_for_explicit_replay(self):
        directory = self.results(self.head)
        with self.assertRaisesRegex(self.review.Stop, "최신"):
            self.draft(directory)
        self.assertIn("과거", self.draft(directory, True))

    def test_modified_or_missing_inputs_are_rejected(self):
        directory = self.results()
        prompt = directory / "flow.txt"
        original = prompt.read_text()
        prompt.write_text(original + "extra answer")
        with self.assertRaises(self.review.Stop):
            self.draft(directory)
        prompt.write_text(original)
        (directory / "tests.json").unlink()
        with self.assertRaises(self.review.Stop):
            self.draft(directory)

    def test_rejects_invented_locations_and_unsafe_replies(self):
        directory = self.results()
        path = directory / "flow.json"
        original = path.read_text()
        for field, value in (
            ("line", "R99"),
            ("path", "another.py"),
            ("test", ""),
            ("severity", "unknown"),
            ("title", "token" + "=secret_value"),
        ):
            data = json.loads(original)
            data["findings"][0][field] = value
            path.write_text(json.dumps(data))
            with self.subTest(field=field), self.assertRaises(self.review.Stop):
                self.draft(directory)
