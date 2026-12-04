#!/usr/bin/env python3
"""Measure what a trainer actually gets, and fail when it is less than promised.

Existing gates prove the corpus is internally consistent. None of them answer the
question a consumer asks: is this worth training on? This script answers it with
measurements, compares them against ``specs/coverage_targets.json``, and writes
``reports/value.json`` so the answer is reviewable rather than rhetorical.

Hard failures:

    coverage dimension below its promised minimum
    a trainable row with missing evidence
    metrics.json, catalog.json or the split files stale against the tree
    documentation stale against metrics

Soft observations, published but not fatal:

    language and model spread, failure density, reasoning share, tier balance

    python3 scripts/audit_value.py
    python3 scripts/audit_value.py --json

Exit codes: 0 every promise kept, 1 a promise broken, 2 cannot run.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

TARGETS_PATH = ROOT / "specs" / "coverage_targets.json"
REPORT_PATH = ROOT / "reports" / "value.json"

LANGUAGE_BY_EXT = {
    ".py": "Python", ".pyi": "Python", ".js": "JavaScript", ".mjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".go": "Go", ".rs": "Rust",
    ".rb": "Ruby", ".java": "Java", ".php": "PHP", ".c": "C", ".h": "C",
    ".cc": "C++", ".cpp": "C++",
}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def samples() -> list[dict]:
    out = []
    for path in sorted((ROOT / "episodes").glob("*/*.sample.jsonl")):
        out.append(json.loads(path.read_text(encoding="utf-8").splitlines()[0]))
    return out


def languages() -> list[str]:
    found = set()
    for path in (ROOT / "episodes").glob("*/evidence/upstream.json"):
        doc = load(path)
        for name in doc.get("target_files") or []:
            ext = Path(name).suffix
            if ext in LANGUAGE_BY_EXT:
                found.add(LANGUAGE_BY_EXT[ext])
    return sorted(found)


def signals(rows: list[dict], metrics: dict) -> dict:
    errored = 0
    recovered = 0
    for row in rows:
        messages = row["messages"]
        errors = [i for i, m in enumerate(messages)
                  if m["role"] == "tool" and (m.get("error") or
                                              str(m.get("content") or "")
                                              .startswith("Tool execution failed"))]
        if errors:
            errored += 1
        if errors and any(m["role"] == "tool" and not m.get("error")
                          for m in messages[errors[-1] + 1:]):
            recovered += 1
    return {
        "episodes_with_a_failed_tool_result": errored,
        "episodes_that_continued_after_a_failure": recovered,
        "episodes_with_more_than_one_review_round": sum(
            1 for row in rows if (row["metadata"].get("review_rounds") or 1) > 1),
        "episodes_with_restored_calls": metrics["corpus"]["episodes_with_restore_evidence"],
        "episodes_that_hit_the_iteration_cap": metrics["terminal_state"].get(
            "iteration_cap", 0),
    }


def coverage(metrics: dict, rows: list[dict], evidence: dict) -> list[dict]:
    index = load(ROOT / "episodes" / "index.json")
    values = {
        "repositories": len(metrics["repos"]),
        "languages": len(languages()),
        "models": len(metrics["models"]),
        "tools": len(metrics["tool_calls"]["by_name"]),
        "episodes": metrics["episodes"],
        "verified_share": round(
            sum(1 for row in index if row.get("status") == "verified")
            / max(metrics["episodes"], 1), 4),
        "sft_rows": metrics["splits"]["sft"],
        "failure_signal": metrics["quality"]["tool_error_results"],
        "reasoning_episodes": metrics["reasoning"]["episodes_with_reasoning"],
    }
    targets = load(TARGETS_PATH)["dimensions"]
    out = []
    for dimension in targets:
        dim_id = dimension["id"]
        if dim_id not in values:
            out.append({**dimension, "value": None, "ok": False,
                        "detail": "no measurement is defined for this dimension"})
            continue
        value = values[dim_id]
        minimum = dimension["minimum"]
        out.append({
            "id": dim_id,
            "value": value,
            "minimum": minimum,
            "unit": dimension["unit"],
            "reason": dimension["reason"],
            "ok": value >= minimum,
        })
    return out


def freshness() -> list[str]:
    problems = []
    import build_splits  # noqa: PLC0415
    import metrics as metrics_mod  # noqa: PLC0415
    import render_docs  # noqa: PLC0415

    try:
        docs, errors = build_splits.build()
        problems.extend(f"splits: {error}" for error in errors)
        problems.extend(f"splits: {problem}" for problem in build_splits.check(docs))
    except Exception as exc:  # noqa: BLE001
        problems.append(f"splits cannot be built: {exc}")
    try:
        computed = metrics_mod.render(metrics_mod.build())
        on_disk = (ROOT / "metrics.json").read_text(encoding="utf-8")
        if computed != on_disk:
            problems.append("metrics.json is stale")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"metrics cannot be computed: {exc}")
    problems.extend(render_docs.check(ROOT))
    return problems


def build() -> dict:
    metrics = load(ROOT / "metrics.json")
    rows = samples()
    evidence_path = REPORT_PATH.parent / "evidence.json"
    evidence = load(evidence_path) if evidence_path.exists() else {"rows": [],
                                                                   "totals": {}}
    gaps = [row["task_id"] for row in evidence.get("rows") or []
            if row.get("tier") in ("sft", "cpt") and row.get("missing")]
    return {
        "kind": "megabit.audit.value",
        "generated_by": "scripts/audit_value.py",
        "note": "What a trainer gets, measured. Coverage minimums come from specs/coverage_targets.json.",
        "tiers": metrics["splits"],
        "trainable_episodes": metrics["splits"]["sft"] + metrics["splits"]["cpt"],
        "trainable_tool_calls": (
            load(ROOT / "splits" / "sft.json")["tool_calls"]
            + load(ROOT / "splits" / "cpt.json")["tool_calls"]),
        "coverage": coverage(metrics, rows, evidence),
        "signals": signals(rows, metrics),
        "evidence_gaps": gaps,
        "failures": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit dataset value")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        doc = build()
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"audit_value cannot run: {exc}")
        return 2
    failures = []
    for dimension in doc["coverage"]:
        if not dimension["ok"]:
            failures.append(
                f"coverage {dimension['id']}: {dimension['value']} "
                f"< promised {dimension['minimum']} {dimension.get('unit', '')}".rstrip())
    for task_id in doc["evidence_gaps"]:
        failures.append(f"evidence gap on a trainable row: {task_id}")
    failures.extend(freshness())
    doc["failures"] = failures
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                           encoding="utf-8")
    if args.json:
        print(json.dumps(doc, indent=1, sort_keys=True))
    else:
        print(f"trainable: {doc['tiers']['sft']} sft + {doc['tiers']['cpt']} cpt "
              f"= {doc['trainable_episodes']} episodes, "
              f"{doc['trainable_tool_calls']:,} tool calls")
        print()
        for dimension in doc["coverage"]:
            mark = "ok  " if dimension["ok"] else "FAIL"
            print(f"{mark} {dimension['id']:20s} {str(dimension['value']):>8s} "
                  f"(minimum {dimension['minimum']})")
        print()
        for key, value in doc["signals"].items():
            print(f"     {key.replace('_', ' ')}: {value}")
        if failures:
            print()
            for failure in failures:
                print(f"FAIL {failure}")
            return 1
        print("\nevery promise in coverage_targets.json is kept")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
