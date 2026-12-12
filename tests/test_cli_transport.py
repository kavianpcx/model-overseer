"""Loopback HTTP tests exercise urllib serialization with no provider credentials."""
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from model_overseer.__main__ import main
from model_overseer.providers import Anthropic, OpenAI, ProviderError, post


class DemoTest(unittest.TestCase):
    def test_demo_requires_no_credentials_and_builds_reviewed_example(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), \
             patch("model_overseer.__main__.OpenAI") as ai, \
             patch("model_overseer.__main__.Anthropic") as anthropic, \
             contextlib.redirect_stderr(io.StringIO()) as events, \
             contextlib.redirect_stdout(io.StringIO()) as stdout:
            out = Path(tmp) / "counter"
            self.assertEqual(main(["--demo", "--out", str(out)]), 0)
            ai.assert_not_called()
            anthropic.assert_not_called()
            content = (out / "index.html").read_text()
            self.assertIn('aria-live="polite"', content)
            self.assertEqual(json.loads(stdout.getvalue())["files"], ["index.html"])
            self.assertTrue(json.loads(stdout.getvalue())["demo"])
            self.assertEqual([json.loads(line)["stage"] for line in events.getvalue().splitlines()],
                             ["planning", "building", "reviewing", "revision_requested",
                              "building", "reviewing", "approved", "complete"])

    def test_demo_review_limit_never_writes_output(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            target = Path(tmp) / "counter"
            self.assertEqual(main(["--demo", "--out", str(target), "--attempts", "1"]), 1)
            self.assertFalse(target.exists())


class LocalHTTPTest(unittest.TestCase):
    def setUp(self):
        self.received = []
        self.answers = []
        owner = self

        class Fixture(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                content = self.rfile.read(int(self.headers["Content-Length"]))
                owner.received.append((self.path, dict(self.headers), json.loads(content)))
                if self.path == "/redirect":
                    self.send_response(307)
                    self.send_header("Location", "/must-not-follow")
                    self.end_headers()
                    return
                if self.path == "/quota":
                    self.send_response(429)
                    self.end_headers()
                    self.wfile.write(b"sensitive provider diagnostics")
                    return
                reply = json.dumps(owner.answers.pop(0))
                response = ({"status": "completed", "output": [
                    {"type": "message", "content": [{"type": "output_text", "text": reply}]}
                ]} if self.path == "/v1/responses" else {
                    "stop_reason": "end_turn", "content": [{"type": "text", "text": reply}]
                })
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(response).encode())

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01},
                                       daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def transport(self, url, headers, body):
        return post(self.url + urlsplit(url).path, headers, body)

    def test_real_http_wire_both_roles_and_goal_file(self):
        for builder in ("openai", "claude"):
            self.answers += [
                {"milestones": ["Build"], "dependencies": []},
                {"files": {"app.txt": "approved"}},
                {"verdict": "approve", "feedback": "ok"},
            ]
            self.received.clear()
            with self.subTest(builder=builder), tempfile.TemporaryDirectory() as tmp, \
                 patch.dict(os.environ, {"OPENAI_API_KEY": "fictional-ai",
                                         "ANTHROPIC_API_KEY": "fictional-anthropic"}), \
                 patch("model_overseer.__main__.OpenAI", side_effect=lambda *a: OpenAI(*a, self.transport)), \
                 patch("model_overseer.__main__.Anthropic", side_effect=lambda *a: Anthropic(*a, self.transport)), \
                 contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                goal = Path(tmp) / "goal.txt"
                goal.write_text("برنامهٔ آزمایشی\nSecond line", encoding="utf-8-sig")
                dest = Path(tmp) / "approved"
                self.assertEqual(main(["--goal-file", str(goal), "--out", str(dest),
                                       "--openai-model", "test-o", "--claude-model", "test-a",
                                       "--builder", builder]), 0)
                self.assertEqual((dest / "app.txt").read_text(), "approved")
                self.assertEqual(len(self.received), 3)
                for path, headers, payload in self.received:
                    headers = {k.lower(): v for k, v in headers.items()}
                    if path == "/v1/responses":
                        self.assertEqual(headers["authorization"], "Bearer fictional-ai")
                        self.assertFalse(payload["store"])
                        wire_goal = json.loads(payload["input"])["goal"]
                    else:
                        self.assertEqual(path, "/v1/messages")
                        self.assertEqual(headers["x-api-key"], "fictional-anthropic")
                        self.assertEqual(headers["anthropic-version"], "2023-06-01")
                        wire_goal = json.loads(payload["messages"][0]["content"])["goal"]
                    self.assertEqual(wire_goal, "برنامهٔ آزمایشی\nSecond line")
                self.assertEqual(self.received[1][0], "/v1/responses" if builder == "openai" else "/v1/messages")

    def test_http_failure_does_not_repeat_or_reveal_body(self):
        with self.assertRaisesRegex(ProviderError, "429.*rate limits") as exc:
            post(self.url + "/quota", {}, {})
        self.assertNotIn("sensitive provider diagnostics", str(exc.exception))
        self.assertEqual(len(self.received), 1)

    def test_redirect_is_not_followed(self):
        with self.assertRaisesRegex(ProviderError, "307"):
            post(self.url + "/redirect", {"Authorization": "Bearer fictional"}, {})
        self.assertEqual([r[0] for r in self.received], ["/redirect"])
