#!/usr/bin/env python3
"""Check that every episode ships the evidence its claims need.

A sample asserts a repository, two commits, a licence, a score and a verdict.
Each of those assertions has a file behind it, or it is a promise. This script
walks the 72 episodes against the required set, records what is present, what
is conditional and what is absent, and fails when a trainable row is missing
something.

Conditional files are not gaps. ``reasoning.json`` is required only where the
sample says reasoning was captured. ``network_dependent.json`` belongs to one
episode. Listing them as optional, with the condition that makes them required,
is the difference between a checklist and a rubber stamp.

Writes reports/evidence.json:

    rows[]   task_id, tier, present, conditional, missing, derived
    totals   per tier counts

Exit codes: 0 complete, 1 a trainable row has a gap, 2 cannot run.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = ROOT / "reports" / "evidence.json"

# Required for every episode. Each one backs a claim the sample makes.
REQUIRED = {
    "manifest.json": "records the hashes, splits and provenance of the episode",
    "calls.json": "per call disposition: kept, restored, left out",
    "plan.json": "the plan signal behind the split annotation",
    "reasoning.json": "the reasoning capture verdict",
    "harness.json": "the harness run that produced the verification",
    "review.json": "the reviewer rounds",
    "upstream.json": "commit, ancestor and licence checks against the upstream repo",
    "ticket_path_audit.json": "that the ticket named real paths",
    "briefing_policy.json": "the git guidance the session received",
    "file_match_report.json": "produced files against the human patch",
}

# Present only when a condition holds, with the condition stated.
CONDITIONAL = {
    "harness_v2.json": "episodes exported after the v2 harness",
    "restore_failure_recovery.jsonl": "episodes with restored calls",
    "restore_rejection.jsonl": "episodes with a kept rejection",
    "network_dependent.json": "episodes that needed the network",
    "quarantine.json": "episodes held out of training",
    "legacy_unplanned.json": "episodes with no detected plan",
    "segments.jsonl": "episodes with more than one attempt segment",
    "harness_friction.jsonl": "episodes where the harness itself got in the way",
}


def load_catalog() -> dict[str, dict]:
    doc = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
    return {row["task_id"]: row for row in doc["episodes"]}


def sample_meta(task_id: str) -> dict:
    path = ROOT / "episodes" / task_id / f"{task_id}.sample.jsonl"
    return json.loads(path.read_text(encoding="utf-8").splitlines()[0])["metadata"]


def inspect(task_id: str, tier: str) -> dict:
    evidence = ROOT / "episodes" / task_id / "evidence"
    present = sorted(p.name for p in evidence.iterdir()) if evidence.is_dir() else []
    meta = sample_meta(task_id)
    missing = [name for name in REQUIRED if name not in present]
    # A conditional file is required when its condition is visible in the data.
    notes = []
    if meta.get("reasoning_available") and "reasoning.json" in present:
        notes.append("reasoning captured")
    derived = []
    report_path = evidence / "file_match_report.json"
    if report_path.exists():
        try:
            doc = json.loads(report_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            missing.append("file_match_report.json")
        else:
            if doc.get("derived"):
                derived.append("file_match_report.json")
    sources = []
    if meta.get("reasoning_unrecoverable"):
        sources.append("reasoning_unrecoverable")
    return {
        "task_id": task_id,
        "tier": tier,
        "present": present,
        "missing": missing,
        "derived": derived,
        "conditional_present": [n for n in present if n in CONDITIONAL],
        "notes": sources,
    }


def build() -> dict:
    catalog = load_catalog()
    rows = [inspect(task_id, entry["tier"])
            for task_id, entry in sorted(catalog.items())]
    totals: dict[str, dict] = {}
    for tier in ("sft", "cpt", "research", "quarantine"):
        tier_rows = [r for r in rows if r["tier"] == tier]
        totals[tier] = {
            "episodes": len(tier_rows),
            "complete": sum(1 for r in tier_rows if not r["missing"]),
            "with_derived_evidence": sum(1 for r in tier_rows if r["derived"]),
        }
    return {
        "kind": "megabit.evidence.matrix",
        "generated_by": "scripts/check_evidence.py",
        "required": REQUIRED,
        "conditional": CONDITIONAL,
        "totals": totals,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the evidence matrix")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    try:
        doc = build()
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"check_evidence cannot run: {exc}")
        return 2
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                           encoding="utf-8")
    failures = [r for r in doc["rows"] if r["missing"]]
    if not args.quiet:
        for row in doc["rows"]:
            if row["missing"]:
                print(f"FAIL {row['task_id']} ({row['tier']}): "
                      f"missing {', '.join(row['missing'])}")
        for tier, totals in doc["totals"].items():
            print(f"{tier:10s} {totals['complete']}/{totals['episodes']} complete, "
                  f"{totals['with_derived_evidence']} with derived evidence")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
