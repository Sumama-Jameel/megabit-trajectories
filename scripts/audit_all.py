#!/usr/bin/env python3
"""Strict, read-only release audit for MegaBit Trajectories.

Checks the full complaint list, shared policy, docs, and measured coverage.
Exit 0 only when every hard gate passes.  It never writes source files.
Use --report to write a safe JSON audit report.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from dataset_policy import (  # noqa: E402
    alias_map,
    has_test_access,
    load_policy,
    public_files,
    scan_text,
    sha256_text,
)
from docs_check import check_docs  # noqa: E402
from record_contract import (  # noqa: E402
    LEGACY_MODEL_EXCEPTIONS,
    POLICY_VERSION,
    TRUNCATION_MARKER,
    public_model_family,
    raw_payload_events,
    served_model_families,
    validate_record,
)
from verify import verify_corpus  # noqa: E402


def read_jsonl(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rec = json.loads(line)
                if isinstance(rec, dict):
                    return rec
    raise ValueError(f"{path}: empty")


def load_splits(root: Path) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for pool in ("sft", "cpt", "research", "quarantine"):
        doc = json.loads((root / "splits" / f"{pool}.json").read_text(
            encoding="utf-8"))
        for row in doc.get("records") or []:
            out.append((pool, row))
    return out


def scan_raw_corrupt(root: Path) -> int | None:
    raw_root = root / "private" / "raw"
    if not raw_root.is_dir():
        return None
    count = 0
    for path in sorted(raw_root.glob("*/*.episode.jsonl")):
        for line in path.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("type") != "tool_call":
                continue
            if event.get("args_corrupt") or not isinstance(event.get("args"), dict):
                count += 1
    return count


def model_family_from_header(value: Any) -> str:
    text = str(value or "")
    if text.endswith(":free"):
        text = text[:-5]
    return text


def model_family_from_event(value: Any, expected: str) -> str:
    text = str(value or "")
    if text.endswith(":free"):
        text = text[:-5]
    if text == expected or text.endswith("/" + expected):
        return expected
    return text.split("/")[-1]


def audit_corpus(root: Path, policy_path: str | None = None) -> dict[str, Any]:
    policy = load_policy(policy_path)
    problems: list[str] = []
    if policy.get("policy_version") != POLICY_VERSION:
        problems.append(
            f"policy version {policy.get('policy_version')} != {POLICY_VERSION}")
    if policy.get("schema_version") != 2:
        problems.append("policy schema_version is not 2")

    raw_present = (root / "private" / "raw").is_dir()
    verify_report = verify_corpus(root, require_raw=raw_present)
    for problem in verify_report.get("problems") or []:
        problems.append(f"verify: {problem}")

    counts = json.loads((root / "counts.json").read_text(encoding="utf-8"))
    if counts.get("policy_version") != POLICY_VERSION:
        problems.append("counts policy_version mismatch")
    prov_doc = json.loads((root / "provenance.json").read_text(
        encoding="utf-8"))
    observed_prov: dict[str, dict] = {}

    aliases = alias_map(policy)
    canonical = set((policy.get("tool_profiles") or {}).get(
        "canonical_tools") or [])
    cap = int((policy.get("truncation") or {}).get("cap_chars", 8000))
    marker_prefix = (policy.get("truncation") or {}).get(
        "marker_prefix", TRUNCATION_MARKER)
    outcome_values = set((policy.get("outcomes") or {}).get("values") or
                         ["worked", "failed"])

    tool_counts: Counter[str] = Counter()
    repo_counts: Counter[str] = Counter()
    pool_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    alias_total: Counter[str] = Counter()
    model_families: Counter[str] = Counter()
    state = Counter()
    public_records = 0
    measured = {
        "messages": 0,
        "tool_calls": 0,
        "selection_records": 0,
        "plan_records": 0,
        "plan_detected": 0,
        "reasoning_records": 0,
        "reasoning_messages": 0,
        "truncated_tool_results": 0,
        "failed_tool_results": 0,
        "worked_tool_results": 0,
        "kept_rejections": 0,
        "no_tool_records": 0,
        "longest_tool_result_original_chars": 0,
        "longest_tool_result_stored_chars": 0,
        "oracle_test_calls_removed": 0,
        "oracle_test_paths_scrubbed": 0,
        "oracle_redacted_records": 0,
        "provider_events_removed": 0,
    }
    seen_ids: set[str] = set()
    metadata_only = 0
    raw_event_cache: dict[str, list[dict]] = {}
    model_labels_checked = 0
    anonymous_model_labels = 0
    legacy_model_exceptions: list[str] = []
    model_mismatches: list[dict[str, Any]] = []
    rows = load_splits(root)
    for pool, row in rows:
        rid = str(row.get("record_id") or "")
        if rid in seen_ids:
            problems.append(f"{rid}: duplicate record row")
        seen_ids.add(rid)
        rel = row.get("private_path") if pool == "quarantine" else row.get("path")
        path = root / rel if rel else None
        if path is None or not path.is_file():
            if pool == "quarantine" and not raw_present:
                # Public clone: quarantine content is intentionally absent.
                # Metadata still contributes to public totals.
                metadata_only += 1
                measured["messages"] += int(row.get("messages", 0))
                measured["tool_calls"] += int(row.get("tool_calls", 0))
                measured["selection_records"] += int(row.get("tool_calls", 0))
                measured["plan_records"] += 1
                pool_counts["quarantine"] += 1
                outcome_counts[str(row.get("outcome"))] += 1
                continue
            problems.append(f"{rid}: record file is missing")
            continue
        rec = read_jsonl(path)
        if rec.get("id") != rid:
            problems.append(f"{rid}: record id mismatch")
        if rec.get("schema_version") != 2:
            problems.append(f"{rid}: schema_version is not 2")
        if rec.get("policy_version") != POLICY_VERSION:
            problems.append(f"{rid}: policy_version mismatch")
        for problem in validate_record(rec):
            problems.append(f"{rid}: {problem}")
        audit = rec.get("audit") or {}
        measured["oracle_test_calls_removed"] += int(
            audit.get("oracle_test_calls_removed") or 0)
        measured["oracle_test_paths_scrubbed"] += int(
            audit.get("oracle_test_paths_scrubbed") or 0)
        if audit.get("oracle_redacted"):
            measured["oracle_redacted_records"] += 1
        measured["provider_events_removed"] += int(
            audit.get("provider_events_removed") or 0)
        use = str(audit.get("use") or pool)
        pool_counts[use] += 1
        if use != "quarantine":
            public_records += 1
        outcome_counts[str(audit.get("outcome"))] += 1
        messages = rec.get("messages") or []
        measured["messages"] += len(messages)
        calls = [
            call for msg in messages if msg.get("role") == "assistant"
            for call in (msg.get("tool_calls") or [])
        ]
        measured["tool_calls"] += len(calls)
        if not calls:
            measured["no_tool_records"] += 1

        tool_defs = {
            str((t.get("function") or {}).get("name"))
            for t in rec.get("tools") or [] if isinstance(t, dict)
        }
        for name in tool_defs:
            if name in aliases:
                problems.append(f"{rid}: alias tool definition remains: {name}")
            if name not in canonical:
                problems.append(f"{rid}: unknown tool definition: {name}")
        for call in calls:
            fn = call.get("function") or {}
            name = str(fn.get("name"))
            tool_counts[name] += 1
            if name in aliases:
                problems.append(f"{rid}: alias tool call remains: {name}")
            if name not in canonical:
                problems.append(f"{rid}: unknown tool call: {name}")
            if "name" in call or "arguments" in call:
                problems.append(f"{rid}: flat call fields remain")
            arg_text = json.dumps(fn.get("arguments") or {},
                                  ensure_ascii=False, sort_keys=True)
            if has_test_access(arg_text, policy, include_runners=True):
                problems.append(f"{rid}: test-access call remains: {name}")

        selection = audit.get("selection_records") or []
        measured["selection_records"] += len(selection)
        if len(selection) != len(calls):
            problems.append(f"{rid}: selection record count mismatch")
        else:
            for i, (entry, call) in enumerate(zip(selection, calls)):
                if not isinstance(entry, dict):
                    problems.append(f"{rid}: selection record {i} is not an object")
                    continue
                if entry.get("call_index") != i:
                    problems.append(f"{rid}: selection index {i} mismatch")
                if entry.get("tool_call_id") != call.get("id"):
                    problems.append(f"{rid}: selection id {i} mismatch")
                if entry.get("tool") != (call.get("function") or {}).get("name"):
                    problems.append(f"{rid}: selection tool {i} mismatch")
                for field in ("available_tools", "previous_outcome",
                              "after_failure", "is_recovery", "result_outcome",
                              "recovered", "arguments_valid", "argument_keys"):
                    if field not in entry:
                        problems.append(f"{rid}: selection record {i} lacks {field}")

        plan = audit.get("plan_record")
        measured["plan_records"] += 1 if isinstance(plan, dict) else 0
        if not isinstance(plan, dict):
            problems.append(f"{rid}: plan_record is missing")
        else:
            if not isinstance(plan.get("detected"), bool):
                problems.append(f"{rid}: plan_record.detected is not boolean")
            if audit.get("has_plan_annotation") != bool(plan.get("detected")):
                problems.append(f"{rid}: plan annotation flag mismatch")
            if plan.get("detected"):
                measured["plan_detected"] += 1
                if not isinstance(plan.get("steps"), list):
                    problems.append(f"{rid}: detected plan has no steps list")
        reasoning_messages = sum(
            1 for msg in messages
            if isinstance(msg.get("reasoning_content"), str)
            and msg.get("reasoning_content")
        )
        measured["reasoning_messages"] += reasoning_messages
        if reasoning_messages:
            measured["reasoning_records"] += 1
        expected_source = "provider" if reasoning_messages else "unavailable"
        if audit.get("reasoning_source") != expected_source:
            problems.append(f"{rid}: reasoning_source does not match content")
        if audit.get("reasoning_messages") != reasoning_messages:
            problems.append(f"{rid}: reasoning_messages count mismatch")
        for name, n in (audit.get("tool_aliases_applied") or {}).items():
            alias_total[str(name)] += int(n)

        prov = rec.get("provenance") or {}
        observed_prov[str(rec.get("episode_id") or "")] = {
            "repo_name": prov.get("repo_name"),
            "repo_url": prov.get("repo_url"),
            "license_spdx": prov.get("license_spdx"),
        }
        repo_counts[str(prov.get("repo_name") or "unknown")] += 1
        if prov.get("model_family"):
            model_families[str(prov["model_family"])] += 1
        if raw_present:
            ep = str(rec.get("episode_id") or "")
            if ep not in raw_event_cache:
                raw_path = root / "private" / "raw" / ep / f"{ep}.episode.jsonl"
                raw_event_cache[ep] = (
                    [json.loads(line) for line in
                     raw_path.read_text(encoding="utf-8").split("\n")
                     if line.strip()] if raw_path.is_file() else []
                )
            events = raw_event_cache[ep]
            if events:
                model_labels_checked += 1
                raw_names = {
                    str(ev.get("tool_call_id")): str(ev.get("name") or "")
                    for ev in events if ev.get("type") == "tool_call"
                    and ev.get("tool_call_id") is not None
                }
                expected_aliases: Counter[str] = Counter()
                for call in calls:
                    cid = str(call.get("id") or "")
                    raw_name = raw_names.get(cid)
                    canonical_name = str(
                        (call.get("function") or {}).get("name") or "")
                    if raw_name and raw_name != canonical_name:
                        expected_aliases[raw_name] += 1
                if dict(sorted(expected_aliases.items())) != dict(sorted(
                        (audit.get("tool_aliases_applied") or {}).items())):
                    problems.append(
                        f"{rid}: alias counts differ from raw tool-call ids")
                source = rec.get("source") or {}
                start = int(source.get("event_start", 0))
                end = int(source.get("event_end", len(events)))
                try:
                    payload_events = raw_payload_events(events)
                except ValueError as exc:
                    problems.append(f"{rid}: {exc}")
                    payload_events = []
                event_families = served_model_families(
                    payload_events[start:end])
                header_model = (events[0].get("model")
                                if events[0].get("type") == "episode_header"
                                else None)
                header_family = (public_model_family(header_model)
                                 if header_model else "")
                prov_family = str(prov.get("model_family") or "")
                audit_families = list(audit.get("model_families") or [])
                reasons = set(audit.get("reasons") or [])
                mismatch_reason = "model_label_mismatch" in reasons
                use = str(audit.get("use") or pool)
                raw_sha = str(source.get("raw_sha256") or "")
                legacy = LEGACY_MODEL_EXCEPTIONS.get(rid)
                legacy_ok = bool(
                    legacy and legacy.get("raw_sha256") == raw_sha
                    and use in {"research", "quarantine"})
                if legacy_ok:
                    legacy_model_exceptions.append(rid)
                anonymous = prov_family.startswith("model-") and len(prov_family) == 18
                if anonymous:
                    anonymous_model_labels += 1
                if event_families:
                    expected_family = (event_families[0]
                                       if len(event_families) == 1
                                       else "mixed")
                    if prov_family != expected_family and not legacy_ok:
                        problems.append(
                            f"{rid}: provenance model_family differs from "
                            f"served event evidence: {event_families}")
                    if audit_families != event_families and not legacy_ok:
                        problems.append(
                            f"{rid}: audit.model_families differs from "
                            "served event evidence")
                elif audit_families != ([prov_family] if prov_family else []):
                    problems.append(
                        f"{rid}: audit.model_families differs from provenance")

                header_disagrees = bool(
                    header_family and event_families
                    and header_family not in event_families)
                if header_disagrees and not legacy_ok:
                    if not mismatch_reason:
                        problems.append(
                            f"{rid}: model label evidence disagrees but "
                            "model_label_mismatch is not recorded")
                    elif use in {"sft", "cpt"}:
                        problems.append(
                            f"{rid}: training record carries "
                            "model_label_mismatch")
                    elif not event_families:
                        problems.append(
                            f"{rid}: model_label_mismatch has no served-event "
                            "evidence")
                    if mismatch_reason:
                        model_mismatches.append({
                            "record_id": rid,
                            "use": use,
                            "event_families": event_families,
                            "header_family": header_family,
                            "allowed": use in {"research", "quarantine"}
                            and bool(event_families),
                        })
                elif mismatch_reason:
                    if use in {"sft", "cpt"}:
                        problems.append(
                            f"{rid}: training record carries "
                            "model_label_mismatch")
                    elif not event_families:
                        problems.append(
                            f"{rid}: model_label_mismatch has no served-event "
                            "evidence")
                    model_mismatches.append({
                        "record_id": rid,
                        "use": use,
                        "event_families": event_families,
                        "header_family": header_family,
                        "allowed": use in {"research", "quarantine"}
                        and bool(event_families),
                    })
        for msg in messages:
            if msg.get("role") == "assistant":
                for call in msg.get("tool_calls") or []:
                    if call.get("parse_status") == "error":
                        measured["kept_rejections"] += 1
        audit_rows = audit.get("tool_results") or []
        if len(audit_rows) != len([m for m in messages if m.get("role") == "tool"]):
            problems.append(f"{rid}: audit tool_results count mismatch")
        by_id = {str(x.get("tool_call_id")): x for x in audit_rows
                 if isinstance(x, dict)}
        for msg in messages:
            if msg.get("role") != "tool":
                continue
            cid = str(msg.get("tool_call_id"))
            row_tr = by_id.get(cid)
            if row_tr is None:
                problems.append(f"{rid}: no audit tool result for {cid}")
                continue
            name = msg.get("name")
            if name in aliases:
                problems.append(f"{rid}: alias result name remains: {name}")
            if name not in canonical:
                problems.append(f"{rid}: unknown result name: {name}")
            outcome = msg.get("outcome")
            if outcome not in outcome_values:
                problems.append(f"{rid}: invalid tool outcome {outcome!r}")
            if row_tr.get("outcome") != outcome:
                problems.append(f"{rid}: audit outcome mismatch for {cid}")
            if outcome == "failed":
                measured["failed_tool_results"] += 1
            else:
                measured["worked_tool_results"] += 1
            content = str(msg.get("content") or "")
            stored_len = len(content)
            original_chars = int(msg.get("original_chars") or 0)
            measured["longest_tool_result_stored_chars"] = max(
                measured["longest_tool_result_stored_chars"], stored_len)
            measured["longest_tool_result_original_chars"] = max(
                measured["longest_tool_result_original_chars"], original_chars)
            truncated = msg.get("truncated")
            marker_count = content.count(marker_prefix)
            digest = msg.get("original_sha256")
            if row_tr.get("output_sha256") != digest:
                problems.append(f"{rid}: audit output hash differs for {cid}")
            if row_tr.get("original_chars") != original_chars:
                problems.append(f"{rid}: audit original_chars differs for {cid}")
            if truncated is True:
                measured["truncated_tool_results"] += 1
                if stored_len > cap:
                    problems.append(f"{rid}: stored output over cap for {cid}")
                if marker_count != 1:
                    problems.append(f"{rid}: truncated result marker count is {marker_count} for {cid}")
                if original_chars <= stored_len or int(msg.get("dropped_chars") or 0) <= 0:
                    problems.append(f"{rid}: truncated result sizes are invalid for {cid}")
                match = re.search(r"original_sha256=([0-9a-f]{64})", content)
                if not match or match.group(1) != digest:
                    problems.append(f"{rid}: truncation marker hash mismatch for {cid}")
                if f"original_chars={original_chars}" not in content:
                    problems.append(f"{rid}: truncation marker size mismatch for {cid}")
            elif truncated is False:
                if stored_len > cap:
                    problems.append(f"{rid}: untruncated output over cap for {cid}")
                if marker_count != 0:
                    problems.append(f"{rid}: bare truncation marker for {cid}")
                if original_chars != stored_len:
                    problems.append(f"{rid}: untruncated size mismatch for {cid}")
                if digest != sha256_text(content):
                    problems.append(f"{rid}: untruncated hash mismatch for {cid}")
                if row_tr.get("truncated") is not False:
                    problems.append(f"{rid}: audit truncation flag mismatch for {cid}")
            else:
                problems.append(f"{rid}: missing truncated flag for {cid}")
            if original_chars > cap and truncated is not True:
                problems.append(f"{rid}: long original not marked truncated for {cid}")
            if original_chars <= cap and truncated is not False:
                problems.append(f"{rid}: short original marked truncated for {cid}")

        # Kept malformed call must pair to a failed result and keep raw args.
        if audit.get("kept_rejections"):
            for msg in messages:
                for call in msg.get("tool_calls") or []:
                    if call.get("parse_status") != "error":
                        continue
                    if not isinstance(call.get("arguments_raw"), str) or not call.get("arguments_raw"):
                        problems.append(f"{rid}: malformed call lost arguments_raw")
                    paired = [m for m in messages if m.get("role") == "tool"
                              and m.get("tool_call_id") == call.get("id")]
                    if len(paired) != 1:
                        problems.append(f"{rid}: malformed call pairing mismatch")
                    elif paired[0].get("outcome") != "failed":
                        problems.append(f"{rid}: malformed call outcome is not failed")

    for ep, info in observed_prov.items():
        if (prov_doc.get("episodes") or {}).get(ep) != info:
            problems.append(f"provenance.json differs from record for {ep}")
    if raw_present:
        raw_alias_total: Counter[str] = Counter()
        for events in raw_event_cache.values():
            for ev in events:
                if ev.get("type") != "tool_call":
                    continue
                raw_name = str(ev.get("name") or "")
                if raw_name in aliases:
                    raw_alias_total[raw_name] += 1
        if counts.get("raw_tool_aliases_folded") != dict(
                sorted(raw_alias_total.items())):
            problems.append("counts raw_tool_aliases_folded mismatch")

    kept_corrupt = measured["kept_rejections"]
    raw_corrupt = scan_raw_corrupt(root)
    if raw_corrupt is not None and raw_corrupt != kept_corrupt:
        problems.append(
            f"raw corrupt call count {raw_corrupt} != kept {kept_corrupt}")

    # Public file security and junk-file gates.
    host_hits = 0
    secret_hits = 0
    junk_files: list[str] = []
    for path in public_files(root):
        rel = path.relative_to(root)
        if path.suffix.lower() in {".log", ".patch", ".diff", ".sha256"}:
            junk_files.append(str(rel))
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        findings = scan_text(text, policy)
        h = sum(1 for f in findings if f.startswith("host_path:"))
        s = sum(1 for f in findings if f.startswith("secret:"))
        if h:
            host_hits += h
            problems.append(f"public host path in {rel}: {h}")
        if s:
            secret_hits += s
            problems.append(f"public secret in {rel}: {s}")
    if junk_files:
        problems.append(f"public junk files present: {junk_files[:10]}")
    if host_hits:
        problems.append(f"public host path total: {host_hits}")
    if secret_hits:
        problems.append(f"public secret total: {secret_hits}")

    # Measured counts vs counts.json.
    checks = {
        "episodes": verify_report.get("episodes"),
        "records": verify_report.get("records"),
        "attempts": int(counts.get("attempts", -1)),
        "messages": measured["messages"],
        "tool_calls": measured["tool_calls"],
        "raw_tool_calls": verify_report.get("raw_tool_calls"),
        "public_records": public_records,
        "selection_records": measured["selection_records"],
        "plan_records": measured["plan_records"],
        "plan_detected": measured["plan_detected"],
        "reasoning_records": measured["reasoning_records"],
        "reasoning_messages": measured["reasoning_messages"],
        "truncated_tool_results": measured["truncated_tool_results"],
        "failed_tool_results": measured["failed_tool_results"],
        "worked_tool_results": measured["worked_tool_results"],
        "no_tool_records": measured["no_tool_records"],
        "longest_tool_result_original_chars": measured[
            "longest_tool_result_original_chars"],
        "longest_tool_result_stored_chars": measured[
            "longest_tool_result_stored_chars"],
        "oracle_test_calls_removed": measured["oracle_test_calls_removed"],
        "oracle_test_paths_scrubbed": measured["oracle_test_paths_scrubbed"],
        "oracle_redacted_records": measured["oracle_redacted_records"],
        "provider_events_removed": measured["provider_events_removed"],
    }
    content_only_checks = {
        "plan_detected", "reasoning_records", "reasoning_messages",
        "truncated_tool_results", "failed_tool_results", "worked_tool_results",
        "no_tool_records", "longest_tool_result_original_chars",
        "longest_tool_result_stored_chars", "oracle_test_calls_removed",
        "oracle_test_paths_scrubbed", "oracle_redacted_records",
        "provider_events_removed",
    }
    for key, value in checks.items():
        if metadata_only and key in content_only_checks:
            continue
        if key in counts and counts.get(key) != value:
            problems.append(
                f"counts.json {key}={counts.get(key)!r} != measured {value!r}")
    if counts.get("longest_tool_result_stored_chars", cap + 1) > cap:
        problems.append("counts longest stored result exceeds cap")
    expected_tool_counts = dict(sorted(tool_counts.items()))
    if metadata_only == 0:
        if counts.get("tool_counts") != expected_tool_counts:
            problems.append("counts.json tool_counts mismatch")
        if counts.get("tool_aliases_folded") != dict(sorted(alias_total.items())):
            problems.append("counts.json tool_aliases_folded mismatch")
        if counts.get("repo_counts") != dict(sorted(repo_counts.items())):
            problems.append("counts.json repo_counts mismatch")
    if counts.get("public_host_path_occurrences") != host_hits:
        problems.append("counts public_host_path_occurrences mismatch")
    if counts.get("public_secret_occurrences") != secret_hits:
        problems.append("counts public_secret_occurrences mismatch")
    if counts.get("by_pool") != dict(pool_counts):
        problems.append("counts by_pool mismatch")
    if counts.get("outcomes") != dict(sorted(outcome_counts.items())):
        problems.append("counts outcomes mismatch")
    if metadata_only == 0 and counts.get("model_families") != dict(
            sorted(model_families.items())):
        problems.append("counts model_families mismatch")

    # Optional gate: raw corrupt count recorded in report.
    measured["kept_rejections"] = kept_corrupt
    measured["raw_corrupt_calls"] = raw_corrupt
    docs_problems = check_docs(root)
    for problem in docs_problems:
        problems.append(f"docs: {problem}")

    total_calls = max(1, measured["tool_calls"])
    balance = {
        "max_tool": max(tool_counts, key=tool_counts.get) if tool_counts else None,
        "max_tool_share": round(
            (max(tool_counts.values()) / total_calls) if tool_counts else 0.0, 4),
        "tool_counts": dict(sorted(tool_counts.items())),
        "repo_counts": dict(sorted(repo_counts.items())),
        "no_tool_records": measured["no_tool_records"],
        "scope": (policy.get("scope") or {}).get("balance"),
    }
    return {
        "audit_version": 1,
        "policy_version": POLICY_VERSION,
        "schema_version": 2,
        "status": "pass" if not problems else "fail",
        "problems": problems,
        "counts": checks,
        "balance": balance,
        "security": {"public_host_hits": host_hits,
                     "public_secret_hits": secret_hits,
                     "public_junk_files": len(junk_files)},
        "model_labels": {
            "checked": model_labels_checked,
            "anonymous_records": anonymous_model_labels,
            "legacy_exceptions": sorted(legacy_model_exceptions),
            "mismatches": model_mismatches,
        },
        "tool_counts": dict(sorted(tool_counts.items())),
        "repo_counts": dict(sorted(repo_counts.items())),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    ap.add_argument("--policy", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    report = audit_corpus(root, args.policy)
    if args.report:
        Path(args.report).write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    if report["status"] != "pass":
        for problem in report["problems"]:
            print("FAIL:", problem, file=sys.stderr)
        if not args.quiet:
            print(json.dumps(report, indent=2, sort_keys=True))
        return 1
    if args.quiet:
        print("OK: all policy gates pass")
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
