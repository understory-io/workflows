"""test-report's counts line: the total time reaches the job summary, the check run and the PR comment.

Run: python3 -m unittest discover -s test -p 'test_report.py'
"""

import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

ACTION = os.path.join(os.path.dirname(__file__), "..", ".github", "actions", "test-report")
SHA = "a" * 40


def junit(suites):
    return '<?xml version="1.0"?>\n<testsuites>\n' + suites + "\n</testsuites>\n"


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

    def published(self):
        [check] = [body for path, body in GitHub.posted if path.endswith("/check-runs")]
        [comment] = [body for path, body in GitHub.posted if path.endswith("/comments")]
        return check, comment

    def test_the_sum_of_case_times_when_the_suite_has_no_time(self):
        summary = self.run_report(junit(f'<testsuite name="a">{case("adds", 0.25)}{case("later", 1.5)}</testsuite>'))
        check, comment = self.published()
        self.assertIn("2 tests passed in 1.8s.", summary)
        self.assertEqual(check["output"]["title"], "2 tests passed in 1.8s.")
        self.assertIn("2 tests passed in 1.8s.", check["output"]["summary"])
        self.assertIn("2 tests passed in 1.8s.", comment["body"])

    def test_the_suite_time_wins_over_the_sum_of_cases(self):
        # Parallel tests overlap, so their times add up to more than the run took.
        xml = junit(f'<testsuite name="a" time="2.5">{case("adds", 2)}{case("later", 2)}</testsuite>')
        summary = self.run_report(xml)
        self.assertIn("2 tests passed in 2.5s.", summary)

    def test_suites_add_up_and_nested_ones_count_once(self):
        xml = junit(
            f'<testsuite name="outer" time="10"><testsuite name="a" time="1.5">{case("adds", 1)}</testsuite>'
            f'<testsuite name="b" time="2">{case("later", 1)}</testsuite></testsuite>'
        )
        self.assertIn("2 tests passed in 3.5s.", self.run_report(xml))

    def test_a_suite_without_time_falls_back_to_the_cases(self):
        xml = junit(
            f'<testsuite name="a" time="9">{case("adds", 1)}</testsuite>'
            f'<testsuite name="b">{case("later", 2)}</testsuite>'
        )
        self.assertIn("2 tests passed in 3.0s.", self.run_report(xml))

    def test_a_failure_line_carries_the_time_and_minutes_are_split_out(self):
        xml = junit(f'<testsuite name="a" time="75">{case("adds", 1)}{case("breaks", 1, "<failure>no</failure>")}</testsuite>')
        summary = self.run_report(xml)
        check, comment = self.published()
        self.assertIn("1 of 2 tests failed in 1m 15s.", summary)
        self.assertEqual(check["output"]["title"], "1 of 2 tests failed in 1m 15s.")
        self.assertIn("1 of 2 tests failed in 1m 15s.", comment["body"])

    def test_no_recorded_time_leaves_the_duration_out(self):
        summary = self.run_report(junit(f'<testsuite name="a">{case("adds", 0)}</testsuite>'))
        self.assertIn("1 tests passed.", summary)
        self.assertNotIn(" in ", summary.split("\n\n")[2])


if __name__ == "__main__":
    unittest.main()
