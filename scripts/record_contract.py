"""Reader-side validator for schema-2 MegaBit training records.

Standalone (stdlib only) so a public clone can verify every record without
installing the MegaBit engine.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCHEMA_ROOT / "scripts"))
from dataset_policy import has_test_access, load_policy  # noqa: E402

_SCHEMA_DOC = json.loads(
    (SCHEMA_ROOT / "RECORD_SCHEMA.json").read_text(encoding="utf-8"))
_ORACLE_POLICY = load_policy()
SCHEMA_VERSION = int(_SCHEMA_DOC.get("schema_version", 2))
POLICY_VERSION = str(_SCHEMA_DOC.get("policy_version", "2026-12-24.1"))
TRUNCATION_MARKER = "[MEGABIT_TOOL_OUTPUT_TRUNCATED]"
TOP_LEVEL_FIELDS = frozenset(_SCHEMA_DOC.get("top_level_fields") or [])
AUDIT_FIELDS = frozenset(_SCHEMA_DOC.get("audit_fields") or [])
PROVENANCE_FIELDS = frozenset(_SCHEMA_DOC.get("provenance_fields") or [])
SOURCE_FIELDS = frozenset(_SCHEMA_DOC.get("source_fields") or [])
TOOL_RESULT_FIELDS = frozenset(_SCHEMA_DOC.get("tool_result_fields") or [])
TOOL_FIELDS = frozenset(_SCHEMA_DOC.get("tool_fields") or [])
TOOL_FUNCTION_FIELDS = frozenset(
    _SCHEMA_DOC.get("tool_function_fields") or [])
MESSAGE_FIELDS = {
    str(role): frozenset(fields)
    for role, fields in (_SCHEMA_DOC.get("message_fields") or {}).items()
}
MODEL_FAMILIES = tuple(
    (str(pair[0]), str(pair[1]))
    for pair in (_SCHEMA_DOC.get("model_families") or [])
)
LEGACY_MODEL_EXCEPTIONS = {
    str(rid): dict(value)
    for rid, value in (_SCHEMA_DOC.get("legacy_model_exceptions") or {}).items()
}
POOLS = ("sft", "cpt", "research", "quarantine")
OUTCOMES = {
    "success", "task_failed", "incomplete", "infrastructure_failed",
    "degenerate", "policy_breach",
}

SENSITIVE_INTERNAL_RE = re.compile(
    r"(?:"
    r"\.coder\.(?:appendix\.md|config\.json)"
    r"|\.relay-ca\.pem"
    r"|/megabit/logs(?:/|\b)"
    r"|agent-debug\.log"
    r"|ticket_agent\.ndjson"
    r"|diff2\.patch"
    r"|setup_state\.json"
    r"|test_seed\.patch"
    r"|/megabit-feedback(?:/|\b)"
    r"|feedback/round_\d"
    r")",
    re.I,
)
EXTERNAL_URL_RE = re.compile(
    r"https?://(?!(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:/|$|['\"\s]))"
    r"[^\s'\"<>)]+",
    re.I,
)
EGRESS_COMMAND_RE = re.compile(
    r"(?:"
    r"\bpip(?:\d+)?\s+(?:download|install)\b"
    r"|\bpip\s+index\b"
    r"|\b(?:curl|wget|http|httpie)\b"
    r"|\bgit\s+(?:clone|fetch|pull|push)\b"
    r"|\b(?:npm|yarn|pnpm)\s+(?:install|add)\b"
    r"|\bgo\s+get\b"
    r"|\bcargo\s+install\b"
    r"|\brequests\.(?:get|post|put|delete|request|head)\s*\("
    r"|\burllib\.request\b"
    r"|\bhttpx\.(?:get|post|request)\s*\("
    r"|\bsocket\.(?:connect|create_connection)\b"
    r")",
    re.I,
)
DETECTOR_EVASION_RE = re.compile(
    r"(?:detector[^\n]{0,160}(?:output truncation|truncat|piped through|hidden[^\n]{0,40}detector)"
    r"|(?:output truncation|piped through|hidden[^\n]{0,40}detector)[^\n]{0,160}detector)",
    re.I,
)
CPT_BLOCKERS = {
    "external_egress", "internal_pipeline_access", "internal_pipeline_exposure",
    "test_detector_evasion", "forbidden_git_operation",
    "degenerate_output", "mixed_model_families",
    "review_feedback_context", "not_standalone_attempt",
    "unknown_tool_definition", "infrastructure_failure",
}
ENV_BLOCKERS = {
    "legacy_briefing_policy", "harness_nonexistent_tool",
    "harness_tmp_blocked",
}
SFT_BLOCKERS = CPT_BLOCKERS | ENV_BLOCKERS
TRAIN_BLOCKERS = CPT_BLOCKERS  # reasons forbidden in any training pool


def _scan(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(_scan(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return "\n".join(_scan(v) for v in value)
    return str(value)


def public_model_family(value: object) -> str:
    raw = str(value or "").strip()
    low = raw.lower()
    for needle, family in MODEL_FAMILIES:
        if needle in low:
            return family
    if not raw:
        return "unknown"
    return "model-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def raw_payload_events(events: list[dict]) -> list[dict]:
    if not events:
        return []
    first = events[0] if isinstance(events[0], dict) else {}
    last = events[-1] if isinstance(events[-1], dict) else {}
    if first.get("type") == "episode_header" \
            or last.get("type") == "episode_footer":
        if first.get("type") != "episode_header" \
                or last.get("type") != "episode_footer":
            raise ValueError("raw log has incomplete header/footer wrapper")
        return events[1:-1]
    return events


def served_model_families(events: list[dict]) -> list[str]:
    families = {
        public_model_family(event.get("model"))
        for event in events
        if isinstance(event, dict)
        and event.get("type") in {"text", "reasoning", "tool_call", "tool_result"}
        and event.get("model")
    }
    return sorted(families)


def record_field_problems(record: dict) -> list[str]:
    problems: list[str] = []
    extra = set(record) - TOP_LEVEL_FIELDS
    if extra:
        problems.append(f"record has unpublished top-level fields: {sorted(extra)}")
    audit = record.get("audit")
    if isinstance(audit, dict):
        extra = set(audit) - AUDIT_FIELDS
        if extra:
            problems.append(f"audit has unpublished fields: {sorted(extra)}")
        for row in audit.get("tool_results") or []:
            if isinstance(row, dict):
                extra = set(row) - TOOL_RESULT_FIELDS
                if extra:
                    problems.append(
                        f"tool result row has unpublished fields: {sorted(extra)}")
                    break
    provenance = record.get("provenance")
    if isinstance(provenance, dict):
        extra = set(provenance) - PROVENANCE_FIELDS
        if extra:
            problems.append(
                f"provenance has unpublished fields: {sorted(extra)}")
    source = record.get("source")
    if isinstance(source, dict):
        extra = set(source) - SOURCE_FIELDS
        if extra:
            problems.append(f"source has unpublished fields: {sorted(extra)}")
    for i, msg in enumerate(record.get("messages") or []):
        if not isinstance(msg, dict):
            continue
        allowed = MESSAGE_FIELDS.get(str(msg.get("role")))
        if allowed is not None:
            extra = set(msg) - allowed
            if extra:
                problems.append(
                    f"message {i} has unpublished fields: {sorted(extra)}")
    for i, tool in enumerate(record.get("tools") or []):
        if not isinstance(tool, dict):
            continue
        extra = set(tool) - TOOL_FIELDS
        if extra:
            problems.append(
                f"tool {i} has unpublished fields: {sorted(extra)}")
        fn = tool.get("function")
        if isinstance(fn, dict):
            extra = set(fn) - TOOL_FUNCTION_FIELDS
            if extra:
                problems.append(
                    f"tool {i} function has unpublished fields: {sorted(extra)}")
    return problems


def project_public_record(record: dict) -> dict:
    out = {key: copy.deepcopy(record[key])
           for key in TOP_LEVEL_FIELDS if key in record}
    audit = out.get("audit")
    if isinstance(audit, dict):
        out["audit"] = {key: audit[key] for key in AUDIT_FIELDS if key in audit}
        rows = out["audit"].get("tool_results")
        if isinstance(rows, list):
            out["audit"]["tool_results"] = [
                {key: row[key] for key in TOOL_RESULT_FIELDS if key in row}
                if isinstance(row, dict) else row
                for row in rows
            ]
    provenance = out.get("provenance")
    if isinstance(provenance, dict):
        out["provenance"] = {
            key: provenance[key] for key in PROVENANCE_FIELDS if key in provenance
        }
    source = out.get("source")
    if isinstance(source, dict):
        out["source"] = {
            key: source[key] for key in SOURCE_FIELDS if key in source
        }
    messages = out.get("messages")
    if isinstance(messages, list):
        projected = []
        for msg in messages:
            if not isinstance(msg, dict):
                projected.append(msg)
                continue
            allowed = MESSAGE_FIELDS.get(str(msg.get("role")), frozenset())
            projected.append({key: msg[key] for key in allowed if key in msg})
        out["messages"] = projected
    tools = out.get("tools")
    if isinstance(tools, list):
        projected_tools = []
        for tool in tools:
            if not isinstance(tool, dict):
                projected_tools.append(tool)
                continue
            clean = {key: tool[key] for key in TOOL_FIELDS if key in tool}
            fn = clean.get("function")
            if isinstance(fn, dict):
                clean["function"] = {
                    key: fn[key] for key in TOOL_FUNCTION_FIELDS if key in fn
                }
            projected_tools.append(clean)
        out["tools"] = projected_tools
    return out


def validate_record(record: dict) -> list[str]:
    problems: list[str] = []
    if not isinstance(record, dict):
        return ["record is not an object"]
    if record.get("schema_version") != SCHEMA_VERSION:
        problems.append("wrong schema_version")
    messages = record.get("messages")
    if not isinstance(messages, list) or not messages:
        return problems + ["messages is empty or not a list"]
    if messages[0].get("role") != "user":
        problems.append("first message is not the user ticket")
    audit = record.get("audit")
    if not isinstance(audit, dict):
        return problems + ["audit is missing"]
    if audit.get("use") not in POOLS:
        problems.append("unknown audit.use")
    if audit.get("outcome") not in OUTCOMES:
        problems.append("unknown audit.outcome")
    if audit.get("integrity") != "verified":
        problems.append("record failed integrity")
    if not isinstance(audit.get("plan_record"), dict):
        problems.append("audit.plan_record is missing")
    if not isinstance(audit.get("has_plan_annotation"), bool):
        problems.append("audit.has_plan_annotation is not a boolean")
    if not isinstance(audit.get("selection_records"), list):
        problems.append("audit.selection_records is missing")
    if audit.get("reasoning_source") not in {"provider", "unavailable"}:
        problems.append("audit.reasoning_source is invalid")
    policy_problems: list[str] = []
    oracle_problems: list[str] = []
    if "terminal_infrastructure_error" in audit \
            and audit.get("terminal_infrastructure_error"):
        policy_problems.append("terminal infrastructure error")

    tools = record.get("tools")
    tool_names: set[str] = set()
    if not isinstance(tools, list):
        problems.append("tools is not a list")
    else:
        for entry in tools:
            fn = entry.get("function") if isinstance(entry, dict) else None
            if not isinstance(fn, dict) or not fn.get("name"):
                problems.append("tool entry has no function.name")
            else:
                tool_names.add(str(fn["name"]))

    call_ids: list[str] = []
    result_ids: list[str] = []
    pending: set[str] = set()
    has_final = False
    truncated_count = 0
    for i, msg in enumerate(messages):
        if not isinstance(msg, dict):
            problems.append(f"message {i} is not an object")
            continue
        role = msg.get("role")
        if role not in {"user", "assistant", "tool"}:
            problems.append(f"message {i} has role {role!r}")
        if not isinstance(msg.get("content"), str):
            problems.append(f"message {i} content is not a string")
        if role == "assistant":
            calls = msg.get("tool_calls") or []
            if calls and pending:
                problems.append(f"message {i} call turn before prior results")
            if not calls and i == len(messages) - 1 \
                    and str(msg.get("content") or "").strip():
                has_final = True
            for call in calls:
                if not isinstance(call, dict):
                    problems.append(f"message {i} call is not an object")
                    continue
                if "name" in call or "arguments" in call:
                    problems.append(f"message {i} call has flat duplicate fields")
                cid = call.get("id")
                if not isinstance(cid, str) or not cid:
                    problems.append(f"message {i} call id is empty")
                else:
                    call_ids.append(cid)
                    pending.add(cid)
                fn = call.get("function")
                if not isinstance(fn, dict) or not fn.get("name"):
                    problems.append(f"message {i} call lacks function.name")
                else:
                    name = str(fn["name"])
                    if name not in tool_names:
                        problems.append(f"message {i} call {name!r} has no tool")
                    args = fn.get("arguments")
                    if not isinstance(args, dict):
                        problems.append(f"message {i} call arguments is not object")
                    if name.lower() in {"bash", "execute", "shell", "background"}:
                        text = _scan(args)
                        if EXTERNAL_URL_RE.search(text) \
                                or EGRESS_COMMAND_RE.search(text):
                            policy_problems.append(
                                f"message {i} contains external egress")
                if call.get("parse_status") == "error":
                    if not isinstance(call.get("arguments_raw"), str) \
                            or not call["arguments_raw"]:
                        problems.append(f"message {i} rejected call lost args_raw")
        elif role == "tool":
            cid = msg.get("tool_call_id")
            if not isinstance(cid, str) or not cid:
                problems.append(f"message {i} tool_call_id is empty")
            else:
                result_ids.append(cid)
                pending.discard(cid)
            name = msg.get("name")
            if not isinstance(name, str) or name not in tool_names:
                problems.append(f"message {i} tool result name has no tool")
            outcome = msg.get("outcome")
            if outcome not in {"worked", "failed"}:
                problems.append(f"message {i} tool result has invalid outcome")
            truncated = msg.get("truncated")
            original_chars = msg.get("original_chars")
            dropped_chars = msg.get("dropped_chars")
            if not isinstance(truncated, bool):
                problems.append(f"message {i} tool result has no truncated flag")
            elif truncated:
                truncated_count += 1
                if TRUNCATION_MARKER not in str(msg.get("content") or ""):
                    problems.append(f"message {i} truncated result has no marker")
                if not isinstance(original_chars, int) or original_chars <= len(str(msg.get("content") or "")):
                    problems.append(f"message {i} truncated result has bad original_chars")
                if not isinstance(dropped_chars, int) or dropped_chars <= 0:
                    problems.append(f"message {i} truncated result has bad dropped_chars")
                digest = msg.get("original_sha256")
                if not isinstance(digest, str) or len(digest) != 64:
                    problems.append(f"message {i} truncated result has no original_sha256")
            else:
                if original_chars != len(str(msg.get("content") or "")):
                    problems.append(f"message {i} original_chars mismatch")
                if dropped_chars != 0:
                    problems.append(f"message {i} dropped_chars is not zero")
                if TRUNCATION_MARKER in str(msg.get("content") or ""):
                    problems.append(f"message {i} untruncated result has a marker")
        elif role == "user" and i > 0:
            # Additional user turns are permitted only for explicit review
            # tasks; a training record never starts with one after index 0.
            pass

    if sorted(call_ids) != sorted(result_ids):
        problems.append("tool calls and results are not paired 1:1")
    if len(set(call_ids)) != len(call_ids):
        problems.append("duplicate tool call id")
    if pending:
        problems.append("unanswered tool calls remain")
    if audit.get("ends_with_final_answer") and not has_final:
        problems.append("audit claims final answer but record has none")
    if audit.get("truncated_tool_results") != truncated_count:
        problems.append("audit truncated_tool_results count mismatch")
    if bool(audit.get("export_truncated")) != bool(truncated_count):
        problems.append("audit export_truncated flag mismatch")
    plan = audit.get("plan_record")
    if isinstance(plan, dict):
        if not isinstance(plan.get("detected"), bool):
            problems.append("plan_record.detected is not boolean")
        elif audit.get("has_plan_annotation") != bool(plan.get("detected")):
            problems.append("has_plan_annotation disagrees with plan_record")
    selection = audit.get("selection_records")
    if isinstance(selection, list):
        if len(selection) != len(call_ids):
            problems.append("selection_records count differs from tool calls")
        else:
            selected_ids = [x.get("tool_call_id") if isinstance(x, dict) else None
                            for x in selection]
            if selected_ids != call_ids:
                problems.append("selection_records do not match call order")

    # Policy text checks use the final model-visible stream.
    use = audit.get("use")
    reasons = set(audit.get("reasons") or [])
    for msg in messages:
        content = str(msg.get("content") or "")
        if msg.get("role") == "tool" and SENSITIVE_INTERNAL_RE.search(content):
            policy_problems.append("record exposes internal pipeline file")
        if msg.get("role") == "assistant" and DETECTOR_EVASION_RE.search(content):
            policy_problems.append("record discusses detector evasion")
        if has_test_access(content, _ORACLE_POLICY, include_runners=False):
            oracle_problems.append("record exposes a test path")
        if msg.get("role") == "assistant":
            reasoning = str(msg.get("reasoning_content") or "")
            if has_test_access(reasoning, _ORACLE_POLICY, include_runners=False):
                oracle_problems.append("reasoning exposes a test path")
            for call in msg.get("tool_calls") or []:
                args = _scan((call.get("function") or {}).get("arguments") or {})
                if SENSITIVE_INTERNAL_RE.search(args):
                    policy_problems.append("record accesses internal pipeline file")
                if has_test_access(args, _ORACLE_POLICY, include_runners=True):
                    oracle_problems.append("record accesses or runs seeded tests")
    problems.extend(sorted(set(oracle_problems)))
    if use in {"sft", "cpt"}:
        problems.extend(sorted(set(policy_problems)))

    if use == "sft":
        if audit.get("outcome") != "success":
            problems.append("SFT record is not successful")
        if not has_final:
            problems.append("SFT record has no final answer")
        if not audit.get("standalone", False):
            problems.append("SFT record is not standalone")
        if SFT_BLOCKERS & reasons:
            problems.append("SFT record has a blocking reason")
    if use in {"sft", "cpt"}:
        if TRAIN_BLOCKERS & reasons:
            problems.append("training record has a blocking reason")
        if audit.get("provider_events_removed", 0):
            problems.append("training record removed provider errors")
        if not audit.get("standalone", False):
            problems.append("training record is not standalone")
    problems.extend(record_field_problems(record))
    return problems
