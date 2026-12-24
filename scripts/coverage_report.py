#!/usr/bin/env python3
"""Report truthful corpus coverage without changing any data.

Shows tool share, repo share, pool sizes, plan/selection/reasoning coverage,
truncation, outcomes, and tool-use-only record count.  This is a report, not
a balance gate: the fine-tuner selects the training mix.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    tools: Counter[str] = Counter()
    repos: Counter[str] = Counter()
    pools: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    truncated = failed = worked = 0
    plan_records = plan_detected = 0
    selection_records = reasoning_records = 0
    no_tool = 0
    for pool in ("sft", "cpt", "research", "quarantine"):
        doc = json.loads((root / "splits" / f"{pool}.json").read_text(
            encoding="utf-8"))
        for row in doc.get("records") or []:
            rel = row.get("path") or row.get("private_path")
            path = root / rel if rel else None
            if path is None or not path.is_file():
                continue
            rec = json.loads(path.read_text(encoding="utf-8").split("\n")[0])
            audit = rec.get("audit") or {}
            audit_use = str(audit.get("use") or pool)
            pools[audit_use] += 1
            outcomes[str(audit.get("outcome"))] += 1
            prov = rec.get("provenance") or {}
            repos[str(prov.get("repo_name") or "unknown")] += 1
            rec_calls = 0
            for msg in rec.get("messages") or []:
                for call in msg.get("tool_calls") or []:
                    rec_calls += 1
                    tools[str((call.get("function") or {}).get("name"))] += 1
            if rec_calls == 0:
                no_tool += 1
            truncated += int(audit.get("truncated_tool_results", 0))
            failed += int(audit.get("failed_tool_results", 0))
            worked += int(audit.get("worked_tool_results", 0))
            plan_records += 1 if isinstance(audit.get("plan_record"), dict) else 0
            if (audit.get("plan_record") or {}).get("detected"):
                plan_detected += 1
            selection_records += len(audit.get("selection_records") or [])
            if int(audit.get("reasoning_messages", 0)):
                reasoning_records += 1
    total_calls = max(1, sum(tools.values()))
    report = {
        "pools": dict(sorted(pools.items())),
        "outcomes": dict(sorted(outcomes.items())),
        "tool_counts": dict(sorted(tools.items())),
        "tool_share": {k: round(v / total_calls, 4)
                       for k, v in sorted(tools.items())},
        "repo_counts": dict(sorted(repos.items())),
        "records_without_tool_calls": no_tool,
        "plan_records": plan_records,
        "plan_detected": plan_detected,
        "selection_records": selection_records,
        "reasoning_records": reasoning_records,
        "truncated_tool_results": truncated,
        "failed_tool_results": failed,
        "worked_tool_results": worked,
        "note": "Balance is reported, not fixed. Training mix is the fine-tuner's job.",
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
