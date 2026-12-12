import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from model_overseer import Anthropic, OpenAI, ProviderError, ReviewError, supervise
from model_overseer.__main__ import main, export_project


class Scripted:
    def __init__(self, *steps):
        self.steps, self.contexts = iter(steps), []

    def complete(self, system, prompt):
        self.contexts.append(json.loads(prompt))
        step = next(self.steps)
        return step if isinstance(step, str) else json.dumps(step)


def plan():
    return {"milestones": ["Build calculator"], "dependencies": []}


def approve():
    return {"verdict": "approve", "feedback": "Matches the supplied goal"}


def file(content):
    return {"files": {"app.py": content}}


class LoopTest(unittest.TestCase):
    def test_feedback_and_question_then_approved_files(self):
        builder = Scripted({"question": "Integers or decimals?"}, file("bad"), file("good"))
        supervisor = Scripted(plan(), {"verdict": "revise", "feedback": "integers"},
                              {"verdict": "revise", "feedback": "fix calculation"}, approve())
        events = []
        result = supervise("Calculator", builder, supervisor, on_event=events.append)
        self.assertEqual(builder.contexts[1]["feedback"], "integers")
        self.assertEqual(builder.contexts[2]["previous_proposal"], file("bad"))
        self.assertEqual(supervisor.contexts[-1]["candidate_files"], {"app.py": "good"})
        self.assertEqual(result.files, {"app.py": "good"})
        self.assertEqual(result.calls, 7)
        self.assertEqual([e["stage"] for e in events].count("revision_requested"), 2)
        with self.assertRaises(TypeError):
            result.files["app.py"] = "unreviewed"

    def test_multistage_cumulative_review(self):
        builder = Scripted(file("one"), {"files": {"docs/guide.md": "two"}})
        supervisor = Scripted({"milestones": ["one", "two"], "dependencies": ["suggested"]},
                              approve(), approve())
        result = supervise("goal", builder, supervisor)
        ctx = supervisor.contexts[-1]
        self.assertTrue(ctx["last"])
        self.assertEqual(ctx["approved_files"], {"app.py": "one"})
        self.assertEqual(set(result.files), {"app.py", "docs/guide.md"})
        self.assertEqual(result.dependencies, ("suggested",))

    def test_budget_and_rejection(self):
        supervisor = Scripted(plan(), {"verdict": "revise", "feedback": "fix"})
        with self.assertRaisesRegex(ReviewError, "revision limit"):
            supervise("goal", Scripted(file("no")), supervisor, max_attempts=1)
        with self.assertRaisesRegex(ReviewError, "stopped"):
            supervise("goal", Scripted(file("no")),
                      Scripted(plan(), {"verdict": "stop", "feedback": "unsafe"}))

    def test_invalid_or_duplicate_model_json(self):
        for response in ("not json", "[]", '{"files":{},"files":{"app.py":"x"}}'):
            with self.subTest(response=response), self.assertRaises(ReviewError):
                supervise("goal", Scripted(response), Scripted(plan()))

    def test_cannot_approve_a_question(self):
        with self.assertRaisesRegex(ReviewError, "unresolved"):
            supervise("goal", Scripted({"question": "?"}), Scripted(plan(), approve()))

    def test_path_validation_and_new_directory_only(self):
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent) / "new"
            for bad in ("../escape.py", "/root.py", ".git/config.json", "x\\y.py",
                        "NUL.txt", "a/../x.py", "x.exe", "C:x.py"):
                with self.subTest(bad=bad), self.assertRaises(ReviewError):
                    export_project({bad: "x"}, root)
                self.assertFalse(root.exists())
            with self.assertRaises(ReviewError):
                export_project({"X.py": "one", "x.py": "two"}, root)
            export_project({"src/x.py": "original"}, root)
            with self.assertRaises(FileExistsError):
                export_project({"src/x.py": "overwrite"}, root)
            self.assertEqual((root / "src/x.py").read_text(), "original")


class AdapterAndCLITest(unittest.TestCase):
    def test_both_routing_directions_at_cli(self):
        for builder in ("openai", "claude"):
            answers = iter([plan(), file("print(123)\n"), approve()])
            urls = []

            def transport(url, headers, body):
                prompt = body.get("input") or body["messages"][0]["content"]
                self.assertEqual(json.loads(prompt)["goal"], "Demo")
                urls.append(url)
                text = json.dumps(next(answers))
                if "openai.com" in url:
                    self.assertFalse(body["store"])
                    self.assertEqual(headers["Authorization"], "Bearer openai-test")
                    return {"status": "completed", "output": [
                        {"type": "reasoning"}, {"type": "message",
                         "content": [{"type": "output_text", "text": text}]},
                    ]}
                self.assertEqual(headers["x-api-key"], "claude-test")
                return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}

            with self.subTest(builder=builder), tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / "result"
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch.dict(os.environ, {"OPENAI_API_KEY": "openai-test",
                                              "ANTHROPIC_API_KEY": "claude-test"}), \
                     patch("model_overseer.__main__.OpenAI", side_effect=lambda *a: OpenAI(*a, transport)), \
                     patch("model_overseer.__main__.Anthropic", side_effect=lambda *a: Anthropic(*a, transport)), \
                     contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    code = main(["--goal", "Demo", "--out", str(out), "--builder", builder,
                                 "--openai-model", "dummy-o", "--claude-model", "dummy-c"])
                self.assertEqual(code, 0)
                self.assertEqual((out / "app.py").read_text(), "print(123)\n")
                self.assertEqual(json.loads(stdout.getvalue())["calls"], 3)
                self.assertEqual(json.loads(stderr.getvalue().splitlines()[-1])["stage"], "complete")
                self.assertNotIn("openai-test", stderr.getvalue())
                self.assertNotEqual(urls[0], urls[1])
                self.assertEqual(urls[0], urls[2])
                self.assertEqual("openai.com" in urls[1], builder == "openai")

    def test_stop_never_exports_project(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"OPENAI_API_KEY": "dummy", "ANTHROPIC_API_KEY": "dummy",
                                     "OPENAI_MODEL": "dummy-o", "ANTHROPIC_MODEL": "dummy-c"}), \
             patch("model_overseer.__main__.OpenAI", return_value=Scripted(file("print(123)"))), \
             patch("model_overseer.__main__.Anthropic", return_value=Scripted(
                 plan(), {"verdict": "stop", "feedback": "do not export"})), \
             contextlib.redirect_stderr(io.StringIO()):
            target = Path(tmp) / "result"
            self.assertEqual(main(["--goal", "Demo", "--out", str(target)]), 1)
            self.assertFalse(target.exists())

    def test_incomplete_provider_responses_fail(self):
        for model, payload in [(OpenAI, {"status": "incomplete"}),
                               (Anthropic, {"stop_reason": "max_tokens"})]:
            with self.subTest(model=model), self.assertRaises(ProviderError):
                model("test", "dummy", lambda *args: payload).complete("system", "prompt")


if __name__ == "__main__":
    unittest.main()
