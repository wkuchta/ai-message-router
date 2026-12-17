"""Model initialization probes the decision path without dispatching mail."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
import unittest
from unittest.mock import patch

import httpx

from app.agent import chat_payload
from app.bootstrap import WARMUP_MESSAGE, initialize
from app.settings import Settings


def reply(*calls):
    return {"done": True, "done_reason": "stop",
            "message": {"role": "assistant", "tool_calls": list(calls)}}


VALID = reply({"function": {"name": "send_email", "arguments": {"department": "other"}}})


class StartupTests(unittest.TestCase):
    def simulate(self, stored=True, tools=True, replies=(VALID,), enabled=None):
        self.calls = []
        self.probes = []
        self.output = StringIO()
        settings = Settings()
        answers = iter(replies)

        def handler(req):
            nonlocal stored
            path = req.url.path
            self.calls.append(path)
            body = json.loads(req.content)
            self.assertEqual(body["model"], settings.model)
            if path == "/api/show":
                return httpx.Response(200 if stored else 404,
                                      json={"capabilities": ["tools"] if tools else []})
            if path == "/api/pull":
                self.assertIs(body["stream"], False)
                stored = True
                return httpx.Response(200, json={"status": "success"})
            if path == "/api/generate":
                self.assertEqual(body["prompt"], "")
                self.assertEqual(body["options"], settings.options)
                return httpx.Response(200, json={"done": True})
            self.assertEqual(path, "/api/chat")
            self.assertTrue(0 < req.extensions["timeout"]["read"] <= 180)
            self.probes.append(body)
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            if isinstance(answer, bytes):
                return httpx.Response(200, content=answer)
            return httpx.Response(200, json=answer)

        with (httpx.Client(base_url="http://local", transport=httpx.MockTransport(handler)) as client,
              patch.dict(os.environ), redirect_stdout(self.output),
              patch("app.bootstrap.check_smtp", return_value=True) as self.check,
              patch("app.agent.send_email") as send, patch("app.mail.smtplib.SMTP") as smtp):
            if enabled is None:
                os.environ.pop("ROUTER_WARMUP", None)
            else:
                os.environ["ROUTER_WARMUP"] = enabled
            try:
                initialize(settings, client)
            finally:
                send.assert_not_called()
                smtp.assert_not_called()

    def test_pull_then_load(self):
        self.simulate(False)
        self.assertEqual(self.calls, ["/api/show", "/api/pull", "/api/show", "/api/chat"])
        self.assertEqual(self.probes, [chat_payload(Settings(), WARMUP_MESSAGE)])
        self.assertEqual(self.probes[0]["tools"][0]["function"]["name"], "send_email")
        self.assertRegex(self.output.getvalue(), r"WARMUP result=valid ms=\d+")
        self.assertNotIn(WARMUP_MESSAGE, self.output.getvalue())
        self.check.assert_called_once()

    def test_warm_start_uses_existing_weights(self):
        self.simulate(enabled="1")
        self.assertEqual(self.calls, ["/api/show", "/api/chat"])

    def test_disable_warmup_keeps_the_load_only_probe(self):
        self.simulate(enabled="0")
        self.assertEqual(self.calls, ["/api/show", "/api/generate"])
        self.assertIn("WARMUP result=disabled ms=0", self.output.getvalue())
        self.check.assert_called_once()

    def test_retry_uses_the_live_correction_and_never_dispatches(self):
        self.simulate(replies=(reply(), VALID))
        self.assertEqual(self.probes, [chat_payload(Settings(), WARMUP_MESSAGE, retry)
                                       for retry in (False, True)])
        self.assertIn("WARMUP result=valid", self.output.getvalue())
        self.check.assert_called_once()

    def test_complete_replies_without_valid_tool_are_reported(self):
        secret = "PRIVATE_MODEL_OUTPUT"
        invalid = reply({"function": {"name": "other_tool", "arguments": {"text": secret}}})
        self.simulate(replies=(invalid, invalid))
        self.assertEqual(len(self.probes), 2)
        self.assertIn("WARMUP result=tool_invalid", self.output.getvalue())
        self.assertNotIn(secret, self.output.getvalue())
        self.check.assert_called_once()

    def test_incomplete_or_corrupt_replies_block_readiness(self):
        for bad in ({"done": False}, {**VALID, "done_reason": "length"}, {"done": True}, b'{'):
            with self.subTest(bad=bad):
                with self.assertRaises(RuntimeError):
                    self.simulate(replies=(bad, bad))
                self.assertEqual(len(self.probes), 2)
                self.assertIn("WARMUP result=error", self.output.getvalue())
                self.check.assert_not_called()

    def test_timeout_blocks_readiness(self):
        with self.assertRaises(httpx.ReadTimeout):
            self.simulate(replies=(httpx.ReadTimeout("timeout"),))
        self.assertIn("WARMUP result=error", self.output.getvalue())
        self.check.assert_not_called()

    def test_refuse_model_without_tools(self):
        with self.assertRaises(RuntimeError):
            self.simulate(tools=False)
        self.assertEqual(self.calls, ["/api/show"])
        self.check.assert_not_called()
