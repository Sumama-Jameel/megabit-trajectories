#!/usr/bin/env python3
"""Materialise the tiers a trainer actually consumes.

``training_manifest.json`` used to be a flat list of 72 files. A trainer pointed
at it trained on 66 rows that are not SFT material and had no way to know. This
script replaces that with four explicit files, one row per episode, and a rule
id on each row so a reviewer can see why it landed where it did.

Reads:

    schema/split.rules.json        the decision table, data not code
    episodes/index.json            historical annotation (split, status)
    episodes/*/evidence/briefing_policy.json   git guidance
    episodes/*/*.sample.jsonl      counts and digest

Writes (single writer, all of them):

    catalog.json                   all 72 rows, audit view, not a training input
    splits/cpt.json                continued pretraining material
    splits/sft.json                supervised fine-tuning material
    splits/research.json           study material, not training material
    splits/quarantine.json         held out, with the reason

``--check`` renders in memory and fails if any file on disk differs, so a hand
edit cannot survive a gate.

Usage:

    python3 scripts/build_splits.py
    python3 scripts/build_splits.py --check

Exit codes: 0 written or clean, 1 drift or unclassified row, 2 cannot run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIERS = ["cpt", "sft", "research", "quarantine"]

TIER_TEXT = {
    "cpt": (
        "Continued pretraining. Full verified trajectories with real tool calls, "
        "real failures and real recoveries. Use these for domain adaptation on "
        "agent transcripts, not for teaching the answer format."
    ),
    "sft": (
        "Supervised fine-tuning. The only tier that teaches the shape of a good "
        "session. Every row is verified, planned and labelled with its git "
        "guidance policy."
    ),
    "research": (
        "Study material. Rows that are interesting to analyse and misleading to "
        "train on, because the session did not end in a shippable change."
    ),
    "quarantine": (
        "Held out. Archived sessions, network dependent sessions and test only "
        "sessions. Kept for provenance, never handed to a trainer."
    ),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def matches(rule: dict, facts: dict) -> bool:
    for key, want in rule["when"].items():
        if facts.get(key) != want:
            return False
    return True


def decide(rules: list[dict], facts: dict) -> tuple[dict | None, dict]:
    for rule in rules:
        if matches(rule, facts):
            return rule, rule.get("flags") or {}
    return None, {}


def build() -> tuple[dict[str, dict], list[str]]:
    rules_doc = load(ROOT / "schema" / "split.rules.json")
    rules = rules_doc["rules"]
    index = load(ROOT / "episodes" / "index.json")
    if isinstance(index, dict):
        index = index.get("episodes") or []
    by_id = {row["task_id"]: row for row in index}

    errors: list[str] = []
    tiers: dict[str, list[dict]] = {tier: [] for tier in TIERS}
    catalog: list[dict] = []

    for ep_dir in sorted((ROOT / "episodes").iterdir()):
        if not ep_dir.is_dir():
            continue
        episode = ep_dir.name
        sample = ep_dir / f"{episode}.sample.jsonl"
        if not sample.exists():
            errors.append(f"{episode}: no sample.jsonl")
            continue
        row = by_id.get(episode)
        if row is None:
            errors.append(f"{episode}: not in episodes/index.json")
            continue
        policy_path = ep_dir / "evidence" / "briefing_policy.json"
        policy = load(policy_path) if policy_path.exists() else {}
        facts = {
            "status": row.get("status"),
            "split": row.get("split"),
            "terminal_state": row.get("terminal_state"),
            "tests_passed": row.get("tests_passed"),
            "git_guidance": policy.get("git_guidance"),
        }
        rule, flags = decide(rules, facts)
        if rule is None:
            errors.append(f"{episode}: no rule matched, would be unclassified")
            rule = {"id": "R8", "tier": "quarantine"}
            flags = {"unclassified": True}
        sample_row = json.loads(sample.read_text(encoding="utf-8").splitlines()[0])
        messages = sample_row.get("messages") or []
        entry = {
            "task_id": episode,
            "path": sample.relative_to(ROOT).as_posix(),
            "sha256": sha256_file(sample),
            "bytes": sample.stat().st_size,
            "messages": len(messages),
            "tool_calls": sum(len(m.get("tool_calls") or []) for m in messages),
            "tier": rule["tier"],
            "rule": rule["id"],
        }
        if flags:
            entry["flags"] = flags
        tiers[rule["tier"]].append(entry)
        catalog.append(dict(entry))

    docs: dict[str, dict] = {}
    for tier in TIERS:
        rows = sorted(tiers[tier], key=lambda r: r["task_id"])
        docs[f"splits/{tier}.json"] = {
            "kind": "megabit.dataset.split",
            "schema": 1,
            "tier": tier,
            "generated_by": "scripts/build_splits.py",
            "rules": "schema/split.rules.json",
            "purpose": TIER_TEXT[tier],
            "count": len(rows),
            "tool_calls": sum(r["tool_calls"] for r in rows),
            "messages": sum(r["messages"] for r in rows),
            "episodes": rows,
        }
    docs["catalog.json"] = {
        "kind": "megabit.dataset.catalog",
        "schema": 1,
        "generated_by": "scripts/build_splits.py",
        "note": (
            "All 72 episodes with the tier each one belongs to. This is an audit "
            "view, not a training input. Train from splits/sft.json and "
            "splits/cpt.json, which are the only files that state eligibility."
        ),
        "count": len(catalog),
        "tiers": {tier: len(tiers[tier]) for tier in TIERS},
        "episodes": sorted(catalog, key=lambda r: r["task_id"]),
    }
    docs["splits/README.md"] = None  # rendered below
    return docs, errors


def render_readme(docs: dict[str, dict]) -> str:
    lines = [
        "# Splits",
        "",
        "Generated by `scripts/build_splits.py` from `schema/split.rules.json`.",
        "Do not edit by hand: `make audit` fails when this file and the JSON",
        "disagree.",
        "",
        "Every episode is in exactly one tier. A row carries the rule id that put",
        "it there, so a decision can be reviewed without reading code.",
        "",
        "| Tier | Episodes | Tool calls | Use |",
        "|---|---|---|---|",
    ]
    for tier in TIERS:
        doc = docs[f"splits/{tier}.json"]
        lines.append(f"| `{tier}` | {doc['count']} | {doc['tool_calls']} | {TIER_TEXT[tier]} |")
    lines += ["", "## What each file is", ""]
    for tier in TIERS:
        doc = docs[f"splits/{tier}.json"]
        lines.append(f"### `{tier}.json`")
        lines.append("")
        lines.append(TIER_TEXT[tier])
        lines.append("")
        rules_used = sorted({row["rule"] for row in doc["episodes"]})
        lines.append(f"Rules applied: {', '.join(rules_used) if rules_used else 'none'}.")
        flagged = [row for row in doc["episodes"] if row.get("flags")]
        if flagged:
            lines.append("")
            lines.append("Labelled rows:")
            lines.append("")
            for row in flagged:
                label = json.dumps(row["flags"], sort_keys=True)
                lines.append(f"- `{row['task_id']}` {label}")
        lines.append("")
    lines += [
        "## Loading",
        "",
        "Each row names a sample file and its sha256. Verify the digest before",
        "training so a partial download cannot silently train on broken data:",
        "",
        "```python",
        "import hashlib, json, pathlib",
        "plan = json.load(open('splits/sft.json'))",
        "for row in plan['episodes']:",
        "    path = pathlib.Path(row['path'])",
        "    assert hashlib.sha256(path.read_bytes()).hexdigest() == row['sha256']",
        "    record = json.loads(path.read_text())",
        "```",
        "",
        "`catalog.json` lists all 72 episodes for audit. It is not a training",
        "input, and using it as one is the mistake this file exists to prevent.",
        "",
    ]
    return "\n".join(lines)


def write(docs: dict[str, dict]) -> None:
    for rel, doc in docs.items():
        path = ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if doc is None:
            path.write_text(render_readme(docs), encoding="utf-8")
        else:
            path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                            encoding="utf-8")


def check(docs: dict[str, dict]) -> list[str]:
    problems = []
    for rel, doc in docs.items():
        path = ROOT / rel
        expected = render_readme(docs) if doc is None else json.dumps(doc, indent=1, sort_keys=True) + "\n"
        if not path.exists():
            problems.append(f"{rel}: missing")
        elif path.read_text(encoding="utf-8") != expected:
            problems.append(f"{rel}: on disk differs from a fresh render")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the tier files")
    parser.add_argument("--check", action="store_true", help="fail on drift")
    args = parser.parse_args()
    try:
        docs, errors = build()
    except FileNotFoundError as exc:
        print(f"build_splits cannot run: {exc}")
        return 2
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    if args.check:
        problems = check(docs)
        for problem in problems:
            print(f"FAIL {problem}")
        if problems:
            return 1
        total = docs["catalog.json"]["count"]
        print(f"splits current: {total} episodes, "
              + ", ".join(f"{tier} {docs[f'splits/{tier}.json']['count']}" for tier in TIERS))
        return 0
    write(docs)
    print(f"wrote catalog.json and {len(TIERS)} split files: "
          + ", ".join(f"{tier} {docs[f'splits/{tier}.json']['count']}" for tier in TIERS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
