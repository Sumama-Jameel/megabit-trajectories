#!/usr/bin/env python3
"""One implementation of the message-shape rules used across the corpus.

``check_shape.py``, ``verify.py`` and ``scripts/validate.py`` all ask the same
questions about a sample. Keeping the answers in one dependency-free module
stops the three callers from drifting apart. Nothing here rewrites data.
"""

from __future__ import annotations

from typing import Any


def is_kept_rejection(call: dict) -> bool:
    """True for a model-made call kept with its rejection text.

    The arguments of such a call were unparseable by the harness. They stay in
    ``arguments_raw``, never in a fake JSON object.
    """
    return (call.get("parse_status") == "error"
            and isinstance(call.get("arguments_raw"), str)
            and bool(call.get("arguments_raw")))


def sample_merge_invariant(messages: list[dict]) -> bool:
    """True when no two assistant turns sit next to each other.

    Adjacent assistant turns are invalid chat structure: a call opened in the
    first turn is still unanswered when the second begins. Narration that
    announces a call belongs in that call's turn, not in a separate message.
    """
    for i in range(len(messages) - 1):
        if (messages[i].get("role") == "assistant"
                and messages[i + 1].get("role") == "assistant"):
            return False
    return True


def sample_has_no_split_tool_blocks(messages: list[dict]) -> bool:
    """The same invariant as :func:`sample_merge_invariant`, named by symptom."""
    return sample_merge_invariant(messages)


def final_narration_is_duplicate(messages: list[dict]) -> bool:
    """True when the final text repeats the whole earlier narration.

    The old exporter appended an accumulated narration buffer as a last turn.
    Trained as-is that teaches a model to restate the session before answering.
    """
    if not messages or messages[-1].get("role") != "assistant":
        return False
    if messages[-1].get("tool_calls"):
        return False
    prior = "".join(m.get("content") or "" for m in messages[:-1]
                    if m.get("role") == "assistant")
    return bool(prior) and (messages[-1].get("content") or "") == prior


def merged_parallel_count(messages: list[dict]) -> int:
    """Calls folded into compound turns by the exporter.

    A kept rejection is not an exporter merge, so it is excluded here. That is
    why the v1 and v2 records of the same episode report the same number.
    """
    total = 0
    for message in messages:
        if message.get("role") != "assistant":
            continue
        calls = [c for c in (message.get("tool_calls") or [])
                 if not is_kept_rejection(c)]
        if len(calls) > 1:
            total += len(calls) - 1
    return total


def result_ids_after_call_turns(messages: list[dict]) -> list[tuple[int, list[str], list[str]]]:
    """For each call turn: its index, call ids, and the following result ids.

    Parallel results are not required to appear in call order; the harness
    writes them in completion order. They must, however, all sit in the block
    directly after the turn that opened them.
    """
    out: list[tuple[int, list[str], list[str]]] = []
    i = 0
    while i < len(messages):
        message = messages[i]
        ids = [str(c.get("id")) for c in (message.get("tool_calls") or [])
               if isinstance(c, dict)]
        if not ids:
            i += 1
            continue
        j = i + 1
        results: list[str] = []
        while j < len(messages) and messages[j].get("role") == "tool":
            results.append(str(messages[j].get("tool_call_id")))
            j += 1
        out.append((i, ids, results))
        i = j
    return out


def rejection_pairing_problems(messages: list[dict]) -> list[str]:
    """Problems in the kept-rejection wrapper and its paired tool result.

    Used by both the light check in ``verify.py`` and the full validator, so a
    kept bad call is judged by one rule in both places.
    """
    problems: list[str] = []
    by_id: dict[str, dict] = {str(m.get("tool_call_id")): m for m in messages
                              if m.get("role") == "tool"}
    for index, message in enumerate(messages):
        for call in (message.get("tool_calls") or []):
            cid = str(call.get("id"))
            kept = is_kept_rejection(call)
            if not kept and "arguments_raw" in call:
                problems.append(f"messages[{index}] {cid}: arguments_raw without a parse error")
            if not kept:
                continue
            if call.get("parse_status") != "error":
                problems.append(f"messages[{index}] {cid}: kept rejection is not marked")
            tool = by_id.get(cid)
            if tool is None:
                problems.append(f"messages[{index}] {cid}: kept rejection has no tool result")
                continue
            if tool.get("error") != "rejected":
                problems.append(f"messages[{index}] {cid}: kept rejection lacks rejection marker")
            if not str(tool.get("content") or "").strip():
                problems.append(f"messages[{index}] {cid}: kept rejection has no error text")
    return problems


def json_object(value: Any) -> bool:
    """True only for a real JSON object, never a string or a list."""
    return isinstance(value, dict)
