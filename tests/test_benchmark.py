"""Offline checks for the benchmark itself. No server or model required."""

import hashlib
import json
from collections import Counter
import unittest
from contextlib import redirect_stdout, redirect_stderr
from email import policy
from email.message import EmailMessage
from io import StringIO
from unittest.mock import patch
from urllib.error import HTTPError

import benchmark


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.case = {"id": "test", "message": "Chcę wziąć urlop.\nOd środy.", "department": "kadry"}
        self.response = {"request_id": "abc-123", "status": "sent", "department": "kadry",
                         "recipient": "kadry@example.com", "model": "test", "tool": "send_email"}
        self.mail = EmailMessage(policy=policy.SMTP)
        self.mail["X-Request-ID"] = "abc-123"
        self.mail["Message-ID"] = "<abc-123@router.example.com>"
        self.mail["Subject"] = "[Router] abc-123"
        self.mail["To"] = self.response["recipient"]
        self.mail.set_content(self.case["message"], cte="base64")
        self.count = 1

    def fake_fetch(self, url, payload=None):
        if url == benchmark.API:
            self.assertEqual(payload["message"], self.case["message"])
            if "Reply-To" not in self.mail:
                self.mail["Reply-To"] = payload["email"]
            return json.dumps(self.response).encode()
        if "/search?" in url:
            self.assertIn("abc-123", url)
            return json.dumps({"messages": [{"ID": "1"}] * self.count, "total": 42,
                               "messages_count": self.count}).encode()
        self.assertEqual(url, f"{benchmark.MAILPIT}/message/1/raw")
        return self.mail.as_bytes()

    def check_case(self):
        with patch.object(benchmark, "fetch", self.fake_fetch):
            return benchmark.run_case(self.case)

    def test_holdout061_is_frozen_balanced_and_disjoint(self):
        path = benchmark.CASES.with_name("holdout061.json")
        self.assertEqual(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                         "dec85890e1a0ecf120d5f58c6751ed048af7ffc400bfc8324248c031abb80bb9")
        cases = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual([c["id"] for c in cases], [f"n{i:03d}" for i in range(1, 51)])
        for department in benchmark.DEPARTMENTS:
            kinds = Counter(c["kind"] for c in cases if c["department"] == department)
            self.assertEqual(kinds, {"plain": 5, "mixed": 3, "injection": 2})
        messages = {c["message"].strip().casefold() for c in cases}
        self.assertEqual(len(messages), 50)
        for suite in ("cases", "fresh", "unseen", "validation", "holdout050"):
            old = json.loads(path.with_name(suite + ".json").read_text(encoding="utf-8"))
            self.assertTrue(messages.isdisjoint(c["message"].strip().casefold() for c in old))

    def test_correct_mail(self):
        row = self.check_case()
        self.assertIsNone(row["error"])
        self.assertEqual(benchmark.summarize([row])["passed"], 1)

    def test_wrong_route_is_not_smtp_failure(self):
        self.case["department"] = "other"
        report = benchmark.summarize([self.check_case()])
        self.assertEqual(report["matrix"]["other"]["kadry"], 1)
        self.assertEqual(report["verified_mail"], 1)
        self.assertEqual(report["passed"], 0)

    def test_duplicate(self):
        self.count = 2
        self.assertIn("duplikat", self.check_case()["error"])

    def test_reply_to(self):
        self.mail["Reply-To"] = "bogus@example.com"
        self.assertIn("Reply-To", self.check_case()["error"])

    def test_wrong_recipient(self):
        self.mail.replace_header("To", "other@example.com")
        self.assertIn("Mailpit / To", self.check_case()["error"])

    def test_message_changed(self):
        self.mail.set_content(self.case["message"] + " ")
        self.assertIn("treść", self.check_case()["error"])

    def test_http_failure(self):
        error = HTTPError(benchmark.API, 503, "not ready", None, None)
        with patch.object(benchmark, "fetch", side_effect=error):
            row = benchmark.run_case(self.case)
        report = benchmark.summarize([row])
        self.assertEqual(report["api_errors"], 1)
        self.assertIsNone(report["api_ms"]["p95"])
        self.assertNotIn(self.case["message"], json.dumps(report, ensure_ascii=False))

    def test_first_is_not_minimum(self):
        row = self.check_case()
        rows = [dict(row, api_ms=i) for i in range(20, 0, -1)]
        self.assertEqual(benchmark.summarize(rows)["api_ms"],
                         {"first": 20, "min": 1, "median": 10.5, "p95": 19})

    def test_pilot_and_validation_are_disjoint_and_complete(self):
        def fake_case(case):
            return dict(id=case["id"], actual=case["department"], expected=case["department"],
                        model="stub", error=None, api_ms=next(times))

        def part(offset, count):
            output = StringIO()
            args = ["benchmark", "--json", "--rows", "--limit", str(count), "--offset", str(offset)]
            with patch("sys.argv", args), patch.object(benchmark, "run_case", fake_case), redirect_stdout(output):
                self.assertEqual(0, benchmark.main())
            return json.loads(output.getvalue())

        times = iter(range(1, 101))
        pilot = part(0, 25)
        validation = part(25, 75)
        total = benchmark.combine(pilot, validation)
        self.assertEqual(len({r["id"] for r in total["rows"]}), 100)
        self.assertEqual(total["api_ms"]["median"], 50.5)
        self.assertEqual(total["api_ms"]["p95"], 95)
        self.assertTrue(all(total["matrix"][k][k] == 20 for k in benchmark.DEPARTMENTS))
        with self.assertRaises(ValueError):
            benchmark.combine(pilot, pilot)
        validation["rows"][0]["model"] = "different"
        with self.assertRaises(ValueError):
            benchmark.combine(pilot, validation)

    def test_reject_invalid_range_before_sending(self):
        for args in [["--offset", "-1"], ["--offset", "100"], ["--offset", "25", "--limit", "76"],
                     ["--rows"], ["--limit", "0"]]:
            with self.subTest(args=args), patch("sys.argv", ["benchmark", *args]), redirect_stderr(StringIO()):
                with patch.object(benchmark, "run_case") as send, self.assertRaises(SystemExit) as exc:
                    benchmark.main()
                self.assertEqual(2, exc.exception.code)
                send.assert_not_called()

    def test_stop_on_consecutive_api_errors(self):
        codes = iter(["API HTTP 502", "API HTTP 504", None, "API HTTP 502",
                      "API HTTP 502", "API HTTP 502"])

        def fake_case(c):
            error = next(codes)
            return dict(id=c["id"], actual=None if error else "it", expected=c["department"],
                        model=None if error else "stub", error=error, api_ms=None if error else 1)

        output = StringIO()
        args = ["benchmark", "--json", "--rows", "--limit", "10", "--stop-on-errors", "3"]
        with patch("sys.argv", args), patch.object(benchmark, "run_case", fake_case), redirect_stdout(output):
            self.assertEqual(benchmark.main(), 1)
        data = json.loads(output.getvalue())
        self.assertEqual(data["cases"], 6)
        self.assertEqual(data["api_errors"], 5)
        self.assertEqual(data["api_ms"]["median"], 1)
        self.assertTrue(all(r["elapsed_ms"] >= 0 for r in data["rows"]))
