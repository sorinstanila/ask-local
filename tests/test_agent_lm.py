"""Unit tests for scripts/agent_lm.py (stdlib unittest, no LM Studio needed).

Run from the repo root:
    python3 -m unittest discover -s tests -v
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "agent_lm.py"
_spec = importlib.util.spec_from_file_location("agent_lm", SCRIPT)
agent_lm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent_lm)

MAX_READ_CHARS = 12000
MAX_FILE_BYTES = 500_000


def run_tool(name, args, work_dir, max_file_bytes=MAX_FILE_BYTES):
    return agent_lm.execute_tool(name, args, Path(work_dir), MAX_READ_CHARS, max_file_bytes)


def write_big_log(path, lines=20000):
    """Write a log over 500 KB with a few warning/error lines and a known last line."""
    with open(path, "w") as f:
        for i in range(1, lines + 1):
            if i in (10, 5000, 15000):
                f.write(f"src/file{i}.swift:{i}: warning: something {i}\n")
            elif i == 12000:
                f.write("ld: error: linker problem\n")
            else:
                f.write(f"line {i} " + "x" * 30 + "\n")
        f.write("** ARCHIVE SUCCEEDED **\n")


class FakeChat:
    """Replaces agent_lm.chat with scripted responses and records each request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, messages, model, max_tokens, think, base_url,
                 with_tools=True, stream=False, on_content_chunk=None):
        self.requests.append({
            "messages": json.loads(json.dumps(messages)),
            "with_tools": with_tools,
        })
        return self.responses.pop(0)


def tool_call_response(name, args, call_id="1"):
    return {
        "choices": [{
            "message": {
                "role": "assistant",
                "reasoning_content": "thinking...",
                "tool_calls": [{
                    "id": call_id, "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args)},
                }],
            },
            "finish_reason": "tool_calls",
        }],
        "usage": {"prompt_tokens": 100, "completion_tokens": 10},
    }


def answer_response(text):
    return {
        "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 5},
    }


class AgentTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.orig_chat = agent_lm.chat

    def tearDown(self):
        agent_lm.chat = self.orig_chat
        self.tmp.cleanup()

    def run_agent(self, fake, think=False, read_budget=15, model="test-model"):
        agent_lm.chat = fake
        return agent_lm.run_agent(
            task="task", model=model, work_dir=self.dir, max_tokens=100,
            max_turns=10, think=think, base_url="http://x", read_budget=read_budget,
            max_read_chars=MAX_READ_CHARS, max_file_bytes=MAX_FILE_BYTES,
            stream=False, quiet=True,
        )


class GrepTests(AgentTestCase):
    def test_grep_scans_file_over_read_cap(self):
        log = self.dir / "big.log"
        write_big_log(log)
        self.assertGreater(log.stat().st_size, MAX_FILE_BYTES)
        out = run_tool("grep", {"pattern": "(warning:|error:)"}, self.dir)
        self.assertIn("big.log:10:", out)
        self.assertIn("big.log:12000:ld: error: linker problem", out)
        self.assertEqual(out.count("\n") + 1, 4)

    def test_grep_reports_skipped_files_over_grep_cap(self):
        (self.dir / "huge.log").write_text("warning: x\n" * 10)
        out = agent_lm.execute_tool(
            "grep", {"pattern": "warning:"}, self.dir, MAX_READ_CHARS, MAX_FILE_BYTES,
            max_grep_bytes=50,
        )
        self.assertIn("No matches", out)
        self.assertIn("[skipped 1 file(s) over 50 bytes: huge.log]", out)


class ReadFileTests(AgentTestCase):
    def setUp(self):
        super().setUp()
        self.small = self.dir / "small.txt"
        self.small.write_text("".join(f"row {i}\n" for i in range(1, 101)))
        self.big = self.dir / "big.log"
        write_big_log(self.big)

    def test_small_file_whole(self):
        out = run_tool("read_file", {"path": "small.txt"}, self.dir)
        self.assertTrue(out.startswith("row 1\n"))
        self.assertIn("row 100\n", out)

    def test_line_range(self):
        out = run_tool("read_file", {"path": "small.txt", "start_line": 5, "end_line": 7}, self.dir)
        self.assertEqual(out, "[small.txt: lines 5-7 of 100]\nrow 5\nrow 6\nrow 7\n")

    def test_tail(self):
        out = run_tool("read_file", {"path": "big.log", "tail": 2}, self.dir)
        self.assertIn("of 20,001]", out)
        self.assertTrue(out.endswith("** ARCHIVE SUCCEEDED **\n"))

    def test_range_on_oversized_file(self):
        out = run_tool("read_file", {"path": "big.log", "start_line": 12000, "end_line": 12000}, self.dir)
        self.assertEqual(out, "[big.log: lines 12,000-12,000 of 20,001]\nld: error: linker problem\n")

    def test_range_past_end(self):
        out = run_tool("read_file", {"path": "small.txt", "start_line": 500}, self.dir)
        self.assertIn("no lines in that range", out)

    def test_bad_range(self):
        out = run_tool("read_file", {"path": "small.txt", "start_line": 9, "end_line": 3}, self.dir)
        self.assertTrue(out.startswith("Error:"))
        out = run_tool("read_file", {"path": "small.txt", "tail": 0}, self.dir)
        self.assertTrue(out.startswith("Error:"))

    def test_oversized_without_range_shows_head_and_tail(self):
        out = run_tool("read_file", {"path": "big.log"}, self.dir)
        self.assertTrue(out.startswith("[truncated: big.log is "))
        self.assertIn("20,001 lines", out)
        self.assertIn("use start_line/end_line".lower(), out.lower())
        self.assertIn("line 1 ", out)
        self.assertIn("omitted", out)
        self.assertTrue(out.endswith("** ARCHIVE SUCCEEDED **\n"))
        self.assertLess(len(out), MAX_READ_CHARS + 1000)

    def test_head_tail_without_overlap_on_few_lines(self):
        text, first, last, total = agent_lm.read_slice(self.small, head_tail=60)
        self.assertEqual(total, 100)
        self.assertEqual(text, self.small.read_text())

    def test_slices_count_against_budget_and_repeats_are_cached(self):
        fake = FakeChat([
            tool_call_response("read_file", {"path": "big.log", "tail": 5}, "a"),
            tool_call_response("read_file", {"path": "big.log", "start_line": 1, "end_line": 3}, "b"),
            tool_call_response("read_file", {"path": "big.log", "tail": 5}, "c"),
            answer_response("done"),
        ])
        content, stats = self.run_agent(fake, read_budget=2)
        # Two distinct slices use the whole budget of 2, so turn 3 runs with tools off.
        self.assertIn("read budget exhausted", stats)
        self.assertFalse(fake.requests[2]["with_tools"])


class AgentLoopTests(AgentTestCase):
    def test_no_think_by_default_and_think_with_flag(self):
        fake = FakeChat([answer_response("ok")])
        self.run_agent(fake)
        self.assertTrue(fake.requests[0]["messages"][0]["content"].endswith("/no_think"))
        fake = FakeChat([answer_response("ok")])
        self.run_agent(fake, think=True)
        sys_prompt = fake.requests[0]["messages"][0]["content"]
        self.assertTrue(sys_prompt.endswith("/think"))
        self.assertNotIn("/no_think", sys_prompt)

    def test_system_prompt_mentions_slices(self):
        fake = FakeChat([answer_response("ok")])
        self.run_agent(fake)
        self.assertIn("tail=N", fake.requests[0]["messages"][0]["content"])

    def test_footer_uses_model_name(self):
        fake = FakeChat([answer_response("ok")])
        content, stats = self.run_agent(fake, model="nvidia-nemotron-nano-9b-v2")
        self.assertEqual(content, "ok")
        self.assertTrue(stats.startswith("[nvidia-nemotron-nano-9b-v2: peak "))
        self.assertNotIn("qwen", stats.lower())

    def test_reasoning_not_sent_back_in_history(self):
        (self.dir / "a.txt").write_text("hello\n")
        fake = FakeChat([tool_call_response("list_dir", {"path": "."}), answer_response("ok")])
        self.run_agent(fake)
        assistant = fake.requests[1]["messages"][2]
        self.assertEqual(assistant["role"], "assistant")
        self.assertNotIn("reasoning_content", assistant)

    def test_repeat_calls_are_not_rerun_and_guard_stops_tools(self):
        (self.dir / "a.txt").write_text("needle\n")
        grep = {"pattern": "needle"}
        fake = FakeChat([
            tool_call_response("grep", grep, "1"),
            tool_call_response("grep", grep, "2"),
            tool_call_response("grep", grep, "3"),
            tool_call_response("grep", grep, "4"),
            answer_response("final"),
        ])
        calls = []
        orig = agent_lm.execute_tool

        def counting(*a, **k):
            calls.append(a[0])
            return orig(*a, **k)

        agent_lm.execute_tool = counting
        try:
            content, stats = self.run_agent(fake)
        finally:
            agent_lm.execute_tool = orig
        self.assertEqual(calls, ["grep"])  # only the first grep actually ran
        tool_msgs = [m for m in fake.requests[2]["messages"] if m["role"] == "tool"]
        self.assertIn("Identical grep call already made", tool_msgs[-1]["content"])
        # After 3 repeats tools are disabled for the next request.
        self.assertFalse(fake.requests[4]["with_tools"])
        self.assertEqual(content, "final")
        self.assertIn("kept repeating identical tool calls", stats)
        self.assertNotIn("read budget exhausted", stats)

    def test_repeated_read_returns_pointer_not_content(self):
        (self.dir / "a.txt").write_text("SECRET-CONTENT\n")
        fake = FakeChat([
            tool_call_response("read_file", {"path": "a.txt"}, "1"),
            tool_call_response("read_file", {"path": "a.txt"}, "2"),
            answer_response("ok"),
        ])
        self.run_agent(fake)
        tool_msgs = [m for m in fake.requests[2]["messages"] if m["role"] == "tool"]
        self.assertIn("SECRET-CONTENT", tool_msgs[0]["content"])
        self.assertIn("Already read at turn 1", tool_msgs[1]["content"])
        self.assertNotIn("SECRET-CONTENT", tool_msgs[1]["content"])


if __name__ == "__main__":
    unittest.main()
