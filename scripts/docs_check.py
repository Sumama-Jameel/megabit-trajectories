#!/usr/bin/env python3
"""Check that README, DATA_CARD, schema, and counts agree.

Counts are the source of truth.  This check fails if a public doc keeps a
stale number or an old policy claim, or if it omits the current scope note.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def check_docs(root: Path) -> list[str]:
    problems: list[str] = []
    counts = json.loads((root / "counts.json").read_text(encoding="utf-8"))
    readme = (root / "README.md").read_text(encoding="utf-8")
    card = (root / "DATA_CARD.md").read_text(encoding="utf-8")
    schema = json.loads((root / "RECORD_SCHEMA.json").read_text(
        encoding="utf-8"))
    policy = json.loads((root / "contract" / "dataset_policy.json").read_text(
        encoding="utf-8"))

    def add_n_check(doc: str, label: str, value: int, name: str) -> None:
        needle = f"| {label} | {value:,} |"
        if needle not in doc:
            problems.append(f"{name}: missing/mismatched count row: {needle}")

    public = sum(int((counts.get("by_pool") or {}).get(p, 0))
                 for p in ("sft", "cpt", "research"))
    alias_total = sum(int(v) for v in
                      (counts.get("tool_aliases_folded") or {}).values())
    tool_names = ", ".join(f"`{name}`" for name in
                           sorted(counts.get("tool_counts") or {}))
    checks = [
        ("Episodes", int(counts.get("episodes", 0))),
        ("Raw attempts in ledger", int(counts.get("attempts", 0))),
        ("Exportable records", int(counts.get("records", 0))),
        ("Public records (SFT, CPT, research)", public),
        ("Private quarantine records", int((counts.get("by_pool") or {}).get(
            "quarantine", 0))),
        ("Raw tool calls", int(counts.get("raw_tool_calls", 0))),
        ("Tool calls in records", int(counts.get("tool_calls", 0))),
        ("Messages in records", int(counts.get("messages", 0))),
        ("Messages in public records", int(counts.get("public_messages", 0))),
        ("Multi-call turns", int(counts.get("multi_call_turns", 0))),
        ("Multi-call turns with empty content", int(counts.get(
            "multi_call_empty_content_turns", 0))),
        ("Longest stored tool result", int(counts.get(
            "longest_tool_result_stored_chars", 0))),
        ("Longest raw tool result (before cap)", int(counts.get(
            "longest_tool_result_original_chars", 0))),
        ("Truncated tool results", int(counts.get(
            "truncated_tool_results", 0))),
        ("Alias calls canonicalized", alias_total),
        ("Plan records", int(counts.get("plan_records", 0))),
        ("Structured plans detected", int(counts.get("plan_detected", 0))),
        ("Selection records", int(counts.get("selection_records", 0))),
        ("Records with provider reasoning", int(counts.get(
            "reasoning_records", 0))),
        ("Tool-use records without tool calls", int(counts.get(
            "no_tool_records", 0))),
        ("Public host paths", int(counts.get("public_host_path_occurrences", 0))),
    ]
    for label, value in checks:
        add_n_check(readme, label, value, "README.md")
        add_n_check(card, label, value, "DATA_CARD.md")
    for name, doc in (("README.md", readme), ("DATA_CARD.md", card)):
        normalized = " ".join(doc.split())
        if tool_names and tool_names not in normalized:
            problems.append(f"{name}: canonical tool list is missing or stale")
        lowered = doc.lower()
        for phrase in ("no-tool examples", "out of scope", "fine-tuner",
                       "reported, not fixed"):
            if phrase not in lowered:
                problems.append(f"{name}: missing scope phrase {phrase!r}")
    stale = [
        "execute stays execute", "todowrite stays todowrite",
        "no alias map rewrites", "no exporter truncation",
        "| Private quarantine records | 18 |", "not truncated",
    ]
    for name, doc in (("README.md", readme), ("DATA_CARD.md", card)):
        for phrase in stale:
            if phrase in doc:
                problems.append(f"{name}: contains stale claim {phrase!r}")

    if schema.get("policy_version") != policy.get("policy_version"):
        problems.append("RECORD_SCHEMA.json policy_version differs from policy")
    rules = " ".join(schema.get("message_rules") or []).lower()
    for word in ("truncat", "outcome", "canonical", "plan", "selection"):
        if word not in rules:
            problems.append(f"RECORD_SCHEMA.json message_rules lacks {word!r}")
    fields = set(schema.get("audit_fields") or [])
    for field in ("plan_record", "has_plan_annotation", "selection_records",
                  "reasoning_source", "truncated_tool_results",
                  "failed_tool_results", "worked_tool_results"):
        if field not in fields:
            problems.append(f"RECORD_SCHEMA.json audit_fields lacks {field!r}")
    if schema.get("schema_version") != 2:
        problems.append("RECORD_SCHEMA.json schema_version is not 2")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    problems = check_docs(root)
    if problems:
        for problem in problems:
            print("FAIL:", problem, file=sys.stderr)
        return 1
    if not args.quiet:
        print(json.dumps({"docs": "ok"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
