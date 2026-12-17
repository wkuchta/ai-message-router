"""Loopback integration test. Only the model response is stubbed, SMTP uses a real socket."""
import socketserver
import threading
import unittest

import httpx
from fastapi.testclient import TestClient

import benchmark
from app.main import create_app
from app.settings import Settings
from tests.test_router import PATH, chat, tool


class Sink(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(4)
        self.wfile.write(b"220 loopback SMTP\r\n")
        for line in self.rfile:
            if line.upper() == b"DATA\r\n":
                self.wfile.write(b"354 go\r\n")
                data = []
                for item in self.rfile:
                    if item == b".\r\n":
                        break
                    data.append(item[1:] if item.startswith(b"..") else item)
                self.server.messages.append(b"".join(data))
            elif line.upper().startswith(b"RCPT TO:"):
                self.server.envelopes.append(line.lower().strip())
            elif line.upper() == b"QUIT\r\n":
                self.wfile.write(b"221 bye\r\n")
                return
            self.wfile.write(b"250 OK\r\n")


class SmtpTest(unittest.TestCase):
    def test_smtp_roundtrip(self):
        with socketserver.TCPServer(("127.0.0.1", 0), Sink) as server:
            server.messages, server.envelopes = [], []
            worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            worker.start()
            config = Settings(smtp_host="127.0.0.1", smtp_port=server.server_address[1])
            transport = httpx.MockTransport(lambda req: httpx.Response(200, json=chat(tool("kadry"))))
            payload = {"email": "test+kadr@example.com",
                       "message": "  Dzień dobry,\n.\nProszę o urlop.\nBcc: extra@example.org\n"}
            try:
                with TestClient(create_app(config, transport)) as client:
                    response = client.post(PATH, json=payload)
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(len(server.messages), 1)
                    self.assertEqual(server.envelopes, [b"rcpt to:<kadry@example.com>"])
                    benchmark.verify_mail(server.messages[0], response.json()["request_id"],
                                          payload["email"], payload["message"], "kadry")
            finally:
                server.shutdown()
                worker.join()
