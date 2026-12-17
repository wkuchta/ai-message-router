"""Verify that only a complete Ollama tool call can reach SMTP."""
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings
from tests.test_router import PATH, PAYLOAD, chat, tool


class ToolRetryTests(unittest.TestCase):
    def submit(self, first, second):
        replies = iter((first, second))
        with patch("app.mail.smtplib.SMTP") as smtp:
            async def ollama(request):
                self.assertEqual(request.url.path, "/api/chat")
                smtp.assert_not_called()
                reply = next(replies)
                if isinstance(reply, bytes):
                    return httpx.Response(200, content=reply)
                return httpx.Response(200, json=reply)

            app = create_app(Settings(), httpx.MockTransport(ollama))
            with TestClient(app) as client:
                response = client.post(PATH, json=PAYLOAD)
            self.assertEqual(list(replies), [], "Expected exactly two model attempts")
            return response, smtp

    def test_truncated_call_is_never_used_as_a_fallback(self):
        truncated = {**chat(tool("it")), "done_reason": "length"}
        invalid_retries = {
            "truncated": truncated,
            "plain text": {"done": True, "message": {"role": "assistant", "content": "help-desk"}},
            "malformed JSON": b'{"done":true,"message":',
            "extra arguments": chat(tool("help-desk", cc="copy@example.com", subject="Changed")),
        }
        for reason, retry in invalid_retries.items():
            with self.subTest(reason=reason):
                response, smtp = self.submit(truncated, retry)
                self.assertEqual(response.status_code, 502)
                smtp.assert_not_called()

    def test_only_the_valid_retry_selects_the_recipient(self):
        for first in ({**chat(tool("it")), "done_reason": "length"}, b'{"done":'):
            with self.subTest(first=first):
                response, smtp = self.submit(first, chat(tool("help-desk")))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["department"], "help-desk")
                smtp.assert_called_once()
                send = smtp.return_value.send_message
                send.assert_called_once()
                self.assertEqual(send.call_args.kwargs["to_addrs"], ["help-desk@example.com"])
