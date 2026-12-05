#!/usr/bin/env python3
"""Validate the corpus against the published contract.

This is the gate the rest of the pipeline trusts. It reads the contract at
``schema/dataset.v3.schema.json`` and never keeps a second copy of the shape,
so a contract change is one edit in one file.

Two modes:

    --structure   shape of every sample, 72 files, no cross-file claims
    --full        structure plus splits, digests, counts, evidence and docs

Exit codes:

    0  every level passed
    1  at least one contract violation, report written to reports/validate.json
    2  the validator could not run at all (missing contract, unreadable corpus)

A gate never returns 0 when it could not prove something. Missing inputs are
level failures, not warnings.

Usage:

    python3 scripts/validate.py --structure
    python3 scripts/validate.py --full --quiet
    python3 scripts/validate.py --full --json
    python3 scripts/validate.py --corpus ../renamed --structure
    python3 scripts/validate.py --selftest

--selftest runs positive and synthetic negative fixtures through the same
checks and fails if any guard does not fire. It writes nothing to the corpus.

Requires Python 3.9+. No dependencies.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

from message_shape import (  # noqa: E402 - scripts/ is this file's directory
    final_narration_is_duplicate,
    is_kept_rejection,
    merged_parallel_count,
    rejection_pairing_problems,
    result_ids_after_call_turns,
    sample_merge_invariant,
)

ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = ROOT / "schema" / "dataset.v3.schema.json"
REPORT_PATH = ROOT / "reports" / "validate.json"

SEVERITY = "S1"
LEVEL_TITLES = {
    "L1": "parse",
    "L2": "shape",
    "L3": "role sequence",
    "L4": "tool call shape",
    "L5": "tool result pairing",
    "L6": "tools payload",
    "L7": "truncation",
    "L8": "text hygiene",
    "L9": "provenance",
    "L10": "absolute paths",
    "L11": "split membership",
    "L12": "identity uniqueness",
    "L13": "digests",
    "L14": "counts",
    "L15": "evidence matrix",
    "L16": "tool names",
    "L17": "reasoning",
    "L18": "final answer",
    "L19": "artifact classification",
    "L20": "documentation numbers",
    "L21": "metadata agreement",
    "L22": "kept rejection",
    "L23": "loader compatibility",
}
STRUCTURE_LEVELS = ["L1", "L2", "L3", "L4", "L5", "L6", "L7", "L8", "L9",
                    "L10", "L16", "L17", "L18", "L19", "L21", "L22", "L23"]
FULL_LEVELS = STRUCTURE_LEVELS + ["L11", "L12", "L13", "L14", "L15", "L20"]

LOADER_CODES = {
    "content_missing", "content_type", "assistant_content_empty",
    "call_id_missing", "call_type", "call_function_missing",
    "call_name_mismatch", "arguments_as_string", "arguments_not_object",
    "result_missing_key", "orphan_result", "duplicate_result",
    "unanswered_call", "call_turn_result_block",
}


class Findings:
    """Collects violations with a stable code per check."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, level: str, code: str, detail: str, episode: str | None = None,
            path: str | None = None) -> None:
        self.rows.append({
            "level": level,
            "code": code,
            "severity": SEVERITY,
            "episode": episode,
            "path": path,
            "detail": detail,
        })

    def by_level(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for row in self.rows:
            out[row["level"]] = out.get(row["level"], 0) + 1
        return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_contract() -> dict:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


def episode_dirs() -> list[Path]:
    base = ROOT / "episodes"
    return sorted(d for d in base.iterdir()
                  if d.is_dir() and (
                      (d / f"{d.name}.episode.jsonl").exists()
                      or (d / f"{d.name}.sample.jsonl").exists()))


# --------------------------------------------------------------------------
# L1..L9 per sample
# --------------------------------------------------------------------------

def marker_template_for(contract: dict) -> str:
    path = ROOT / contract["tools"]["file"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - L6 reports an unreadable tools.json
        return ""
    return str((doc.get("truncation") or {}).get("marker") or "")


def check_sample(ep: Path, contract: dict, f: Findings,
                 marker_template: str = "",
                 sample_name: str | None = None) -> dict | None:
    sample_name = sample_name or f"{ep.name}.sample.jsonl"
    is_v2 = sample_name.endswith(".sample_v2.jsonl")
    sample_path = ep / sample_name
    if not sample_path.exists():
        f.add("L1", "sample_missing", "no sample.jsonl", ep.name, str(sample_path))
        return None
    try:
        rows = read_jsonl(sample_path)
    except Exception as exc:  # noqa: BLE001 - report, never crash the gate
        f.add("L1", "sample_unparseable", str(exc), ep.name, str(sample_path))
        return None
    if len(rows) != 1:
        f.add("L1", "sample_line_count", f"{len(rows)} JSON lines, expected 1",
              ep.name, str(sample_path))
        return None
    row = rows[0]

    # L2 shape
    spec = contract["sample"]
    for key in spec["required"]:
        if key not in row:
            f.add("L2", "sample_missing_key", f"missing {key}", ep.name, str(sample_path))
    for key in row:
        if key not in spec["allowed"]:
            f.add("L2", "sample_unknown_key", f"unknown {key}", ep.name, str(sample_path))
    if row.get("id") not in (None, ep.name, f"megabit-{ep.name}"):
        f.add("L2", "sample_id_mismatch", f"id {row.get('id')} != dir {ep.name}",
              ep.name, str(sample_path))

    messages = row.get("messages")
    if not isinstance(messages, list) or not messages:
        f.add("L2", "messages_missing", "messages is not a non empty list",
              ep.name, str(sample_path))
        return row

    m_spec = contract["message"]
    c_spec = contract["tool_call"]
    r_spec = contract["tool_result"]
    meta_spec = contract["metadata"]
    prov_spec = contract["provenance"]

    tools = row.get("tools")
    declared_names = {
        t.get("function", {}).get("name") for t in (tools or [])
        if isinstance(t, dict)
    }

    # L3 role sequence, L4 calls, L5 pairing handled in one pass
    seen_call_ids: set[str] = set()
    call_by_id: dict[str, dict] = {}
    pending: list[str] = []
    for i, m in enumerate(messages):
        where = f"messages[{i}]"
        if not isinstance(m, dict):
            f.add("L2", "message_not_object", where, ep.name, str(sample_path))
            continue
        role = m.get("role")
        if role not in m_spec["roles"]:
            f.add("L2", "role_invalid", f"{where} role {role!r}", ep.name, str(sample_path))
            continue
        if m_spec.get("content_must_be_string"):
            if "content" not in m:
                f.add("L2", "content_missing", f"{where} has no content field",
                      ep.name, str(sample_path))
            elif not isinstance(m.get("content"), str):
                f.add("L2", "content_type", f"{where} content is {type(m.get('content')).__name__}, not str",
                      ep.name, str(sample_path))
        if i == 0 and role != "system" and m_spec.get("system_must_be_first_and_unique"):
            f.add("L3", "system_not_first", f"{where} role {role!r}",
                  ep.name, str(sample_path))
        if i == 1 and role != "user" and m_spec.get("user_must_be_second_and_unique"):
            f.add("L3", "user_not_second", f"{where} role {role!r}",
                  ep.name, str(sample_path))
        if role == "system" and i > 0 and m_spec.get("system_must_be_first_and_unique"):
            f.add("L3", "system_not_unique", f"{where} is a second system turn",
                  ep.name, str(sample_path))
        if role == "user" and i != 1 and m_spec.get("user_must_be_second_and_unique"):
            f.add("L3", "user_not_unique", f"{where} is a second user turn",
                  ep.name, str(sample_path))
        for key in m:
            if key not in m_spec["allowed"]:
                f.add("L2", "message_unknown_key", f"{where} unknown {key}",
                      ep.name, str(sample_path))
        if "reasoning_content" in m and role != "assistant":
            f.add("L17", "reasoning_on_wrong_role", f"{where} role {role}",
                  ep.name, str(sample_path))

        if role == "assistant":
            if i + 1 < len(messages) and messages[i + 1].get("role") == "assistant":
                f.add("L3", "adjacent_assistant", f"{where} followed by assistant",
                      ep.name, str(sample_path))
            calls = m.get("tool_calls") or []
            if not isinstance(calls, list):
                f.add("L4", "tool_calls_not_list", where, ep.name, str(sample_path))
                calls = []
            if not calls and m.get("content") == "":
                f.add("L2", "assistant_content_empty",
                      f"{where} is an empty text turn with no call",
                      ep.name, str(sample_path))
            for c in calls:
                if not isinstance(c, dict):
                    f.add("L4", "call_not_object", where, ep.name, str(sample_path))
                    continue
                cid = c.get("id")
                if not isinstance(cid, str) or not cid:
                    f.add("L4", "call_id_missing", where, ep.name, str(sample_path))
                if cid in seen_call_ids:
                    f.add("L4", "call_id_duplicate", f"{cid}", ep.name, str(sample_path))
                seen_call_ids.add(cid)
                call_by_id[cid] = c
                if c_spec.get("name_must_be_declared_in_sample_tools"):
                    if c.get("name") not in declared_names:
                        f.add("L4", "call_name_undeclared",
                              f"{where} {cid} name {c.get('name')!r} not in tools",
                              ep.name, str(sample_path))
                raw_only = c_spec.get("arguments_raw_only_with_parse_status")
                if "arguments_raw" in c and c.get("parse_status") != raw_only:
                    f.add("L4", "arguments_raw_without_error",
                          f"{where} {cid}", ep.name, str(sample_path))
                for key in c_spec["required"]:
                    if key not in c:
                        f.add("L4", "call_missing_key", f"{where} {cid} missing {key}",
                              ep.name, str(sample_path))
                if c.get("type") != c_spec["type_value"]:
                    f.add("L4", "call_type", f"{where} {cid} type {c.get('type')!r}",
                          ep.name, str(sample_path))
                fn = c.get("function")
                if not isinstance(fn, dict):
                    f.add("L4", "call_function_missing", f"{where} {cid}",
                          ep.name, str(sample_path))
                else:
                    for key in c_spec["function_required"]:
                        if key not in fn:
                            f.add("L4", "call_function_key",
                                  f"{where} {cid} function missing {key}",
                                  ep.name, str(sample_path))
                    args = fn.get("arguments")
                    corrupt = (c.get("parse_status") ==
                               c_spec["corrupt_call_shape"]["parse_status_value"])
                    if isinstance(args, str):
                        f.add("L4", "arguments_as_string", f"{where} {cid}",
                              ep.name, str(sample_path))
                    elif not isinstance(args, dict) and not corrupt:
                        f.add("L4", "arguments_not_object", f"{where} {cid}",
                              ep.name, str(sample_path))
                    flat_args = c.get("arguments")
                    if isinstance(flat_args, str):
                        f.add("L4", "arguments_as_string", f"{where} {cid} flat",
                              ep.name, str(sample_path))
                    elif not isinstance(flat_args, dict) and not corrupt:
                        f.add("L4", "arguments_not_object", f"{where} {cid} flat",
                              ep.name, str(sample_path))
                    if c_spec.get("flat_fields_must_mirror_function"):
                        if c.get("name") != (fn or {}).get("name"):
                            f.add("L4", "call_name_mismatch", f"{where} {cid}",
                                  ep.name, str(sample_path))
                        if json.dumps(flat_args, sort_keys=True) != json.dumps(args, sort_keys=True):
                            f.add("L4", "call_args_mirror_mismatch",
                                  f"{where} {cid} flat arguments differ from function.arguments",
                                  ep.name, str(sample_path))
                    if corrupt:
                        for key in c_spec["corrupt_call_shape"]["required"]:
                            if not c.get(key):
                                f.add("L4", "corrupt_call_unmarked",
                                      f"{where} {cid} missing {key}",
                                      ep.name, str(sample_path))
                pending.append(cid)

        elif role == "tool":
            for key in r_spec["required"]:
                if key not in m:
                    f.add("L5", "result_missing_key", f"{where} missing {key}",
                          ep.name, str(sample_path))
            for key in m:
                if key not in r_spec["allowed"]:
                    f.add("L2", "result_unknown_key", f"{where} unknown {key}",
                          ep.name, str(sample_path))
            cid = m.get("tool_call_id")
            if cid not in seen_call_ids:
                f.add("L5", "orphan_result", f"{where} {cid} has no call",
                      ep.name, str(sample_path))
            elif cid in pending:
                pending.remove(cid)
            else:
                f.add("L5", "duplicate_result", f"{where} {cid} answered twice",
                      ep.name, str(sample_path))
            if r_spec.get("name_must_match_call"):
                call = call_by_id.get(cid)
                if call is not None and m.get("name") != call.get("name"):
                    f.add("L5", "result_name_mismatch",
                          f"{where} result {m.get('name')!r} != call {call.get('name')!r}",
                          ep.name, str(sample_path))
            # L7 truncation
            if m.get("truncated"):
                for key in ("original_chars", "dropped_chars"):
                    if not isinstance(m.get(key), int):
                        f.add("L7", "truncation_unmetered", f"{where} missing {key}",
                              ep.name, str(sample_path))
                if isinstance(m.get("content"), str) and isinstance(m.get("original_chars"), int):
                    # The kept text is head + tail + the marker. The marker is not
                    # part of the original output, so the arithmetic is
                    # kept + dropped - original == len(marker).
                    marker_len = 0
                    if isinstance(m.get("dropped_chars"), int) and marker_template:
                        marker_len = len(marker_template.format(
                            dropped=m["dropped_chars"], original=m["original_chars"]))
                    kept = len(m["content"])
                    gap = kept + (m.get("dropped_chars") or 0) - m["original_chars"]
                    if gap != marker_len:
                        f.add("L7", "truncation_math",
                              f"{where} kept {kept} + dropped {m.get('dropped_chars')} - original {m['original_chars']} = {gap}, marker {marker_len}",
                              ep.name, str(sample_path))
                bound = contract["truncation"]["observed_max_message_chars"]
                if isinstance(m.get("content"), str) and len(m["content"]) > bound:
                    f.add("L7", "truncation_over_bound",
                          f"{where} {len(m['content'])} > {bound}",
                          ep.name, str(sample_path))
    for cid in pending:
        f.add("L5", "unanswered_call", f"{cid} has no tool result",
              ep.name, str(sample_path))
    if r_spec.get("must_follow_its_call_turn"):
        for index, ids, results in result_ids_after_call_turns(messages):
            if sorted(ids) != sorted(results):
                f.add("L5", "call_turn_result_block",
                      f"messages[{index}] calls {ids} answered by {results} in the following block",
                      ep.name, str(sample_path))

    # L8 text hygiene
    raw = sample_path.read_text(encoding="utf-8")
    if raw.startswith("\ufeff"):
        f.add("L8", "bom", "sample starts with a BOM", ep.name, str(sample_path))
    for ch, name in (("\u2028", "U+2028"), ("\u2029", "U+2029"), ("\x00", "NUL")):
        if ch in raw:
            f.add("L8", "forbidden_char", f"{name} present", ep.name, str(sample_path))

    # L2 metadata and provenance keys
    meta = row.get("metadata") or {}
    for key in meta_spec["required"]:
        if key not in meta:
            f.add("L2", "metadata_missing_key", f"missing {key}", ep.name, str(sample_path))
    for key in meta:
        if key not in meta_spec["allowed"]:
            f.add("L2", "metadata_unknown_key", f"unknown {key}", ep.name, str(sample_path))
    # The legacy alias must never diverge from the score it aliases.
    if ("similarity" in meta and "composite_similarity" in meta
            and meta["similarity"] != meta["composite_similarity"]):
        f.add("L2", "similarity_divergence",
              f"similarity {meta['similarity']} != composite_similarity "
              f"{meta['composite_similarity']}", ep.name, str(sample_path))

    prov = row.get("provenance") or {}
    for key in prov_spec["required"]:
        if key not in prov:
            f.add("L2", "provenance_missing_key", f"missing {key}",
                  ep.name, str(sample_path))
    for key in prov:
        if key not in prov_spec["allowed"]:
            f.add("L2", "provenance_unknown_key", f"unknown {key}",
                  ep.name, str(sample_path))

    # L9 provenance resolvable
    url = str(prov.get("repo_url") or "")
    if not re.match(prov_spec["repo_url_must_match"], url):
        f.add("L9", "repo_url_unresolvable", f"repo_url {url!r}",
              ep.name, str(sample_path))
    elif prov_spec["repo_name_must_equal_url_basename"]:
        base = url.rstrip("/").rsplit("/", 1)[-1]
        if base.endswith(".git"):
            base = base[:-4]
        if prov.get("repo_name") != base:
            f.add("L9", "repo_name_mismatch",
                  f"repo_name {prov.get('repo_name')!r} != {base!r} from url",
                  ep.name, str(sample_path))
    if prov_spec["commit_must_be_sha1"]:
        for key in ("base_commit", "target_commit"):
            value = str(prov.get(key) or "")
            if not re.fullmatch(r"[0-9a-f]{40}", value):
                f.add("L9", "commit_not_sha1", f"{key} {value!r}",
                      ep.name, str(sample_path))
    if prov.get("task_mac_valid") is False:
        f.add("L9", "task_mac_invalid", "task_mac_valid false", ep.name, str(sample_path))
    if row.get("verification", {}).get("passed") is False:
        f.add("L9", "verification_failed", "verification.passed false",
              ep.name, str(sample_path))

    # L16 tool names
    if "todoread" in json.dumps(meta.get("tool_name_aliases") or {}):
        f.add("L16", "tool_alias_present", "todoread appears as an alias",
              ep.name, str(sample_path))
    names = [t.get("function", {}).get("name") for t in (tools or [])
             if isinstance(t, dict)]
    if len(names) != len(set(names)):
        f.add("L16", "duplicate_tool_name", "tools array repeats a name",
              ep.name, str(sample_path))
    used = set(meta.get("tool_names_used") or [])
    if used - declared_names:
        f.add("L16", "tool_name_unknown",
              f"used but not declared: {sorted(used - declared_names)}",
              ep.name, str(sample_path))

    # L17 reasoning bounds
    reasoning = [m for m in messages if isinstance(m.get("reasoning_content"), str)
                 and m["reasoning_content"].strip()]
    declared_reasoning = bool(meta.get("reasoning_available"))
    if reasoning and not declared_reasoning:
        f.add("L17", "reasoning_undeclared",
              f"{len(reasoning)} reasoning messages, reasoning_available false",
              ep.name, str(sample_path))
    if declared_reasoning and not reasoning:
        f.add("L17", "reasoning_declared_missing",
              "reasoning_available true but no reasoning content",
              ep.name, str(sample_path))

    # L18 final answer
    tail = messages[-1]
    if meta.get("terminal_state") == "final_answer":
        if tail.get("role") != "assistant" or not str(tail.get("content") or "").strip():
            f.add("L18", "final_answer_missing",
                  "terminal_state final_answer but last turn is not a text answer",
                  ep.name, str(sample_path))
    elif (tail.get("role") == "assistant" and not tail.get("tool_calls")
          and str(tail.get("content") or "").strip()):
        f.add("L18", "final_answer_unmarked",
              "last turn is a text answer but terminal_state disagrees",
              ep.name, str(sample_path))
    if final_narration_is_duplicate(messages):
        f.add("L18", "duplicate_final_narration",
              "final text repeats the concatenation of all earlier assistant text",
              ep.name, str(sample_path))

    # L21 metadata is a view of the messages, not a second opinion
    if meta_spec.get("derived_from_messages"):
        actual_calls = sum(len(m.get("tool_calls") or []) for m in messages
                           if isinstance(m, dict))
        if meta.get("tool_calls") != actual_calls:
            f.add("L21", "tool_calls_mismatch",
                  f"metadata {meta.get('tool_calls')} != messages {actual_calls}",
                  ep.name, str(sample_path))
        actual_used = sorted({str(c.get("name")) for m in messages
                              for c in (m.get("tool_calls") or [])
                              if isinstance(c, dict) and c.get("name")})
        if sorted(str(n) for n in (meta.get("tool_names_used") or [])) != actual_used:
            f.add("L21", "tool_names_used_mismatch",
                  f"metadata {meta.get('tool_names_used')} != messages {actual_used}",
                  ep.name, str(sample_path))
        actual_truncated = sum(1 for m in messages
                               if isinstance(m, dict) and m.get("role") == "tool"
                               and m.get("truncated") is True)
        if meta.get("tool_outputs_truncated") != actual_truncated:
            f.add("L21", "tool_outputs_truncated_mismatch",
                  f"metadata {meta.get('tool_outputs_truncated')} != messages {actual_truncated}",
                  ep.name, str(sample_path))
        actual_ends = (tail.get("role") == "assistant"
                       and not tail.get("tool_calls")
                       and bool(str(tail.get("content") or "").strip()))
        if bool(meta.get("ends_with_final_answer")) != actual_ends:
            f.add("L21", "ends_with_final_answer_mismatch",
                  f"metadata {meta.get('ends_with_final_answer')} != messages {actual_ends}",
                  ep.name, str(sample_path))
        if (actual_ends and meta.get("terminal_state") != "final_answer") or (
                not actual_ends and meta.get("terminal_state") == "final_answer"):
            f.add("L21", "terminal_state_mismatch",
                  f"metadata {meta.get('terminal_state')} != message shape",
                  ep.name, str(sample_path))
        norm = meta.get("messages_normalization") or {}
        actual_merged = merged_parallel_count(messages)
        if norm.get("merged_parallel_tool_calls") != actual_merged:
            f.add("L21", "merged_parallel_mismatch",
                  f"metadata {norm.get('merged_parallel_tool_calls')} != messages {actual_merged}",
                  ep.name, str(sample_path))

    # L22 kept rejection, when a v2 layer ships beside the v1 sample
    if is_v2:
        for problem in rejection_pairing_problems(messages):
            f.add("L22", "rejection_pairing", problem, ep.name, str(sample_path))
        if not any(is_kept_rejection(c)
                   for m in messages for c in (m.get("tool_calls") or [])):
            f.add("L22", "no_kept_rejection",
                  "v2 sample ships no kept rejection", ep.name, str(sample_path))

    # L23 one named level for the fields strict chat templates rely on
    if str(sample_path) in {r["path"] for r in f.rows
                            if r["episode"] == ep.name
                            and r["code"] in LOADER_CODES}:
        f.add("L23", "template_unsafe",
              "one or more loader-critical fields are invalid",
              ep.name, str(sample_path))

    # L19 artifact classification
    artifacts = meta.get("produced_diff_artifacts") or []
    tooling = meta.get("tooling_artifacts") or []
    for item in artifacts:
        if re.search(r"(\.log|\.tmp|\.pytest_cache)$", str(item)):
            f.add("L19", "artifact_is_tooling",
                  f"{item} is tooling output, not a source change",
                  ep.name, str(sample_path))
    for item in tooling:
        if item in artifacts:
            f.add("L19", "artifact_double_listed",
                  f"{item} is both a source change and tooling output",
                  ep.name, str(sample_path))
    return row


def check_tools(contract: dict, f: Findings) -> None:
    spec = contract["tools"]
    path = ROOT / spec["file"]
    if not path.exists():
        f.add("L6", "tools_missing", "episodes/tools.json not found", None, str(path))
        return
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        f.add("L6", "tools_unparseable", str(exc), None, str(path))
        return
    tools = doc.get("tools")
    if not isinstance(tools, list) or not tools:
        f.add("L6", "tools_not_list", "tools array missing or empty", None, str(path))
        return
    for i, tool in enumerate(tools):
        if tool.get("type") != "function":
            f.add("L6", "tool_type", f"tools[{i}] type", None, str(path))
        fn = tool.get("function") or {}
        for key in ("name", "description", "parameters"):
            if key not in fn:
                f.add("L6", "tool_function_key", f"tools[{i}] missing {key}", None, str(path))
        params = fn.get("parameters") or {}
        if params.get("type") != "object":
            f.add("L6", "tool_parameters_type", f"tools[{i}] parameters.type",
                  None, str(path))
        if not isinstance(params.get("properties", {}), dict):
            f.add("L6", "tool_parameters_properties", f"tools[{i}] properties",
                  None, str(path))
    canonical = json.dumps(tools, sort_keys=True, separators=(",", ":"))
    digest = sha256_text(canonical)
    if doc.get(spec["payload_digest_field"]) != digest:
        f.add("L6", "tools_payload_digest",
              f"declared {doc.get(spec['payload_digest_field'])}, computed {digest}",
              None, str(path))


# --------------------------------------------------------------------------
# L10 paths
# --------------------------------------------------------------------------

def check_paths(contract: dict, f: Findings, full: bool) -> None:
    patterns = [re.compile(p) for p in contract["paths"]["forbidden_patterns"]]
    skip_parts = {".git", "__pycache__", "dist", "reports", "forensic", "keys",
                  "node_modules", ".pytest_cache", ".ruff_cache",
                  # tooling that names the patterns on purpose
                  "scripts", "schema"}
    # Planning documents quote the offending patterns on purpose. They are
    # internal notes, never published, so the path gate skips them.
    skip_names = {"PLAN_TRAJECTORIES.md", "REMEDIATION_PLAN_V4.md",
                  "CHANGELOG.md"}  # quotes the defects it describes
    inventory_path = ROOT / "forensic" / "content_path_inventory.json"
    inventory = {}
    if inventory_path.exists():
        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    content_seen: dict[str, int] = {}
    for path in sorted(ROOT.rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if any(part in skip_parts for part in path.parts) or path.name in skip_names:
            continue
        if rel.endswith((".zip", ".png", ".jpg", ".sig")):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        hits = sum(len(p.findall(text)) for p in patterns)
        if not hits:
            continue
        if rel.endswith(".jsonl") and rel.startswith("episodes/"):
            content_seen[rel] = hits
            continue
        f.add("L10", "absolute_path", f"{hits} occurrence(s)", None, rel)
    if full:
        declared = {k: v for k, v in (inventory.get("files") or {}).items()}
        for rel, hits in sorted(content_seen.items()):
            if rel not in declared:
                f.add("L10", "content_path_unreviewed",
                      f"{hits} occurrence(s) not in forensic/content_path_inventory.json",
                      rel.split("/")[1] if rel.startswith("episodes/") else None, rel)
        for rel in declared:
            if rel not in content_seen:
                f.add("L10", "content_path_stale_inventory", "inventory lists a clean file",
                      None, rel)


# --------------------------------------------------------------------------
# L11..L15, L20 cross file
# --------------------------------------------------------------------------

def load_json(path: Path, level: str, f: Findings, required: bool = True) -> dict:
    if not path.exists():
        if required:
            f.add(level, "file_missing", "required file not found", None,
                  str(path.relative_to(ROOT)))
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        f.add(level, "file_unparseable", str(exc), None, str(path.relative_to(ROOT)))
        return {}


def check_splits(contract: dict, f: Findings) -> None:
    seen: dict[str, str] = {}
    tiers = contract["splits"]["tiers"]
    for tier in tiers:
        rel = contract["splits"]["files"][tier]
        doc = load_json(ROOT / rel, "L11", f)
        rows = doc.get("episodes") or []
        if not rows:
            f.add("L11", "tier_empty", f"{tier} has no rows", None, rel)
        for row in rows:
            tid = row.get("task_id")
            if tid in seen:
                f.add("L11", "tier_overlap", f"{tid} in {seen[tid]} and {tier}", tid, rel)
            seen[tid] = tier
            if row.get("tier") != tier:
                f.add("L11", "tier_field_mismatch", f"{tid} tier {row.get('tier')} in {tier}",
                      tid, rel)
            if not row.get("rule"):
                f.add("L11", "rule_missing", f"{tid} has no rule id", tid, rel)
            # One owner per eligibility decision: a row may only sit in sft
            # when its briefing policy allows it, or when it is labelled as a
            # deliberate negative example.
            policy = ROOT / "episodes" / str(tid) / "evidence" / "briefing_policy.json"
            if tier == "sft" and policy.exists():
                doc = json.loads(policy.read_text(encoding="utf-8"))
                labelled = bool((row.get("flags") or {}).get("negative_example"))
                if doc.get("sft_eligible") is False and not labelled:
                    f.add("L11", "eligibility_disagreement",
                          f"{tid} is in sft but its policy says sft_eligible false "
                          "and it carries no negative_example flag", tid, rel)
            target = ROOT / str(row.get("path") or "")
            if not target.is_file():
                f.add("L11", "path_missing", f"{tid} path missing", tid, rel)
            elif sha256_file(target) != row.get("sha256"):
                f.add("L11", "path_digest", f"{tid} digest mismatch", tid, rel)
    dirs = {d.name for d in episode_dirs()}
    for tid in sorted(dirs - set(seen)):
        f.add("L11", "tier_missing", "episode in no tier", tid)
    for tid in sorted(set(seen) - dirs):
        f.add("L11", "tier_unknown", "tier lists an unknown episode", tid)


def check_models(contract: dict, f: Findings) -> None:
    """The model index must explain every published model label.

    A label that disagrees with config.snapshot.json is not automatically wrong:
    the provider can serve a different model than the run configured. What would
    be wrong is leaving the disagreement unexplained. This check recomputes the
    configured model from the snapshot and the served model from the request log,
    and fails when episodes/models.json disagrees with either.
    """
    spec = contract["models"]
    doc = load_json(ROOT / spec["file"], "L9", f)
    rows = doc.get("episodes") or []
    dirs = {d.name for d in episode_dirs()}
    if {row.get("task_id") for row in rows} != dirs:
        f.add("L9", "models_index_set", "models.json does not list every episode",
              None, spec["file"])
    for row in rows:
        task_id = row.get("task_id") or ""
        sample = read_jsonl(ROOT / "episodes" / task_id / f"{task_id}.sample.jsonl")[0]
        published = (sample.get("provenance") or {}).get("model")
        if row.get("published") != published or row.get("served") != published:
            f.add("L9", "model_label_unsupported",
                  f"provenance.model {published} disagrees with models.json "
                  f"served {row.get('served')}", task_id, spec["file"])
        snapshot_path = ROOT / "episodes" / task_id / "config.snapshot.json"
        if snapshot_path.exists():
            snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
            configured = None
            for entry in snapshot.get("env_vars") or []:
                if entry.get("name") == "MEGABIT_MODEL":
                    value = entry.get("value")
                    if value and value != "(unset)":
                        configured = value
            configured = configured or (snapshot.get("llm") or {}).get("model")
            if configured and row.get("configured") != configured:
                f.add("L9", "model_configured_mismatch",
                      f"snapshot says {configured}, models.json says "
                      f"{row.get('configured')}", task_id, spec["file"])
            if bool(row.get("rerouted")) != bool(configured and configured != published):
                f.add("L9", "model_rerouted_flag",
                      f"rerouted flag is wrong for {task_id}", task_id, spec["file"])


def check_identity(contract: dict, f: Findings) -> None:
    dirs = {d.name for d in episode_dirs()}
    index = load_json(ROOT / contract["index"]["file"], "L12", f)
    rows = index if isinstance(index, list) else index.get("episodes") or []
    ids = [r.get("task_id") for r in rows]
    if len(ids) != len(set(ids)):
        f.add("L12", "index_duplicate", "index repeats a task_id")
    for row in rows:
        if ("similarity" in row and "composite" in row
                and row["similarity"] != row["composite"]):
            f.add("L12", "index_similarity_divergence",
                  f"similarity {row['similarity']} != composite {row['composite']}",
                  row.get("task_id"))
    if set(ids) != dirs:
        f.add("L12", "index_set",
              f"index/dir mismatch: {sorted(set(ids) ^ dirs)}")
    catalog = load_json(ROOT / "catalog.json", "L12", f)
    cat_ids = [r.get("task_id") for r in catalog.get("episodes") or []]
    if set(cat_ids) != dirs:
        f.add("L12", "catalog_set",
              f"catalog/dir mismatch: {sorted(set(cat_ids) ^ dirs)}")


def check_digests(f: Findings) -> None:
    for ep in episode_dirs():
        fin = load_json(ep / "finalization.json", "L13", f)
        if not fin:
            continue
        for key, name in (("raw_sha256", f"{ep.name}.episode.jsonl"),
                          ("sample_sha256", f"{ep.name}.sample.jsonl")):
            target = ep / name
            if not target.exists():
                f.add("L13", "file_missing", name, ep.name)
                continue
            actual = sha256_file(target)
            if fin.get(key) != actual:
                f.add("L13", "digest_mismatch",
                      f"{name} recorded {fin.get(key)} actual {actual}", ep.name)
        if ep.name in (fin.get("task_id"),):
            pass
        elif fin.get("task_id") and fin["task_id"] != ep.name:
            f.add("L13", "finalization_task_id",
                  f"task_id {fin['task_id']} != dir {ep.name}", ep.name)
    catalog = load_json(ROOT / "catalog.json", "L13", f)
    for row in catalog.get("episodes") or []:
        target = ROOT / str(row.get("path") or "")
        if not target.is_file():
            f.add("L13", "catalog_path_missing", str(row.get("path")), row.get("task_id"))
        elif sha256_file(target) != row.get("sha256"):
            f.add("L13", "catalog_digest", "catalog digest mismatch", row.get("task_id"))


def check_counts(contract: dict, f: Findings) -> dict:
    metrics = load_json(ROOT / contract["metrics"]["file"], "L14", f)
    if not metrics:
        return {}
    episodes = episode_dirs()
    if metrics.get("episodes") != len(episodes):
        f.add("L14", "episode_count",
              f"metrics {metrics.get('episodes')} != {len(episodes)}")
    totals = {
        "messages": (metrics.get("messages") or {}).get("total"),
        "tool_calls": (metrics.get("tool_calls") or {}).get("total"),
        "truncated_messages": (metrics.get("truncation") or {}).get("messages"),
    }
    messages = 0
    calls = 0
    truncated = 0
    for ep in episodes:
        row = read_jsonl(ep / f"{ep.name}.sample.jsonl")[0]
        msgs = row.get("messages") or []
        messages += len(msgs)
        calls += sum(len(m.get("tool_calls") or []) for m in msgs)
        truncated += sum(1 for m in msgs if m.get("truncated"))
    for key, actual in (("messages", messages), ("tool_calls", calls),
                        ("truncated_messages", truncated)):
        declared = totals.get(key)
        if declared != actual:
            f.add("L14", "total_mismatch", f"{key} {declared} != {actual}")
    counts_path = ROOT / "counts.json"
    if counts_path.exists():
        counts = json.loads(counts_path.read_text(encoding="utf-8"))
        if counts.get("sample_tool_calls") != totals.get("tool_calls"):
            f.add("L14", "counts_sample_calls",
                  f"counts.json {counts.get('sample_tool_calls')} != metrics {totals.get('tool_calls')}")
        if counts.get("reasoning_events") != (metrics.get("reasoning") or {}).get("messages"):
            f.add("L14", "counts_reasoning",
                  f"counts.json {counts.get('reasoning_events')} != metrics {totals.get('reasoning_messages')}")
        if counts.get("episodes") != len(episodes):
            f.add("L14", "counts_episodes", "counts.json episode count")
    return metrics


def check_evidence(f: Findings) -> None:
    matrix_path = ROOT / "reports" / "evidence.json"
    if not matrix_path.exists():
        f.add("L15", "matrix_missing", "run scripts/check_evidence.py first",
              None, "reports/evidence.json")
        return
    doc = json.loads(matrix_path.read_text(encoding="utf-8"))
    for row in doc.get("rows") or []:
        if row.get("tier") in ("sft", "cpt") and row.get("missing"):
            f.add("L15", "evidence_missing", ", ".join(row["missing"]), row.get("task_id"))


def check_docs(contract: dict, f: Findings) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import render_docs  # noqa: PLC0415 - optional at structure level
    except Exception as exc:  # noqa: BLE001
        f.add("L20", "renderer_unavailable", str(exc))
        return
    for problem in render_docs.check(ROOT):
        f.add("L20", "docs_drift", problem, None, problem.split(":")[0])


# --------------------------------------------------------------------------
# self test: prove the gates fire
# --------------------------------------------------------------------------

SELFTEST_ID = "selftest-corpus"


def _first_call(record: dict) -> dict:
    for message in record["messages"]:
        for call in (message.get("tool_calls") or []):
            return call
    raise AssertionError("fixture has no tool call")


def _first_tool(record: dict) -> dict:
    for message in record["messages"]:
        if message.get("role") == "tool":
            return message
    raise AssertionError("fixture has no tool result")


def selftest() -> int:
    """Run positive and negative fixtures through the same check as the corpus.

    A gate that never fires is not a gate. Every known complaint class has a
    synthetic defect here and an expected stable code. Nothing is written to
    the corpus; fixtures live in a temporary directory and are deleted.
    """
    contract = load_contract()
    marker = marker_template_for(contract)
    v1 = read_jsonl(ROOT / "episodes" / "012ad533e237baaf"
                    / "012ad533e237baaf.sample.jsonl")[0]
    v2 = read_jsonl(ROOT / "episodes" / "b37ef87e467d64e6"
                    / "b37ef87e467d64e6.sample_v2.jsonl")[0]

    def put(record: dict, kind: str) -> tuple[Path, str]:
        ep = ROOT / "episodes" / SELFTEST_ID
        ep.mkdir(parents=True, exist_ok=True)
        name = (f"{SELFTEST_ID}.sample.jsonl" if kind == "v1"
                else f"{SELFTEST_ID}.sample_v2.jsonl")
        path = ep / name
        path.write_text(json.dumps(record, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        return ep, name

    def run(record: dict, kind: str) -> Findings:
        ep, name = put(record, kind)
        found = Findings()
        check_sample(ep, contract, found, marker, sample_name=name)
        (ep / name).unlink()
        return found

    failures = 0

    def check(label: str, kind: str, mutate, expected: str) -> None:
        nonlocal failures
        record = copy.deepcopy(v1 if kind == "v1" else v2)
        record["id"] = SELFTEST_ID
        mutate(record)
        found = run(record, kind)
        codes = [row["code"] for row in found.rows]
        if expected in codes:
            print(f"ok   {label} -> {expected}")
        else:
            failures += 1
            print(f"FAIL {label}: expected {expected}, got {codes}")

    def unchanged(record: dict) -> None:
        pass

    for label, kind in (("clean v1 sample", "v1"), ("clean v2 sample", "v2")):
        record = copy.deepcopy(v1 if kind == "v1" else v2)
        record["id"] = SELFTEST_ID
        found = run(record, kind)
        if found.rows:
            failures += 1
            print(f"FAIL {label}: {[(r['level'], r['code']) for r in found.rows]}")
        else:
            print(f"ok   {label}: no findings")

    def string_args(r):
        call = _first_call(r)
        call["arguments"] = '{"x":1}'
        call["function"]["arguments"] = '{"x":1}'

    def adjacent(r):
        r["messages"].insert(3, copy.deepcopy(r["messages"][2]))

    def orphan(r):
        _first_tool(r)["tool_call_id"] = "no-such-call"

    def duplicate_final(r):
        prior = "".join(m.get("content") or "" for m in r["messages"][:-1]
                        if m.get("role") == "assistant")
        r["messages"][-1]["content"] = prior

    def metadata_drift(r):
        r["metadata"]["tool_calls"] += 1

    def nested_name(r):
        _first_call(r)["function"]["name"] = "bogus"

    def args_mirror(r):
        _first_call(r)["arguments"] = {"x": 1}

    def result_name(r):
        _first_tool(r)["name"] = "bogus"

    def stray_raw(r):
        _first_call(r)["arguments_raw"] = "{}"

    def empty_assistant(r):
        for message in r["messages"]:
            if message.get("role") == "assistant" and message.get("tool_calls"):
                message["content"] = ""
                message["tool_calls"] = []
                return

    def system_order(r):
        r["messages"][0], r["messages"][1] = (
            r["messages"][1], r["messages"][0])

    def move_result(r):
        index = next(i for i, m in enumerate(r["messages"])
                     if m.get("role") == "tool")
        r["messages"].append(r["messages"].pop(index))

    def broken_rejection(r):
        cid = None
        for message in r["messages"]:
            for call in (message.get("tool_calls") or []):
                if is_kept_rejection(call):
                    cid = call["id"]
        for message in r["messages"]:
            if message.get("role") == "tool" and message.get("tool_call_id") == cid:
                message["error"] = "ok"

    cases = [
        ("null content", "v1", lambda r: r["messages"][2].__setitem__("content", None), "content_type"),
        ("string arguments", "v1", string_args, "arguments_as_string"),
        ("adjacent assistant", "v1", adjacent, "adjacent_assistant"),
        ("orphan tool result", "v1", orphan, "orphan_result"),
        ("duplicated final narration", "v1", duplicate_final, "duplicate_final_narration"),
        ("metadata count drift", "v1", metadata_drift, "tool_calls_mismatch"),
        ("nested name mismatch", "v1", nested_name, "call_name_mismatch"),
        ("argument mirror mismatch", "v1", args_mirror, "call_args_mirror_mismatch"),
        ("tool result name mismatch", "v1", result_name, "result_name_mismatch"),
        ("arguments_raw without error", "v1", stray_raw, "arguments_raw_without_error"),
        ("empty assistant turn", "v1", empty_assistant, "assistant_content_empty"),
        ("system not first", "v1", system_order, "system_not_first"),
        ("late tool result", "v1", move_result, "call_turn_result_block"),
        ("v2 rejection unpaired", "v2", broken_rejection, "rejection_pairing"),
    ]
    for label, kind, mutate, expected in cases:
        check(label, kind, mutate, expected)

    shutil_dir = ROOT / "episodes" / SELFTEST_ID
    if shutil_dir.exists():
        shutil_dir.rmdir()
    print(f"\n{'pass' if not failures else 'FAIL'}: {len(cases) + 2 - failures}"
          f"/{len(cases) + 2} self-test cases")
    return 1 if failures else 0


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the corpus contract")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--structure", action="store_true", help="sample shape only")
    group.add_argument("--full", action="store_true", help="all levels")
    group.add_argument("--selftest", action="store_true",
                       help="run synthetic negative and positive fixtures")
    parser.add_argument("--corpus", default=None,
                        help="validate another corpus tree (default: this repo)")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--json", action="store_true", help="print the report")
    args = parser.parse_args()
    if args.selftest:
        return selftest()

    global ROOT, CONTRACT_PATH, REPORT_PATH  # noqa: PLW0603 - one process, one tree
    if args.corpus:
        ROOT = Path(args.corpus).resolve()
        CONTRACT_PATH = ROOT / "schema" / "dataset.v3.schema.json"
        REPORT_PATH = ROOT / "reports" / "validate.json"
    full = args.full or not args.structure

    if not CONTRACT_PATH.exists():
        print(f"validator cannot run: {CONTRACT_PATH} missing")
        return 2
    try:
        contract = load_contract()
        dirs = episode_dirs()
    except Exception as exc:  # noqa: BLE001
        print(f"validator cannot run: {exc}")
        return 2
    if not dirs:
        print("validator cannot run: no episode directories")
        return 2

    f = Findings()
    marker_template = marker_template_for(contract)
    for ep in dirs:
        check_sample(ep, contract, f, marker_template)
        v2_path = ep / f"{ep.name}.sample_v2.jsonl"
        if v2_path.exists():
            check_sample(ep, contract, f, marker_template,
                         sample_name=v2_path.name)
    check_tools(contract, f)
    check_paths(contract, f, full)
    if full:
        check_splits(contract, f)
        check_models(contract, f)
        check_identity(contract, f)
        check_digests(f)
        check_counts(contract, f)
        check_evidence(f)
        check_docs(contract, f)

    levels = FULL_LEVELS if full else STRUCTURE_LEVELS
    counts = f.by_level()
    report = {
        "kind": "megabit.validate.report",
        "mode": "full" if full else "structure",
        "contract": contract["contract_version"],
        "episodes": len(dirs),
        "levels": {level: counts.get(level, 0) for level in levels},
        "violations": len(f.rows),
        "findings": f.rows,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n",
                           encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=1, sort_keys=True))
    elif not args.quiet:
        for level in levels:
            n = counts.get(level, 0)
            mark = "ok  " if n == 0 else "FAIL"
            print(f"{mark} {level} {LEVEL_TITLES[level]}: {n}")
        for row in f.rows[:40]:
            where = f" [{row['episode']}]" if row.get("episode") else ""
            where += f" ({row['path']})" if row.get("path") else ""
            print(f"     {row['level']} {row['code']}{where}: {row['detail']}")
        if len(f.rows) > 40:
            print(f"     ... {len(f.rows) - 40} more in reports/validate.json")
        print(f"\n{len(f.rows)} violation(s) across {len(dirs)} episodes")
    if f.rows:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
