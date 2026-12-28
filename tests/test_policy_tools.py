"""Small regression tests for policy helpers and annotations."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

from dataset_policy import (  # noqa: E402
    canonical_tool_name,
    load_policy,
    scan_text,
    scrub_record,
    scrub_text,
    sha256_text,
    truncate_tool_output,
)
from rebuild_records import (  # noqa: E402
    build_plan_record,
    build_selection_records,
    canonicalize_record_tools,
    outcome_for_result,
    redact_oracle_access,
    sanitize_test_text,
)


class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.policy = load_policy()

    def test_true_aliases_only(self) -> None:
        self.assertEqual(canonical_tool_name("execute", self.policy), "bash")
        self.assertEqual(canonical_tool_name("todowrite", self.policy),
                         "todo_write")
        self.assertEqual(canonical_tool_name("todoread", self.policy),
                         "todo_read")
        self.assertEqual(canonical_tool_name("bash", self.policy), "bash")
        self.assertNotEqual(canonical_tool_name("bash", self.policy), "read")

    def test_short_output_is_unchanged(self) -> None:
        result = truncate_tool_output("hello", self.policy)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["content"], "hello")
        self.assertEqual(result["original_chars"], 5)
        self.assertEqual(result["dropped_chars"], 0)
        self.assertEqual(result["original_sha256"], sha256_text("hello"))

    def test_long_output_is_bounded_and_hashed(self) -> None:
        text = "A" * 10000 + "TAIL-END"
        result = truncate_tool_output(text, self.policy)
        cap = self.policy["truncation"]["cap_chars"]
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(result["content"]), cap)
        self.assertIn("[MEGABIT_TOOL_OUTPUT_TRUNCATED]", result["content"])
        self.assertIn("TAIL-END", result["content"])
        self.assertIn(result["original_sha256"], result["content"])
        self.assertEqual(result["original_chars"], len(text))
        self.assertGreater(result["dropped_chars"], 0)

    def test_scrub_removes_host_paths_and_secrets(self) -> None:
        home = "/" + "home/"
        text = (
            "repo at " + home + "sumama/Private/MegaBit/megabit-data/repos/x "
            "and " + home + "other/file and token "
            "ghp_" + "abcdefghijklmnopqrstuvwxyz"
        )
        cleaned, counts = scrub_text(text, self.policy)
        self.assertEqual(scan_text(cleaned, self.policy), [])
        self.assertEqual(counts["host_paths"], 2)
        self.assertEqual(counts["secrets"], 1)
        self.assertIn("<MEGABIT_DATA>", cleaned)
        self.assertIn("<HOME>", cleaned)
        self.assertIn("<REDACTED>", cleaned)

    def test_scrub_record_is_recursive(self) -> None:
        home = "/" + "home/"
        value = {
            "a": ["x " + home + "u/y"],
            "b": {"c": home + "sumama/Private/MegaBit/megabit-data/z"},
        }
        cleaned, counts = scrub_record(value, self.policy)
        self.assertNotIn("/" + "home/", str(cleaned))
        self.assertEqual(cleaned["b"]["c"], "<MEGABIT_DATA>/z")
        self.assertEqual(counts["host_paths"], 2)

    def test_plan_from_todo_call(self) -> None:
        rec = {"messages": [{"role": "assistant", "tool_calls": [{
            "id": "c1", "function": {"name": "todo_write", "arguments": {
                "todos": [{"id": 1, "title": "Read", "status": "in_progress"}]}}
        }]}]}
        plan = build_plan_record(rec)
        self.assertTrue(plan["detected"])
        self.assertEqual(plan["source"], "todo_write")
        self.assertEqual(plan["steps"][0]["title"], "Read")

    def test_missing_plan_is_annotated_not_invented(self) -> None:
        plan = build_plan_record({"messages": [{"role": "assistant",
                                                 "content": "I will work."}]})
        self.assertFalse(plan["detected"])
        self.assertEqual(plan["kind"], "none")
        self.assertEqual(plan["steps"], [])

    def test_selection_records_are_factual(self) -> None:
        rec = {
            "tools": [{"function": {"name": "read"}}, {"function": {"name": "bash"}}],
            "messages": [
                {"role": "assistant", "tool_calls": [
                    {"id": "a", "function": {"name": "read", "arguments": {"path": "x"}}}]},
                {"role": "tool", "tool_call_id": "a", "name": "read",
                 "content": "failed", "outcome": "failed"},
                {"role": "assistant", "tool_calls": [
                    {"id": "b", "function": {"name": "bash", "arguments": {"command": "ls"}}}]},
                {"role": "tool", "tool_call_id": "b", "name": "bash",
                 "content": "ok", "outcome": "worked"},
            ],
        }
        selection = build_selection_records(rec)
        self.assertEqual(len(selection), 2)
        self.assertFalse(selection[0]["after_failure"])
        self.assertTrue(selection[1]["after_failure"])
        self.assertTrue(selection[1]["is_recovery"])
        self.assertTrue(selection[1]["recovered"])
        self.assertEqual(selection[1]["available_tools"], ["bash", "read"])
        self.assertEqual(selection[1]["argument_keys"], ["command"])

    def test_alias_dedupe_and_schema_guard(self) -> None:
        rec = {
            "id": "test:attempt-0",
            "tools": [
                {"type": "function", "function": {"name": "bash",
                 "description": "shell", "parameters": {"type": "object"}}},
                {"type": "function", "function": {"name": "execute",
                 "description": "shell", "parameters": {"type": "object"}}},
            ],
            "messages": [
                {"role": "assistant", "tool_calls": [
                    {"id": "a", "type": "function", "function": {
                        "name": "execute", "arguments": {"command": "ls"}}}]},
                {"role": "tool", "tool_call_id": "a", "name": "execute",
                 "content": "ok"},
            ],
            "audit": {"tool_results": [{"name": "execute", "tool_call_id": "a"}]},
        }
        out, applied = canonicalize_record_tools(copy.deepcopy(rec), self.policy)
        self.assertEqual([t["function"]["name"] for t in out["tools"]], ["bash"])
        self.assertEqual(out["messages"][0]["tool_calls"][0]["function"]["name"], "bash")
        self.assertEqual(out["messages"][1]["name"], "bash")
        self.assertEqual(applied, {"execute": 1})
        bad = copy.deepcopy(rec)
        bad["tools"][1]["function"]["parameters"] = {"type": "array"}
        with self.assertRaises(Exception):
            canonicalize_record_tools(bad, self.policy)

    def test_outcome_uses_error_or_nonzero_exit(self) -> None:
        self.assertEqual(outcome_for_result({"error": None}, {"exit_code": 0}), "worked")
        self.assertEqual(outcome_for_result({"error": "tool_error"}, {}), "failed")
        self.assertEqual(outcome_for_result({"error": None}, {"exit_code": 2}), "failed")
        self.assertEqual(outcome_for_result({"error": "rejected"}, {}), "failed")

    def test_sealed_test_redaction_removes_calls_and_paths(self) -> None:
        rec = {
            "id": "test:attempt-0",
            "policy_version": "2026-12-28.1",
            "messages": [
                {"role": "user", "content": "See tests/test_tags.py"},
                {"role": "assistant", "tool_calls": [{
                    "id": "a", "function": {
                        "name": "read",
                        "arguments": {"file_path": "/workspace/tests/test_tags.py"}
                    }}]},
                {"role": "tool", "tool_call_id": "a", "content": "secret"},
                {"role": "assistant", "tool_calls": [{
                    "id": "b", "function": {
                        "name": "bash",
                        "arguments": {"command": "pytest -q"}
                    }}]},
                {"role": "tool", "tool_call_id": "b", "content": "passed"},
                {"role": "assistant", "content": "Done. See tests/notes.md"},
            ],
            "audit": {"tool_results": [
                {"tool_call_id": "a"}, {"tool_call_id": "b"}]},
            "source": {"ticket_sha256": "old"},
        }
        out, stats = redact_oracle_access(rec, self.policy)
        self.assertEqual(stats["oracle_calls"], 2)
        self.assertNotIn("/workspace/tests/test_tags.py", str(out))
        self.assertNotIn("tests/notes.md", str(out))
        self.assertIn("<sealed-test>", str(out))
        self.assertEqual(out["audit"]["oracle_test_calls_removed"], 2)
        self.assertEqual(out["audit"]["tool_results"], [])
        self.assertEqual(out["source"]["ticket_sha256"],
                         sha256_text(out["messages"][0]["content"]))

    def test_sanitize_test_text_drops_path_bullets(self) -> None:
        text, hits = sanitize_test_text(
            "# Hints\n- /workspace/src/a.py\n- tests/test_a.py\n", self.policy)
        self.assertEqual(hits, 1)
        self.assertIn("/workspace/src/a.py", text)
        self.assertNotIn("tests/test_a.py", text)


if __name__ == "__main__":
    unittest.main()
