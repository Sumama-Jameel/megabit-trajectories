#!/usr/bin/env python3
"""Apply the shared trajectory policy to existing schema-2 records.

This is a safe, deterministic policy rebuild.  It does not read or rewrite
private raw evidence except to read ``exit_code`` for factual outcome labels.
It keeps schema version 2, the same four pools, and the same record set.

Default is a dry run.  With ``--apply`` it writes a backup first, then updates
records, hashes, finalization files, splits, catalogue, ledger policy, and
counts.  No record is dropped.

Usage:
    python3 scripts/rebuild_records.py
    python3 scripts/rebuild_records.py --apply
    python3 scripts/rebuild_records.py --corpus .work-copy --apply
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from dataset_policy import (  # noqa: E402
    ROOT as POLICY_ROOT,
    alias_map,
    canonical_tool_name,
    has_test_access,
    load_policy,
    public_files,
    scan_text,
    scrub_record,
    scrub_test_paths,
    scrub_test_paths_text,
    scrub_text,
    sha256_bytes,
    sha256_text,
    truncate_tool_output,
)
from record_contract import (  # noqa: E402
    POLICY_VERSION,
    project_public_record,
    raw_payload_events,
    validate_record,
)


class PolicyError(RuntimeError):
    pass


def dump_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def dump_record(record: dict) -> bytes:
    return (json.dumps(record, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def load_record(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rec = json.loads(line)
                if isinstance(rec, dict):
                    return rec
    raise PolicyError(f"{path}: empty or not an object")


def load_records(root: Path) -> list[tuple[str, Path, dict, dict]]:
    rows: list[tuple[str, Path, dict, dict]] = []
    for pool in ("sft", "cpt", "research", "quarantine"):
        doc = json.loads((root / "splits" / f"{pool}.json").read_text(
            encoding="utf-8"))
        for row in doc.get("records") or []:
            rel = row.get("path") or row.get("private_path")
            if not rel:
                raise PolicyError(f"{row.get('record_id')}: no path")
            path = root / rel
            rows.append((pool, path, row, load_record(path)))
    return rows


def load_raw_call_names(root: Path, record: dict) -> dict[str, str]:
    """Map tool_call_id -> raw tool name (before alias canonicalization)."""
    ep = record.get("episode_id")
    raw_path = root / "private" / "raw" / str(ep) / f"{ep}.episode.jsonl"
    if not raw_path.is_file():
        return {}
    names: dict[str, str] = {}
    with raw_path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            ev = json.loads(line)
            if isinstance(ev, dict) and ev.get("type") == "tool_call":
                cid = ev.get("tool_call_id")
                if cid is not None:
                    names[str(cid)] = str(ev.get("name") or "")
    return names


def load_raw_results(root: Path, record: dict) -> dict[str, dict]:
    """Map tool_call_id -> raw result event inside the record's source range."""
    ep = record.get("episode_id")
    raw_path = root / "private" / "raw" / str(ep) / f"{ep}.episode.jsonl"
    if not raw_path.is_file():
        return {}
    lines = raw_path.read_text(encoding="utf-8").split("\n")
    wrapped = [json.loads(line) for line in lines if line.strip()]
    try:
        events = raw_payload_events(wrapped)
    except ValueError as exc:
        raise PolicyError(f"{record.get('id')}: {exc}") from exc
    source = record.get("source") or {}
    start = int(source.get("event_start", 0))
    end = int(source.get("event_end", len(events)))
    results: dict[str, dict] = {}
    for event in events[start:end]:
        if event.get("type") == "tool_result" and event.get("tool_call_id"):
            results[str(event["tool_call_id"])] = event
    return results


def schema_signature(tool: dict) -> dict:
    fn = tool.get("function") if isinstance(tool, dict) else None
    if not isinstance(fn, dict):
        return {}
    return {
        "description": fn.get("description"),
        "parameters": fn.get("parameters"),
    }


def canonicalize_record_tools(record: dict,
                              policy: dict) -> tuple[dict, dict[str, int]]:
    """Rename only declared aliases.  Keep one canonical definition per name."""
    aliases = alias_map(policy)
    applied: Counter[str] = Counter()
    tools_out: list[dict] = []
    seen: dict[str, dict] = {}
    for tool in record.get("tools") or []:
        new_tool = copy.deepcopy(tool)
        fn = new_tool.get("function") if isinstance(new_tool, dict) else None
        if not isinstance(fn, dict) or not fn.get("name"):
            raise PolicyError(f"{record.get('id')}: tool entry without name")
        old_name = str(fn["name"])
        canon = canonical_tool_name(old_name, policy)
        if canon != old_name:
            fn["name"] = canon
        if canon in seen:
            require = bool((policy.get("tool_profiles") or {}).get(
                "require_identical_schema_for_alias", True))
            if require and schema_signature(seen[canon]) != schema_signature(new_tool):
                raise PolicyError(
                    f"{record.get('id')}: alias {old_name} -> {canon} "
                    "does not have an identical schema")
            # Prefer the canonical definition when it exists.
            if old_name == canon:
                seen[canon] = new_tool
                for i, existing in enumerate(tools_out):
                    efn = existing.get("function") or {}
                    if efn.get("name") == canon:
                        tools_out[i] = new_tool
                        break
            continue
        seen[canon] = new_tool
        tools_out.append(new_tool)
    canonical_names = {str((t.get("function") or {}).get("name"))
                       for t in tools_out if isinstance(t, dict)}

    for msg in record.get("messages") or []:
        if msg.get("role") == "assistant":
            for call in msg.get("tool_calls") or []:
                fn = call.get("function") if isinstance(call, dict) else None
                if not isinstance(fn, dict) or not fn.get("name"):
                    raise PolicyError(f"{record.get('id')}: call without name")
                old_name = str(fn["name"])
                canon = canonical_tool_name(old_name, policy)
                if canon != old_name:
                    fn["name"] = canon
                    applied[old_name] += 1
        elif msg.get("role") == "tool":
            old_name = msg.get("name")
            if isinstance(old_name, str):
                canon = canonical_tool_name(old_name, policy)
                if canon != old_name:
                    msg["name"] = canon
                if canon not in canonical_names:
                    raise PolicyError(
                        f"{record.get('id')}: tool result {old_name!r} "
                        "is not in tools")
        if msg.get("role") == "assistant":
            for call in msg.get("tool_calls") or []:
                name = (call.get("function") or {}).get("name")
                if name not in canonical_names:
                    raise PolicyError(
                        f"{record.get('id')}: call {name!r} is not in tools")

    # Keep result diagnostics on canonical names too.
    for tr in record.get("audit", {}).get("tool_results") or []:
        old_name = tr.get("name")
        if isinstance(old_name, str):
            tr["name"] = canonical_tool_name(old_name, policy)

    record["tools"] = tools_out
    return record, dict(applied)


def outcome_for_result(tool_result_audit: dict, raw_result: dict) -> str:
    if tool_result_audit.get("error") is not None:
        return "failed"
    exit_code = raw_result.get("exit_code")
    if isinstance(exit_code, int) and exit_code != 0:
        return "failed"
    return "worked"


def extract_error_detail(content: str) -> str | None:
    prefix = "Tool execution failed:"
    if content.startswith(prefix):
        return content[len(prefix):].strip()[:1000]
    return None


def apply_tool_results_policy(record: dict, policy: dict,
                              raw_results: dict[str, dict],
                              already_policy: bool = False) -> tuple[dict, dict]:
    stats = {"truncated": 0, "worked": 0, "failed": 0,
             "original_chars": 0, "stored_chars": 0,
             "host_paths": 0, "secrets": 0}
    audit = record.setdefault("audit", {})
    audit_rows = audit.get("tool_results") or []
    by_id = {str(row.get("tool_call_id")): row for row in audit_rows}
    if len(by_id) != len(audit_rows):
        raise PolicyError(f"{record.get('id')}: duplicate tool_result ids")
    seen_results: set[str] = set()
    for msg in record.get("messages") or []:
        if msg.get("role") != "tool":
            continue
        cid = str(msg.get("tool_call_id"))
        if cid in seen_results:
            raise PolicyError(f"{record.get('id')}: duplicate tool result {cid}")
        seen_results.add(cid)
        row = by_id.get(cid)
        if row is None:
            raise PolicyError(f"{record.get('id')}: no audit row for result {cid}")
        raw = raw_results.get(cid) or {}
        content = msg.get("content")
        if not isinstance(content, str):
            content = "" if content is None else str(content)
        # Scrub public text before hashing the policy-visible original.
        content, scrub_counts = scrub_text(content, policy)
        for key in ("host_paths", "secrets"):
            stats[key] += scrub_counts[key]
        outcome = outcome_for_result(row, raw)
        if outcome == "failed":
            stats["failed"] += 1
        else:
            stats["worked"] += 1
        prefix = (policy.get("truncation") or {}).get(
            "marker_prefix", "[MEGABIT_TOOL_OUTPUT_TRUNCATED]")
        reuse_truncated = (
            msg.get("truncated") is True
            and isinstance(msg.get("original_sha256"), str)
            and len(msg["original_sha256"]) == 64
            and prefix in content
            and isinstance(msg.get("original_chars"), int)
            and int(msg["original_chars"]) > len(content)
        )
        if reuse_truncated:
            digest = str(msg["original_sha256"])
            original_chars = int(msg["original_chars"])
            stored = content
            truncated_flag = True
            dropped_chars = int(msg.get("dropped_chars") or 0)
        else:
            digest = sha256_text(content)
            original_chars = len(content)
            truncated = truncate_tool_output(content, policy)
            stored = truncated["content"]
            truncated_flag = bool(truncated["truncated"])
            dropped_chars = int(truncated["dropped_chars"])
        stats["truncated"] += 1 if truncated_flag else 0
        stats["original_chars"] += original_chars
        stats["stored_chars"] += len(stored)

        msg["content"] = stored
        msg["outcome"] = outcome
        msg["truncated"] = truncated_flag
        msg["original_chars"] = original_chars
        msg["dropped_chars"] = dropped_chars
        msg["original_sha256"] = digest

        old_sha = row.get("output_sha256")
        if old_sha is not None and old_sha != digest:
            row["raw_output_sha256"] = old_sha
        row["name"] = msg.get("name")
        row["outcome"] = outcome
        row["exit_code"] = raw.get("exit_code")
        row["output_chars"] = original_chars
        row["output_sha256"] = digest
        row["truncated"] = truncated_flag
        row["original_chars"] = original_chars
        row["stored_chars"] = len(stored)
        row["dropped_chars"] = dropped_chars
        if row.get("error") == "rejected":
            row["error"] = "tool_error"
        if outcome == "failed" and not row.get("error"):
            row["error"] = "tool_error"
        if outcome == "failed" and not row.get("error_detail"):
            detail = extract_error_detail(content)
            if detail:
                row["error_detail"] = detail
    if seen_results != set(by_id):
        raise PolicyError(
            f"{record.get('id')}: tool results and diagnostics differ in count")
    audit["tool_results"] = audit_rows
    audit["truncated_tool_results"] = stats["truncated"]
    audit["export_truncated"] = bool(stats["truncated"])
    audit["worked_tool_results"] = stats["worked"]
    audit["failed_tool_results"] = stats["failed"]
    return record, stats


def build_plan_record(record: dict) -> dict:
    first: dict | None = None
    count = 0
    for msg in record.get("messages") or []:
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            if fn.get("name") != "todo_write":
                continue
            count += 1
            if first is None:
                args = fn.get("arguments")
                todos = args.get("todos") if isinstance(args, dict) else None
                steps = []
                if isinstance(todos, list):
                    for todo in todos:
                        if isinstance(todo, dict):
                            steps.append({
                                "id": todo.get("id"),
                                "title": todo.get("title"),
                                "status": todo.get("status"),
                            })
                first = {
                    "detected": True,
                    "kind": "todo_list",
                    "source": "todo_write",
                    "call_id": call.get("id"),
                    "steps": steps,
                    "todo_update_count": 0,
                }
    if first is None:
        return {
            "detected": False,
            "kind": "none",
            "source": "none",
            "call_id": None,
            "steps": [],
            "todo_update_count": 0,
        }
    first["todo_update_count"] = count
    return first


def build_selection_records(record: dict) -> list[dict]:
    tool_names = sorted({
        str((t.get("function") or {}).get("name"))
        for t in record.get("tools") or []
        if isinstance(t, dict)
    })
    result_by_id = {
        str(m.get("tool_call_id")): m for m in record.get("messages") or []
        if m.get("role") == "tool"
    }
    records: list[dict] = []
    previous_id: str | None = None
    previous_outcome: str | None = None
    index = 0
    for msg in record.get("messages") or []:
        if msg.get("role") != "assistant":
            continue
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            args = fn.get("arguments")
            valid_args = isinstance(args, dict)
            result = result_by_id.get(str(call.get("id")))
            result_outcome = result.get("outcome") if result else None
            after_failure = previous_outcome == "failed"
            records.append({
                "call_index": index,
                "tool_call_id": call.get("id"),
                "tool": fn.get("name"),
                "available_tools": tool_names,
                "previous_tool_call_id": previous_id,
                "previous_outcome": previous_outcome,
                "after_failure": after_failure,
                "is_recovery": after_failure,
                "result_outcome": result_outcome,
                "recovered": after_failure and result_outcome == "worked",
                "arguments_valid": valid_args and call.get("parse_status") != "error",
                "argument_keys": sorted(args.keys()) if valid_args else [],
            })
            previous_id = call.get("id")
            previous_outcome = result_outcome
            index += 1
    return records


def sanitize_test_text(text: str, policy: dict) -> tuple[str, int]:
    """Drop test-path bullet lines and scrub test paths in other lines."""
    kept: list[str] = []
    hits = 0
    for line in text.splitlines():
        if re.match(r"^\s*[-*]\s", line) and has_test_access(
                line, policy, include_runners=False):
            hits += 1
            continue
        cleaned, n = scrub_test_paths_text(line, policy)
        kept.append(cleaned)
        hits += n
    suffix = "\n" if text.endswith("\n") else ""
    return "\n".join(kept) + suffix, hits


def sanitize_episode_docs(root: Path, policy: dict) -> int:
    """Scrub test paths from public episode support files."""
    hits = 0
    for ep_dir in sorted((root / "episodes").iterdir()):
        if not ep_dir.is_dir():
            continue
        for name in ("ticket.md", "hints.md", "briefing.md"):
            path = ep_dir / name
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            cleaned, n = sanitize_test_text(text, policy)
            if cleaned != text:
                path.write_text(cleaned, encoding="utf-8")
            hits += n
    return hits


def redact_oracle_access(record: dict,
                         policy: dict) -> tuple[dict, dict]:
    """Remove tool calls that touch seeded tests and scrub test paths.

    A call is removed with its paired result when its arguments read, search,
    list, edit or run a test path, or invoke a test runner.  This prevents a
    training trace from teaching a future model to read hidden tests.  The
    removed count is recorded in ``audit.oracle_test_calls_removed``.
    """
    rec = copy.deepcopy(record)
    messages = rec.get("messages") or []
    results = {str(m.get("tool_call_id")): str(m.get("content") or "")
               for m in messages if m.get("role") == "tool"}
    remove_ids: set[str] = set()
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            args = fn.get("arguments")
            args_text = (args if isinstance(args, str)
                         else json.dumps(args, ensure_ascii=False, sort_keys=True))
            cid = str(call.get("id") or "")
            result = results.get(cid, "")
            doc_read = any(token in args_text for token in
                           ("/megabit/", "briefing", "ticket", "hints"))
            if has_test_access(args_text, policy, include_runners=True):
                remove_ids.add(cid)
            elif not doc_read and has_test_access(
                    result, policy, include_runners=False):
                remove_ids.add(cid)
    removed_messages = 0
    kept: list[dict] = []
    for msg in messages:
        role = msg.get("role")
        if role == "tool" and str(msg.get("tool_call_id")) in remove_ids:
            removed_messages += 1
            continue
        if role == "assistant" and msg.get("tool_calls"):
            before = len(msg.get("tool_calls") or [])
            calls = [c for c in (msg.get("tool_calls") or [])
                     if str(c.get("id") or "") not in remove_ids]
            if len(calls) != before:
                if calls:
                    msg["tool_calls"] = calls
                else:
                    msg.pop("tool_calls", None)
                    if not str(msg.get("content") or "").strip() \
                            and not str(msg.get("reasoning_content") or "").strip():
                        removed_messages += 1
                        continue
            kept.append(msg)
            continue
        kept.append(msg)
    kept, path_hits = scrub_test_paths(kept, policy)
    rec["messages"] = kept
    audit = rec.setdefault("audit", {})
    audit["tool_results"] = [
        row for row in (audit.get("tool_results") or [])
        if str(row.get("tool_call_id")) not in remove_ids]
    if kept:
        source = rec.setdefault("source", {})
        source["ticket_sha256"] = sha256_text(str(kept[0].get("content") or ""))
    removed_calls = len(remove_ids)
    prior_calls = 0
    prior_paths = 0
    if record.get("policy_version") == POLICY_VERSION:
        prior_calls = int(audit.get("oracle_test_calls_removed") or 0)
        prior_paths = int(audit.get("oracle_test_paths_scrubbed") or 0)
    removed_calls += prior_calls
    path_hits = int(path_hits) + prior_paths
    audit["oracle_redacted"] = bool(removed_calls or path_hits)
    audit["oracle_test_calls_removed"] = removed_calls
    audit["oracle_test_paths_scrubbed"] = int(path_hits)
    return rec, {"oracle_calls": removed_calls,
                 "oracle_messages": removed_messages,
                 "oracle_paths": int(path_hits)}


def annotate_record(record: dict) -> dict:
    audit = record.setdefault("audit", {})
    messages = record.get("messages") or []
    audit["message_count"] = len(messages)
    audit["tool_calls"] = sum(
        len(msg.get("tool_calls") or [])
        for msg in messages if msg.get("role") == "assistant")
    audit["oracle_redacted"] = bool(audit.get("oracle_redacted"))
    audit["oracle_test_calls_removed"] = int(
        audit.get("oracle_test_calls_removed") or 0)
    audit["oracle_test_paths_scrubbed"] = int(
        audit.get("oracle_test_paths_scrubbed") or 0)
    plan = build_plan_record(record)
    audit["plan_record"] = plan
    audit["has_plan_annotation"] = bool(plan["detected"])
    audit["selection_records"] = build_selection_records(record)
    multi = [
        msg for msg in record.get("messages") or []
        if msg.get("role") == "assistant"
        and len(msg.get("tool_calls") or []) > 1
    ]
    audit["multi_call_turns"] = len(multi)
    audit["multi_call_empty_content_turns"] = sum(
        1 for msg in multi if not str(msg.get("content") or "").strip())
    reasoning_messages = 0
    reasoning_chars = 0
    for msg in record.get("messages") or []:
        value = msg.get("reasoning_content")
        if isinstance(value, str) and value:
            reasoning_messages += 1
            reasoning_chars += len(value)
    audit["reasoning_messages"] = reasoning_messages
    audit["reasoning_chars"] = reasoning_chars
    audit["reasoning_source"] = "provider" if reasoning_messages else "unavailable"
    return record


def process_record(record: dict, policy: dict,
                   raw_results: dict[str, dict],
                   raw_call_names: dict[str, str] | None = None
                   ) -> tuple[dict, dict]:
    stats: Counter[str] = Counter()
    already_policy = record.get("policy_version") == POLICY_VERSION
    # Scrub paths and secrets everywhere in the public-facing record first.
    record, scrub_counts = scrub_record(copy.deepcopy(record), policy)
    for key in ("host_paths", "secrets"):
        stats[key] += scrub_counts[key]
    record, _ = canonicalize_record_tools(record, policy)
    if raw_call_names:
        # Count exactly the raw alias names in this attempt's exported calls.
        counted: Counter[str] = Counter()
        for msg in record.get("messages") or []:
            for call in msg.get("tool_calls") or []:
                cid = str(call.get("id") or "")
                raw_name = raw_call_names.get(cid)
                canonical = str((call.get("function") or {}).get("name") or "")
                if raw_name and raw_name != canonical:
                    counted[raw_name] += 1
        aliases = dict(sorted(counted.items()))
    else:
        aliases = {}
    stats["aliases"] += sum(aliases.values())
    record["audit"]["tool_aliases_applied"] = aliases
    record, tool_stats = apply_tool_results_policy(
        record, policy, raw_results, already_policy=already_policy)
    for key in ("truncated", "worked", "failed", "original_chars",
                "stored_chars", "host_paths", "secrets"):
        stats[key] += tool_stats[key]
    record = annotate_record(record)
    record["policy_version"] = POLICY_VERSION
    if record.get("schema_version") != 2:
        raise PolicyError(f"{record.get('id')}: schema_version is not 2")
    record = project_public_record(record)
    problems = validate_record(record)
    if problems:
        raise PolicyError(f"{record.get('id')}: " + "; ".join(problems[:8]))
    return record, dict(stats)


def backup_files(root: Path, backup_dir: Path, files: list[Path]) -> None:
    for path in files:
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        target = backup_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def update_metadata(root: Path, rows_by_id: dict[str, dict],
                    record_bytes: dict[str, bytes], counts_new: dict,
                    policy: dict) -> None:
    catalog_path = root / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog["policy_version"] = POLICY_VERSION
    for row in catalog.get("records") or []:
        rid = row.get("record_id")
        if rid in rows_by_id:
            row.update(rows_by_id[rid])
    catalog["records_count"] = len(catalog.get("records") or [])
    dump_json(catalog_path, catalog)

    ledger_path = root / "ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    ledger["policy_version"] = POLICY_VERSION
    for entry in ledger.get("attempts") or []:
        rid = entry.get("record_id")
        if rid in rows_by_id:
            row = rows_by_id[rid]
            entry["message_count"] = int(row.get("messages", 0))
            entry["tool_calls"] = int(row.get("tool_calls", 0))
            entry["use"] = row.get("use")
            entry["outcome"] = row.get("outcome")
            entry["reasons"] = list(row.get("reasons") or [])
    ledger_attempts = ledger.get("attempts") or []
    totals = ledger.setdefault("totals", {})
    totals["attempts"] = len(ledger_attempts)
    totals["exported_tool_calls"] = sum(
        int(x.get("tool_calls", 0)) for x in ledger_attempts if x.get("exported"))
    totals["raw_tool_calls"] = sum(
        int(x.get("raw_tool_calls", 0)) for x in ledger_attempts)
    dump_json(ledger_path, ledger)

    for pool in ("sft", "cpt", "research", "quarantine"):
        split_path = root / "splits" / f"{pool}.json"
        split = json.loads(split_path.read_text(encoding="utf-8"))
        for row in split.get("records") or []:
            rid = row.get("record_id")
            if rid in rows_by_id:
                row.update(rows_by_id[rid])
        rows_now = split.get("records") or []
        split["count"] = len(rows_now)
        split["messages"] = sum(int(x.get("messages", 0)) for x in rows_now)
        split["tool_calls"] = sum(int(x.get("tool_calls", 0)) for x in rows_now)
        dump_json(split_path, split)

    for ep_dir in sorted((root / "episodes").iterdir()):
        fin_path = ep_dir / "finalization.json"
        if not fin_path.is_file():
            continue
        fin = json.loads(fin_path.read_text(encoding="utf-8"))
        fin["policy_version"] = POLICY_VERSION
        changed = False
        for row in fin.get("records") or []:
            rid = row.get("record_id")
            if rid in rows_by_id:
                row.update(rows_by_id[rid])
                changed = True
        for entry in fin.get("ledger") or []:
            rid = entry.get("record_id")
            if rid in rows_by_id:
                row = rows_by_id[rid]
                entry["message_count"] = int(row.get("messages", 0))
                entry["tool_calls"] = int(row.get("tool_calls", 0))
                entry["use"] = row.get("use")
                entry["outcome"] = row.get("outcome")
                entry["reasons"] = list(row.get("reasons") or [])
        if changed:
            counts = fin.setdefault("counts", {})
            truncated = 0
            ep_messages = 0
            ep_calls = 0
            ep_provider = 0
            for rec_id, raw in record_bytes.items():
                if rec_id.startswith(ep_dir.name + ":"):
                    rec = json.loads(raw.decode("utf-8"))
                    audit = rec.get("audit", {})
                    truncated += int(audit.get("truncated_tool_results", 0))
                    ep_messages += int(audit.get("message_count", 0))
                    ep_calls += int(audit.get("tool_calls", 0))
                    ep_provider += int(audit.get("provider_events_removed", 0))
            counts["truncated_tool_results"] = truncated
            counts["messages"] = ep_messages
            counts["tool_calls"] = ep_calls
            counts["provider_events_removed"] = ep_provider
            counts["ledger_provider_events_removed"] = sum(
                int(x.get("provider_events_removed", 0))
                for x in fin.get("ledger") or [])
            dump_json(fin_path, fin)

    provenance: dict[str, dict] = {}
    for raw in record_bytes.values():
        rec = json.loads(raw.decode("utf-8"))
        ep = str(rec.get("episode_id") or "")
        prov = rec.get("provenance") or {}
        if ep and ep not in provenance:
            provenance[ep] = {
                "repo_name": prov.get("repo_name"),
                "repo_url": prov.get("repo_url"),
                "license_spdx": prov.get("license_spdx"),
            }
    dump_json(root / "provenance.json", {
        "schema": 1,
        "policy_version": POLICY_VERSION,
        "episodes": dict(sorted(provenance.items())),
    })

    dump_json(root / "counts.json", counts_new)


def build_counts(root: Path, records: list[dict], row_updates: dict[str, dict],
                 policy: dict) -> dict:
    old = json.loads((root / "counts.json").read_text(encoding="utf-8"))
    tool_counts: Counter[str] = Counter()
    alias_total: Counter[str] = Counter()
    repo_counts: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    model_families: Counter[str] = Counter()
    pools: Counter[str] = Counter()
    messages = 0
    public_messages = 0
    kept_rejections = 0
    episodes: set[str] = set()
    calls = 0
    truncated = 0
    failed = 0
    worked = 0
    plan_detected = 0
    plan_records = 0
    selection_records = 0
    reasoning_records = 0
    reasoning_messages = 0
    multi_call_turns = 0
    multi_call_empty = 0
    max_original = 0
    max_stored = 0
    no_tool = 0
    public_host_hits = 0
    public_secret_hits = 0
    provider_events = 0
    oracle_removed = 0
    oracle_scrubbed = 0
    oracle_records = 0
    for rec in records:
        audit = rec.get("audit") or {}
        pools[str(audit.get("use"))] += 1
        provider_events += int(audit.get("provider_events_removed", 0))
        oracle_removed += int(audit.get("oracle_test_calls_removed", 0))
        oracle_scrubbed += int(audit.get("oracle_test_paths_scrubbed", 0))
        if audit.get("oracle_redacted"):
            oracle_records += 1
        outcomes[str(audit.get("outcome"))] += 1
        episodes.add(str(rec.get("episode_id") or ""))
        rec_messages = len(rec.get("messages") or [])
        messages += rec_messages
        if audit.get("use") != "quarantine":
            public_messages += rec_messages
        kept_rejections += int(audit.get("kept_rejections", 0))
        rec_calls = 0
        for msg in rec.get("messages") or []:
            for c in msg.get("tool_calls") or []:
                rec_calls += 1
                name = str((c.get("function") or {}).get("name"))
                tool_counts[name] += 1
            if msg.get("role") == "tool":
                max_original = max(max_original, int(msg.get("original_chars", 0)))
                max_stored = max(max_stored, len(str(msg.get("content") or "")))
        calls += rec_calls
        if rec_calls == 0:
            no_tool += 1
        for name, n in (audit.get("tool_aliases_applied") or {}).items():
            alias_total[name] += int(n)
        prov = rec.get("provenance") or {}
        repo_counts[str(prov.get("repo_name") or "unknown")] += 1
        family = prov.get("model_family")
        if family:
            model_families[str(family)] += 1
        if audit.get("use") != "quarantine":
            findings = scan_text(json.dumps(rec, ensure_ascii=False), policy)
            public_host_hits += sum(1 for f in findings if f.startswith("host_path:"))
            public_secret_hits += sum(1 for f in findings if f.startswith("secret:"))
        truncated += int(audit.get("truncated_tool_results", 0))
        failed += int(audit.get("failed_tool_results", 0))
        worked += int(audit.get("worked_tool_results", 0))
        plan_records += 1 if isinstance(audit.get("plan_record"), dict) else 0
        if (audit.get("plan_record") or {}).get("detected"):
            plan_detected += 1
        selection_records += len(audit.get("selection_records") or [])
        if int(audit.get("reasoning_messages", 0)) > 0:
            reasoning_records += 1
        reasoning_messages += int(audit.get("reasoning_messages", 0))
        multi_call_turns += int(audit.get("multi_call_turns", 0))
        multi_call_empty += int(audit.get("multi_call_empty_content_turns", 0))

    ledger = json.loads((root / "ledger.json").read_text(encoding="utf-8"))
    ledger_attempts = ledger.get("attempts") or []
    ledger_totals = ledger.get("totals") or {}
    raw_alias_total: Counter[str] = Counter()
    aliases = alias_map(policy)
    for raw_path in sorted((root / "private" / "raw").glob(
            "*/*.episode.jsonl")):
        with raw_path.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                ev = json.loads(line)
                if ev.get("type") != "tool_call":
                    continue
                raw_name = str(ev.get("name") or "")
                if raw_name in aliases:
                    raw_alias_total[raw_name] += 1
    counts = dict(old)
    counts.pop("clean_tool_calls", None)
    counts.update({
        "episodes": len(episodes),
        "attempts": len(ledger_attempts),
        "raw_tool_calls": int(ledger_totals.get("raw_tool_calls", 0)),
        "public_messages": public_messages,
        "provider_events_removed": provider_events,
        "ledger_provider_events_removed": sum(
            int(a.get("provider_events_removed", 0)) for a in ledger_attempts),
        "oracle_test_calls_removed": oracle_removed,
        "oracle_test_paths_scrubbed": oracle_scrubbed,
        "oracle_redacted_records": oracle_records,
        "raw_tool_aliases_folded": dict(sorted(raw_alias_total.items())),
        "harness_notices_removed": sum(
            int(a.get("harness_notices_removed", 0)) for a in ledger_attempts),
        "kept_rejections": kept_rejections,
        "policy_version": POLICY_VERSION,
        "pools_detail": {p: pools.get(p, 0) for p in
                         ("sft", "cpt", "research", "quarantine")},
        "outcomes": dict(sorted(outcomes.items())),
        "tool_counts": dict(sorted(tool_counts.items())),
        "tool_aliases_folded": dict(sorted(alias_total.items())),
        "repo_counts": dict(sorted(repo_counts.items())),
        "model_families": dict(sorted(model_families.items())),
        "truncated_tool_results": truncated,
        "failed_tool_results": failed,
        "worked_tool_results": worked,
        "longest_tool_result_original_chars": max_original,
        "longest_tool_result_stored_chars": max_stored,
        "tool_output_cap_chars": int((policy.get("truncation") or {}).get(
            "cap_chars", 8000)),
        "plan_records": plan_records,
        "plan_detected": plan_detected,
        "selection_records": selection_records,
        "reasoning_records": reasoning_records,
        "reasoning_messages": reasoning_messages,
        "multi_call_turns": multi_call_turns,
        "multi_call_empty_content_turns": multi_call_empty,
        "no_tool_records": no_tool,
        "public_host_path_occurrences": public_host_hits,
        "public_secret_occurrences": public_secret_hits,
    })
    counts["records"] = len(records)
    counts["messages"] = messages
    counts["tool_calls"] = calls
    counts["by_pool"] = {p: pools.get(p, 0) for p in
                         ("sft", "cpt", "research", "quarantine")}
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    ap.add_argument("--policy", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backup-dir", default=None)
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    policy = load_policy(args.policy)
    if policy.get("policy_version") != POLICY_VERSION:
        print(f"policy version {policy.get('policy_version')} != "
              f"record contract {POLICY_VERSION}", file=sys.stderr)
        return 2

    source_rows = load_records(root)
    if not source_rows:
        print("no records found", file=sys.stderr)
        return 2
    new_records: list[dict] = []
    record_bytes: dict[str, bytes] = {}
    changed_records = 0
    row_updates: dict[str, dict] = {}
    totals: Counter[str] = Counter()
    per_record: list[dict] = []
    for pool, path, row, rec in source_rows:
        raw_results = load_raw_results(root, rec)
        raw_call_names = load_raw_call_names(root, rec)
        ticket_path = (root / "episodes" / str(rec.get("episode_id"))
                       / "ticket.md")
        if ticket_path.is_file() and rec.get("messages"):
            ticket_text = sanitize_test_text(
                ticket_path.read_text(encoding="utf-8"), policy)[0].strip()
            rec["messages"][0]["content"] = ticket_text
        rec, redaction = redact_oracle_access(rec, policy)
        new_rec, stats = process_record(
            rec, policy, raw_results, raw_call_names)
        for key, value in redaction.items():
            stats[key] = int(stats.get(key, 0)) + int(value)
        raw = dump_record(new_rec)
        if raw != path.read_bytes():
            changed_records += 1
        new_records.append(new_rec)
        record_bytes[new_rec["id"]] = raw
        updated = copy.deepcopy(row)
        updated["sha256"] = sha256_bytes(raw)
        updated["bytes"] = len(raw)
        updated["messages"] = len(new_rec.get("messages") or [])
        updated["tool_calls"] = len(new_rec.get("audit", {}).get(
            "selection_records") or [])
        updated["outcome"] = new_rec.get("audit", {}).get("outcome")
        updated["use"] = new_rec.get("audit", {}).get("use")
        updated["reasons"] = list(new_rec.get("audit", {}).get("reasons") or [])
        row_updates[new_rec["id"]] = updated
        for key, value in stats.items():
            totals[key] += int(value)
        per_record.append({
            "record_id": new_rec["id"],
            "alias_folded": stats.get("aliases", 0),
            "truncated": stats.get("truncated", 0),
            "failed_results": stats.get("failed", 0),
            "host_paths_scrubbed": stats.get("host_paths", 0),
            "secrets_scrubbed": stats.get("secrets", 0),
            "oracle_calls_removed": stats.get("oracle_calls", 0),
            "oracle_paths_scrubbed": stats.get("oracle_paths", 0),
        })

    if len(new_records) != len(source_rows):
        raise PolicyError("record count changed")
    counts_new = build_counts(root, new_records, row_updates, policy)

    # Audit the new tree in memory for dangerous paths before writing.
    for rec in new_records:
        public = rec.get("audit", {}).get("use") != "quarantine"
        if public:
            text = json.dumps(rec, ensure_ascii=False)
            findings = scan_text(text, policy)
            if findings:
                raise PolicyError(
                    f"{rec.get('id')}: public text still has sensitive data: "
                    f"{findings[:3]}")

    report = {
        "policy_version": POLICY_VERSION,
        "records": len(new_records),
        "totals": dict(totals),
        "changed_records": changed_records,
        "sample": per_record[:3],
    }
    if not args.apply:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0

    backup_dir = Path(args.backup_dir).resolve() if args.backup_dir else (
        root / ".backups" / f"pre-{POLICY_VERSION}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}")
    files_to_backup = [path for _, path, _, _ in source_rows]
    files_to_backup += [root / "catalog.json", root / "ledger.json",
                        root / "counts.json"]
    files_to_backup += [root / "splits" / f"{p}.json" for p in
                        ("sft", "cpt", "research", "quarantine")]
    files_to_backup += [ep / "finalization.json"
                        for ep in (root / "episodes").iterdir()
                        if (ep / "finalization.json").is_file()]
    files_to_backup += [ep / name for ep in (root / "episodes").iterdir()
                        for name in ("ticket.md", "hints.md", "briefing.md")
                        if (ep / name).is_file()]
    files_to_backup += [root / "provenance.json", root / "README.md",
                        root / "DATA_CARD.md", root / "THIRD_PARTY_NOTICES.md",
                        root / "splits" / "README.md"]
    backup_files(root, backup_dir, files_to_backup)
    print(f"backup: {backup_dir}")
    sanitize_episode_docs(root, policy)

    for new_rec in new_records:
        rid = new_rec["id"]
        # Find the original path from source rows.
        path = next(p for _, p, row, _ in source_rows
                    if row.get("record_id") == rid)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(record_bytes[rid])
        os.replace(tmp, path)

    update_metadata(root, row_updates, record_bytes, counts_new, policy)
    from render_docs import write_docs
    write_docs(root)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
