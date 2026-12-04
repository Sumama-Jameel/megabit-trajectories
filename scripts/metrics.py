#!/usr/bin/env python3
"""Compute every published number once, from the files themselves.

Every count in the documentation is rendered from ``metrics.json``. Nothing is
typed by hand, so a number in the README cannot drift away from the dataset it
describes. That drift is how the corpus ended up claiming 591 merged calls when
the real figure was 455.

The output is deterministic: no wall clock, stable ordering, fixed float
rounding. Two runs on the same tree produce the same bytes, which the release
verifier checks.

Writes:

    metrics.json    the numbers, plus the digests of the artifacts they describe
    counts.json     the flat summary consumers already read, same values

Usage:

    python3 scripts/metrics.py
    python3 scripts/metrics.py --check

Exit codes: 0 written or current, 1 drift in check mode, 2 cannot run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
METRICS_PATH = ROOT / "metrics.json"
COUNTS_PATH = ROOT / "counts.json"
TIERS = ["cpt", "sft", "research", "quarantine"]
TAIL_CALL = 400


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def median(values: list[float]) -> float:
    return round(statistics.median(values), 4) if values else 0.0


def episode_dirs() -> list[Path]:
    return sorted(d for d in (ROOT / "episodes").iterdir()
                  if d.is_dir() and (d / f"{d.name}.episode.jsonl").exists())


def count_raw_events(ep: Path) -> dict:
    """Count tool_call events and reasoning payloads in the raw log."""
    calls = 0
    reasoning = 0
    reasoning_chars = 0
    with (ep / f"{ep.name}.episode.jsonl").open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if event.get("type") == "tool_call":
                calls += 1
            for key in ("reasoning", "reasoning_content"):
                value = event.get(key)
                if isinstance(value, str) and value.strip():
                    reasoning += 1
                    reasoning_chars += len(value)
    return {"raw_tool_calls": calls, "raw_reasoning_events": reasoning,
            "raw_reasoning_chars": reasoning_chars}


def evidence_counts(ep: Path) -> dict:
    """The exporter's own per-episode accounting, if it shipped one.

    ``evidence/calls.json`` carries a ``counts`` block written when the episode
    was exported. It is the only record of how many calls were restored and how
    many were left out, so metrics reads it rather than reconstructing the
    numbers from a difference that could mean several things.
    """
    path = ep / "evidence" / "calls.json"
    if not path.exists():
        return {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    counts = doc.get("counts") if isinstance(doc, dict) else None
    return {k: v for k, v in (counts or {}).items() if isinstance(v, int)}


def build() -> dict:
    episodes = episode_dirs()
    index = json.loads((ROOT / "episodes" / "index.json").read_text(encoding="utf-8"))
    index_by_id = {row["task_id"]: row for row in index}

    roles = Counter()
    tool_names = Counter()
    models = Counter()
    repos = Counter()
    review_rounds = Counter()
    attempts = Counter()
    terminal = Counter()
    per_episode_calls: list[int] = []
    composite: list[float] = []
    lines: list[float] = []
    total_messages = 0
    total_calls = 0
    total_chars = 0
    per_episode_chars: list[int] = []
    call_turns = 0
    text_only_turns = 0
    tool_errors = 0
    licenses = Counter()
    truncated_messages = 0
    dropped_chars = 0
    reasoning_messages = 0
    reasoning_chars = 0
    max_chars = 0
    max_chars_episode = ""
    parallel_turns = 0
    tests_passed = 0
    verification_passed = 0
    ends_with_answer = 0
    unrecoverable = 0
    raw_calls = 0
    declared = Counter()
    declared_episodes = 0
    restorations = 0
    tooling_artifacts = 0

    for ep in episodes:
        row = json.loads((ep / f"{ep.name}.sample.jsonl")
                         .read_text(encoding="utf-8").splitlines()[0])
        meta = row["metadata"]
        messages = row["messages"]
        total_messages += len(messages)
        calls = 0
        episode_chars = 0
        for m in messages:
            roles[m["role"]] += 1
            episode_chars += len(m.get("content") or "")
            if m["role"] == "assistant":
                if m.get("tool_calls"):
                    call_turns += 1
                elif str(m.get("content") or "").strip():
                    text_only_turns += 1
            if m["role"] == "tool":
                if m.get("error") or str(m.get("content") or "").startswith(
                        "Tool execution failed"):
                    tool_errors += 1
            if m.get("truncated"):
                truncated_messages += 1
                dropped_chars += int(m.get("dropped_chars") or 0)
            if m.get("reasoning_content"):
                reasoning_messages += 1
                reasoning_chars += len(m["reasoning_content"])
            length = len(m.get("content") or "")
            if length > max_chars:
                max_chars, max_chars_episode = length, ep.name
            turn_calls = m.get("tool_calls") or []
            calls += len(turn_calls)
            if len(turn_calls) > 1:
                parallel_turns += 1
            for call in turn_calls:
                name = call.get("name") or (call.get("function") or {}).get("name")
                if name:
                    tool_names[name] += 1
        total_calls += calls
        per_episode_calls.append(calls)
        total_chars += episode_chars
        per_episode_chars.append(episode_chars)
        licenses[row["provenance"].get("license_spdx") or "unknown"] += 1
        composite.append(float(meta.get("composite_similarity") or 0.0))
        lines.append(float((row.get("verification") or {}).get("line_similarity") or 0.0))
        models[meta.get("model") or "unknown"] += 1
        repos[row["provenance"].get("repo_name") or "unknown"] += 1
        review_rounds[str(meta.get("review_rounds"))] += 1
        attempts[str(meta.get("attempts"))] += 1
        terminal[meta.get("terminal_state") or "unknown"] += 1
        tests_passed += 1 if meta.get("tests_passed") else 0
        verification_passed += 1 if (row.get("verification") or {}).get("passed") else 0
        ends_with_answer += 1 if meta.get("ends_with_final_answer") else 0
        unrecoverable += 1 if meta.get("reasoning_unrecoverable") else 0
        tooling_artifacts += len(meta.get("tooling_artifacts") or [])
        raw = count_raw_events(ep)
        raw_calls += raw["raw_tool_calls"]
        counts = evidence_counts(ep)
        if counts:
            declared.update(counts)
            declared_episodes += 1
        if (ep / "evidence" / "restore_failure_recovery.jsonl").exists() or \
                (ep / "evidence" / "restore_rejection.jsonl").exists():
            restorations += 1

    splits = {}
    for tier in TIERS:
        path = ROOT / "splits" / f"{tier}.json"
        splits[tier] = (json.loads(path.read_text(encoding="utf-8")).get("count", 0)
                        if path.exists() else 0)

    model_index = {}
    model_index_path = ROOT / "episodes" / "models.json"
    if model_index_path.exists():
        model_index = json.loads(model_index_path.read_text(encoding="utf-8"))

    tools_path = ROOT / "episodes" / "tools.json"
    tools_doc = json.loads(tools_path.read_text(encoding="utf-8"))
    payload = json.dumps(tools_doc["tools"], sort_keys=True, separators=(",", ":"))

    similar = sorted(composite)
    payload_files = 0
    payload_bytes = 0
    for path in (ROOT / "episodes").rglob("*"):
        if path.is_file():
            payload_files += 1
            payload_bytes += path.stat().st_size

    metrics = {
        "kind": "megabit.dataset.metrics",
        "schema": 1,
        "generated_by": "scripts/metrics.py",
        "note": "Every number here is computed from the files. Documentation renders these values and never restates them.",
        "episodes": len(episodes),
        "messages": {
            "total": total_messages,
            "by_role": dict(sorted(roles.items())),
            "assistant_turns_with_calls": call_turns,
            "text_only_answer_turns": text_only_turns,
            "max_content_chars": max_chars,
            "max_content_episode": max_chars_episode,
            "chars_total": total_chars,
            "chars_median_per_episode": int(statistics.median(per_episode_chars)),
            "chars_max_per_episode": max(per_episode_chars),
        },
        "tool_calls": {
            "total": total_calls,
            "min_per_episode": min(per_episode_calls) if per_episode_calls else 0,
            "median_per_episode": int(statistics.median(per_episode_calls)) if per_episode_calls else 0,
            "max_per_episode": max(per_episode_calls) if per_episode_calls else 0,
            "mean_per_episode": round(total_calls / len(episodes), 1) if episodes else 0.0,
            "turns_with_parallel_calls": parallel_turns,
            "by_name": dict(sorted(tool_names.items())),
        },
        "truncation": {
            "messages": truncated_messages,
            "dropped_chars": dropped_chars,
            "observed_max_message_chars": max_chars,
            "configured_bound_chars": (tools_doc.get("truncation") or {}).get("max_message_chars"),
        },
        "reasoning": {
            "messages": reasoning_messages,
            "chars": reasoning_chars,
            "episodes_with_reasoning": sum(1 for ep in episodes
                                           if json.loads((ep / f"{ep.name}.sample.jsonl")
                                                         .read_text(encoding="utf-8")
                                                         .splitlines()[0])
                                           ["metadata"].get("reasoning_available")),
            "episodes_without_reasoning": len(episodes) - sum(
                1 for ep in episodes
                if json.loads((ep / f"{ep.name}.sample.jsonl")
                              .read_text(encoding="utf-8").splitlines()[0])
                ["metadata"].get("reasoning_available")),
            "episodes_unrecoverable": unrecoverable,
        },
        "similarity": {
            "composite_median": median(similar),
            "composite_p25": round(similar[len(similar) // 4], 4) if similar else 0.0,
            "composite_p75": round(similar[(len(similar) * 3) // 4], 4) if similar else 0.0,
            "line_median": median(lines),
            "exact_matches": sum(1 for ep in episodes
                                 if json.loads((ep / f"{ep.name}.sample.jsonl")
                                               .read_text(encoding="utf-8")
                                               .splitlines()[0])
                                 ["verification"].get("exact_match")),
        },
        "quality": {
            "tests_passed": tests_passed,
            "verification_passed": verification_passed,
            "ends_with_final_answer": ends_with_answer,
            "tooling_artifacts_classified": tooling_artifacts,
            "tool_error_results": tool_errors,
        },
        "licenses": dict(sorted(licenses.items())),
        "attempts": dict(sorted(attempts.items())),
        "review_rounds": dict(sorted(review_rounds.items())),
        "terminal_state": dict(sorted(terminal.items())),
        "models": dict(sorted(models.items())),
        "models_configured": dict(sorted((model_index.get("configured") or {}).items())),
        "models_rerouted": model_index.get("rerouted", 0),
        "model_routes": dict(sorted((model_index.get("routes") or {}).items())),
        "repos": dict(sorted(repos.items())),
        "splits": splits,
        "tooling": {
            "declared_tools": len(tools_doc["tools"]),
            "tools_payload_sha256": hashlib.sha256(payload.encode()).hexdigest(),
            "tools_file_sha256": sha256_file(tools_path),
            "truncation_marker_present": bool(
                (tools_doc.get("truncation") or {}).get("marker")),
        },
        "corpus": {
            "raw_tool_calls": raw_calls,
            "sample_tool_calls": total_calls,
            "restored_tool_calls": declared.get("restored_tool_calls", 0),
            "restored_failure_recovery": declared.get("failure_recovery_tool_calls", 0),
            "restored_rejection_example": declared.get("rejection_example_calls", 0),
            "left_out_tool_calls": declared.get("missing_tool_calls", 0),
            "episodes_with_call_evidence": declared_episodes,
            "episodes_with_restore_evidence": restorations,
            "note": "Call accounting as the exporter recorded it in evidence/calls.json. restored = failure recovery + rejection example. left_out calls exist in the raw log and are not in the sample, mainly duplicate tails and the quarantined corrupt call.",
        },
        "files": {
            "payload_files": payload_files,
            "payload_bytes": payload_bytes,
            "payload_mb": round(payload_bytes / 1_000_000, 1),
            "episode_dirs": len(episodes),
            "evidence_manifests": sum(1 for ep in episodes
                                      if (ep / "evidence" / "manifest.json").exists()),
            "index_rows": len(index_by_id),
        },
    }
    return metrics


def counts_view(metrics: dict) -> dict:
    """The flat summary consumers already read, kept in the same shape."""
    return {
        "episodes": metrics["episodes"],
        "messages": metrics["messages"]["total"],
        "raw_tool_calls": metrics["corpus"]["raw_tool_calls"],
        "sample_tool_calls": metrics["corpus"]["sample_tool_calls"],
        "restored_tool_calls": metrics["corpus"]["restored_tool_calls"],
        "reasoning_events": metrics["reasoning"]["messages"],
        "reasoning_chars": metrics["reasoning"]["chars"],
        "truncated_messages": metrics["truncation"]["messages"],
        "generated_by": "scripts/metrics.py",
        "generated_from": "metrics.json",
    }


def render(doc: dict) -> str:
    return json.dumps(doc, indent=1, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute published metrics")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        metrics = build()
    except Exception as exc:  # noqa: BLE001
        print(f"metrics cannot run: {exc}")
        return 2
    outputs = {METRICS_PATH: render(metrics), COUNTS_PATH: render(counts_view(metrics))}
    if args.check:
        problems = [path.name for path, text in outputs.items()
                    if not path.exists() or path.read_text(encoding="utf-8") != text]
        for name in problems:
            print(f"FAIL {name}: differs from a fresh compute")
        if problems:
            return 1
        print("metrics current")
        return 0
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8")
    print(f"wrote metrics.json and counts.json: {metrics['episodes']} episodes, "
          f"{metrics['tool_calls']['total']} tool calls, "
          f"{metrics['messages']['total']} messages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
