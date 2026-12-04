#!/usr/bin/env python3
"""Separate tooling output from source changes in a sample's artifacts.

A few sessions ended with the agent writing a pytest log and calling it a day.
The log is a real artifact of the session, but it is not a source change, and
``produced_diff_artifacts`` is read by consumers as "files this session changed
in the repository". Listing ``pytest_full.log`` there overstates the work and
makes a diff score look better than the change was.

This script moves those entries to ``metadata.tooling_artifacts``, which says
what they are. Nothing is deleted and no score is recomputed.

    python3 scripts/classify_artifacts.py --check
    python3 scripts/classify_artifacts.py --apply
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehash  # noqa: E402 - sibling module

ROOT = Path(__file__).resolve().parent.parent
TOOLING = re.compile(r"(\.log$|\.pytest_cache|cache$|\.tmp$)")
FIELD = re.compile(r'("produced_diff_artifacts"\s*:\s*)\[[^\]]*\]')


def plan() -> list[dict]:
    out = []
    for path in sorted((ROOT / "episodes").glob("*/*.sample.jsonl")):
        row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        artifacts = row.get("metadata", {}).get("produced_diff_artifacts") or []
        tooling = [a for a in artifacts if TOOLING.search(str(a))]
        if tooling:
            out.append({"path": path, "task_id": path.parent.name,
                        "move": tooling, "keep": [a for a in artifacts
                                                  if a not in tooling]})
    return out


def edit(path: Path, move: list[str], keep: list[str]) -> None:
    """Rewrite the artifact fields only, leaving every other byte alone."""
    text = path.read_text(encoding="utf-8")
    row = json.loads(text.splitlines()[0])
    existing = row["metadata"].get("tooling_artifacts") or []
    merged = json.dumps(sorted(set(existing) | set(move)))
    if not FIELD.search(text):
        raise SystemExit(f"cannot locate produced_diff_artifacts in {path}")
    if '"tooling_artifacts"' in text:
        text = re.sub(r'("tooling_artifacts"\s*:\s*)\[[^\]]*\]',
                      lambda m: m.group(1) + merged, text, count=1)
    else:
        text = FIELD.sub(lambda m: m.group(1) + "[]" + f', "tooling_artifacts": {merged}',
                         text, count=1)
    path.write_text(text, encoding="utf-8")


def apply() -> int:
    rows = plan()
    for item in rows:
        edit(item["path"], item["move"], item["keep"])
    notes = rehash.refresh([item["path"] for item in rows])
    for item in rows:
        print(f"  {item['task_id']}: moved {item['move']} to tooling_artifacts")
    for note in notes:
        print(f"  {note}")
    print(f"classified {len(rows)} sample(s)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify tooling artifacts")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    rows = plan()
    if args.check:
        for item in rows:
            print(f"FAIL {item['task_id']}: {item['move']} listed as a source change")
        return 1 if rows else 0
    return apply()


if __name__ == "__main__":
    raise SystemExit(main())
