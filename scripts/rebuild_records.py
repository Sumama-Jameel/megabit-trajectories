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
    load_policy,
    public_files,
    scan_text,
    scrub_record,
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
            already_policy and msg.get("truncated") is True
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


def annotate_record(record: dict) -> dict:
    audit = record.setdefault("audit", {})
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
                   raw_results: dict[str, dict]) -> tuple[dict, dict]:
    stats: Counter[str] = Counter()
    already_policy = record.get("policy_version") == POLICY_VERSION
    prior_aliases = dict((record.get("audit") or {}).get(
        "tool_aliases_applied") or {})
    # Scrub paths and secrets everywhere in the public-facing record first.
    record, scrub_counts = scrub_record(copy.deepcopy(record), policy)
    for key in ("host_paths", "secrets"):
        stats[key] += scrub_counts[key]
    record, aliases = canonicalize_record_tools(record, policy)
    if already_policy:
        merged = Counter(prior_aliases)
        merged.update(aliases)
        aliases = dict(sorted(merged.items()))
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
    dump_json(ledger_path, ledger)

    for pool in ("sft", "cpt", "research", "quarantine"):
        split_path = root / "splits" / f"{pool}.json"
        split = json.loads(split_path.read_text(encoding="utf-8"))
        for row in split.get("records") or []:
            rid = row.get("record_id")
            if rid in rows_by_id:
                row.update(rows_by_id[rid])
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
        if changed:
            counts = fin.setdefault("counts", {})
            truncated = 0
            for rec_id, raw in record_bytes.items():
                if rec_id.startswith(ep_dir.name + ":"):
                    rec = json.loads(raw.decode("utf-8"))
                    truncated += int(rec.get("audit", {}).get(
                        "truncated_tool_results", 0))
            counts["truncated_tool_results"] = truncated
            dump_json(fin_path, fin)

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
    for rec in records:
        audit = rec.get("audit") or {}
        pools[str(audit.get("use"))] += 1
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
    counts = dict(old)
    counts.pop("clean_tool_calls", None)
    counts.update({
        "episodes": len(episodes),
        "attempts": len(ledger_attempts),
        "raw_tool_calls": int(ledger_totals.get("raw_tool_calls", 0)),
        "public_messages": public_messages,
        "provider_events_removed": sum(
            int(a.get("provider_events_removed", 0)) for a in ledger_attempts),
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
        new_rec, stats = process_record(rec, policy, raw_results)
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
        row_updates[new_rec["id"]] = updated
        for key, value in stats.items():
            if key in ("original_chars", "stored_chars"):
                totals[key] += int(value)
            else:
                totals[key] += int(value)
        per_record.append({
            "record_id": new_rec["id"],
            "alias_folded": stats.get("aliases", 0),
            "truncated": stats.get("truncated", 0),
            "failed_results": stats.get("failed", 0),
            "host_paths_scrubbed": stats.get("host_paths", 0),
            "secrets_scrubbed": stats.get("secrets", 0),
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
    backup_files(root, backup_dir, files_to_backup)
    print(f"backup: {backup_dir}")

    for new_rec in new_records:
        rid = new_rec["id"]
        # Find the original path from source rows.
        path = next(p for _, p, row, _ in source_rows
                    if row.get("record_id") == rid)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(record_bytes[rid])
        os.replace(tmp, path)

    update_metadata(root, row_updates, record_bytes, counts_new, policy)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
