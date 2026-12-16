"""test-report's counts line: the total time reaches the job summary, the check run and the PR comment.

Run: python3 -m unittest discover -s test -p 'test_report.py'
"""

import http.server
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

ACTION = os.path.join(os.path.dirname(__file__), "..", ".github", "actions", "test-report")
SHA = "a" * 40

spec = importlib.util.spec_from_file_location("report", os.path.join(ACTION, "report.py"))
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def junit(suites, time=""):
    return f'<?xml version="1.0"?>\n<testsuites{time}>\n' + suites + "\n</testsuites>\n"


def case(name, secs, problem=""):
    return f'<testcase classname="a.spec.ts" name="{name}" time="{secs}">{problem}</testcase>'


class GitHub(http.server.BaseHTTPRequestHandler):
    """Just enough of the API for report.py to publish a check run and a PR comment."""

    posted = []

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200, {"head": {"sha": SHA}} if "/pulls/" in self.path else [])

    def do_POST(self):
        GitHub.posted.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.reply(201, {"id": 1})

    def log_message(self, *args):
        pass


class Report(unittest.TestCase):
    def setUp(self):
        GitHub.posted = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def run_report(self, xml):
        path = os.path.join(self.tmp.name, "junit.xml")
        with open(path, "w") as f:
            f.write(xml)
        summary = os.path.join(self.tmp.name, "summary.md")
        env = {
            "PATH": os.environ["PATH"],
            "GITHUB_REPOSITORY": "understory-io/storefront",
            "GITHUB_WORKSPACE": self.tmp.name,
            "GITHUB_STEP_SUMMARY": summary,
            "GITHUB_OUTPUT": os.path.join(self.tmp.name, "output"),
            "GITHUB_API_URL": f"http://127.0.0.1:{self.server.server_port}",
            "HEAD_SHA": SHA,
            "PR": "7",
            "TOKEN": "t",
            "TITLE": "Tests",
            "WORK_DIR": self.tmp.name,
            "JUNIT_PATH": path,
        }
        subprocess.run([sys.executable, "-I", os.path.join(ACTION, "report.py")], env=env, check=True,
                       capture_output=True)
        with open(summary) as f:
            return f.read()

    def assert_everywhere(self, summary, text):
        """The counts line is the same in the job summary, the check run and the PR comment."""
        check, comment = self.published()
        self.assertIn(text, summary)
        self.assertEqual(check["output"]["title"], text)
        self.assertIn(text, check["output"]["summary"])
        self.assertIn(text, comment["body"])

    def published(self):
        [check] = [body for path, body in GitHub.posted if path.endswith("/check-runs")]
        [comment] = [body for path, body in GitHub.posted if path.endswith("/comments")]
        return check, comment

    def test_the_sum_of_case_times_when_the_suite_has_no_time(self):
        summary = self.run_report(junit(f'<testsuite name="a">{case("adds", 0.25)}{case("later", 1.5)}</testsuite>'))
        self.assert_everywhere(summary, "2 tests passed in 1.8s.")

    def test_the_suite_time_wins_over_the_sum_of_cases(self):
        # Parallel tests overlap, so their times add up to more than the run took.
        xml = junit(f'<testsuite name="a" time="2.5">{case("adds", 2)}{case("later", 2)}</testsuite>')
        self.assert_everywhere(self.run_report(xml), "2 tests passed in 2.5s.")

    def test_suites_add_up_and_nested_ones_count_once(self):
        xml = junit(
            f'<testsuite name="outer" time="10"><testsuite name="a" time="1.5">{case("adds", 1)}</testsuite>'
            f'<testsuite name="b" time="2">{case("later", 1)}</testsuite></testsuite>'
        )
        self.assert_everywhere(self.run_report(xml), "2 tests passed in 3.5s.")

    def test_the_time_of_the_whole_run_wins_over_its_suites(self):
        # vitest times the run; its files run in parallel workers, so the suites add up to more.
        xml = junit(
            f'<testsuite name="a" time="3">{case("adds", 3)}</testsuite><testsuite name="b" time="3">{case("later", 3)}</testsuite>',
            time=' time="3.4"',
        )
        self.assert_everywhere(self.run_report(xml), "2 tests passed in 3.4s.")

    def test_a_suite_without_time_falls_back_to_the_cases(self):
        xml = junit(
            f'<testsuite name="a" time="9">{case("adds", 1)}</testsuite>'
            f'<testsuite name="b">{case("later", 2)}</testsuite>'
        )
        self.assert_everywhere(self.run_report(xml), "2 tests passed in 3.0s.")

    def test_a_time_that_is_not_a_finite_number_counts_as_missing(self):
        for bad in ("", "1,5", "nan", "inf", "1e999", "-5"):
            with self.subTest(bad=bad):
                GitHub.posted = []
                xml = junit(
                    f'<testsuite name="a" time="10">{case("adds", 1)}</testsuite>'
                    f'<testsuite name="b" time="{bad}">{case("later", 2)}</testsuite>'
                )
                self.assert_everywhere(self.run_report(xml), "2 tests passed in 3.0s.")

    def test_a_case_time_that_is_not_a_finite_number_does_not_crash_the_report(self):
        summary = self.run_report(junit(f'<testsuite name="a">{case("adds", "inf")}{case("later", "nan")}</testsuite>'))
        self.assertIn("2 tests passed.", summary)

    def test_a_failure_line_carries_the_time_and_minutes_are_split_out(self):
        xml = junit(f'<testsuite name="a" time="75">{case("adds", 1)}{case("breaks", 1, "<failure>no</failure>")}</testsuite>')
        self.assert_everywhere(self.run_report(xml), "1 of 2 tests failed in 1m 15s.")

    def test_no_recorded_time_leaves_the_duration_out(self):
        summary = self.run_report(junit(f'<testsuite name="a">{case("adds", 0)}</testsuite>'))
        self.assert_everywhere(summary, "1 tests passed.")
        check, _ = self.published()
        self.assertNotIn(" in ", check["output"]["title"])


class Wording(unittest.TestCase):
    def test_a_duration_rounds_before_it_picks_its_unit(self):
        for secs, text in ((0.0004, "0ms"), (0.9996, "1.0s"), (1.75, "1.8s"), (59.96, "1m 0s"), (119.7, "2m 0s"), (75, "1m 15s")):
            self.assertEqual(report.duration(secs), text, secs)

    def test_failures_whose_passing_tests_arent_listed_carry_the_time_too(self):
        self.assertEqual(
            report.counts_line(0, 2, 0, True, 12.5),
            "2 tests failed in 12.5s. Passing tests aren't listed: Go lists them only with `go test -v`.",
        )
        self.assertEqual(report.counts_line(3, 1, 1, False, 0.0), "1 of 3 tests failed. 1 skipped.")


if __name__ == "__main__":
    unittest.main()
