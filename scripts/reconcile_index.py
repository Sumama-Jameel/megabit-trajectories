#!/usr/bin/env python3
"""Make episodes/index.json agree with the episodes it describes.

Two records describe the same session: the sample's ``provenance`` and
``metadata`` blocks, and the row in ``episodes/index.json``. Consumers read the
index, so a disagreement is a bug even when the sample is right. This script
picks one owner per field, copies it across, and writes a report of every value
it changed.

Ownership:

    sample provenance.repo_name, repo_url    owner, with one repair rule
    sample metadata tests_passed, attempts,  owner
      composite_similarity, terminal_state, split
    index rows                              copy, may not invent a value

The repair rule: a repository directory named ``<repo>-<12 hex>`` is a local
cache of ``<repo>``. The suffix is a cache key, not part of the identity, so the
repo name becomes ``<repo>`` and the URL is taken from another episode that
already names that repository. If no episode names it, the row is left alone
and the validator keeps failing: guessing a URL would be worse than admitting
we do not know it.

Usage:

    python3 scripts/reconcile_index.py --check
    python3 scripts/reconcile_index.py --apply

Exit codes: 0 consistent or repaired, 1 disagreements in check mode, 2 cannot run.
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
INDEX_PATH = ROOT / "episodes" / "index.json"
REPORT_PATH = ROOT / "reports" / "reconcile.json"
CACHE_SUFFIX = re.compile(r"^(?P<base>.+)-[0-9a-f]{8,}$")
GITHUB = re.compile(r"^https://github\.com/(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$")


def load_index() -> list[dict]:
    return json.loads(INDEX_PATH.read_text(encoding="utf-8"))


def load_sample(task_id: str) -> dict:
    path = ROOT / "episodes" / task_id / f"{task_id}.sample.jsonl"
    return json.loads(path.read_text(encoding="utf-8").splitlines()[0])


def canonical_repos(samples: dict[str, dict]) -> dict[str, str]:
    """repo_name -> canonical github url, learned from the corpus itself."""
    out: dict[str, str] = {}
    for sample in samples.values():
        prov = sample.get("provenance") or {}
        name, url = prov.get("repo_name"), str(prov.get("repo_url") or "")
        if name and GITHUB.match(url) and name not in out:
            out[name] = url
    return out


def repair_identity(sample: dict, repos: dict[str, str]) -> dict | None:
    prov = sample["provenance"]
    url = str(prov.get("repo_url") or "")
    name = str(prov.get("repo_name") or "")
    if GITHUB.match(url) and url.rstrip("/").rsplit("/", 1)[-1] in (name, name + ".git"):
        return None
    match = CACHE_SUFFIX.match(name)
    if not match:
        return None
    base = match.group("base")
    if base not in repos:
        return None
    return {"repo_name": {"from": name, "to": base},
            "repo_url": {"from": url, "to": repos[base]}}


def set_string_field(text: str, key: str, value: str) -> str:
    """Replace a JSON string value without reformatting the file."""
    pattern = re.compile(r'("%s"\s*:\s*)"(?:[^"\\]|\\.)*"' % re.escape(key))
    return pattern.sub(lambda m: m.group(1) + json.dumps(value), text, count=1)


def desired_index_row(row: dict, sample: dict, repos: dict[str, str]) -> tuple[dict, list[dict]]:
    meta = sample["metadata"]
    prov = sample["provenance"]
    out = dict(row)
    changes = []
    identity = repair_identity(sample, repos)
    targets = {
        "repo_name": prov["repo_name"],
        "repo_url": prov["repo_url"],
        "tests_passed": meta["tests_passed"],
        "attempts": meta["attempts"],
        "terminal_state": meta["terminal_state"],
        "split": meta["split"],
        "composite": meta["composite_similarity"],
        "similarity": meta["composite_similarity"],
        "line_similarity": (sample.get("verification") or {}).get(
            "line_similarity", row.get("line_similarity")),
    }
    if identity:
        targets["repo_name"] = identity["repo_name"]["to"]
        targets["repo_url"] = identity["repo_url"]["to"]
    for key, value in targets.items():
        if key in out and out[key] != value:
            changes.append({"field": key, "from": out[key], "to": value})
            out[key] = value
    return out, changes


def plan() -> tuple[list[dict], list[dict], list[str]]:
    rows = load_index()
    samples = {row["task_id"]: load_sample(row["task_id"]) for row in rows}
    repos = canonical_repos(samples)
    new_rows = []
    report = []
    sample_edits: dict[str, dict] = {}
    for row in rows:
        tid = row["task_id"]
        sample = samples[tid]
        identity = repair_identity(sample, repos)
        if identity:
            sample_edits[tid] = identity
            sample["provenance"].update({key: value["to"]
                                         for key, value in identity.items()})
        new_row, changes = desired_index_row(row, sample, repos)
        new_rows.append(new_row)
        if changes:
            report.append({"task_id": tid, "changes": changes})
    return new_rows, report, sample_edits


def apply() -> int:
    new_rows, report, sample_edits = plan()
    changed_samples = []
    for tid, edits in sample_edits.items():
        path = ROOT / "episodes" / tid / f"{tid}.sample.jsonl"
        text = path.read_text(encoding="utf-8")
        for key, value in edits.items():
            text = set_string_field(text, key, value["to"])
        path.write_text(text, encoding="utf-8")
        changed_samples.append(path)
    notes = rehash.refresh(changed_samples)
    INDEX_PATH.write_text(json.dumps(new_rows, indent=1) + "\n", encoding="utf-8")
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps({
        "kind": "megabit.reconcile.report",
        "generated_by": "scripts/reconcile_index.py --apply",
        "rows_changed": len(report),
        "repo_identity_repairs": len(sample_edits),
        "changes": report,
    }, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"index reconciled: {len(report)} row(s) changed, "
          f"{len(sample_edits)} repo identity repair(s)")
    for note in notes:
        print(f"  {note}")
    return 0


def check() -> list[str]:
    new_rows, report, sample_edits = plan()
    problems = [f"{row['task_id']}: {row['changes']}" for row in report]
    for tid in sample_edits:
        problems.append(f"{tid}: repo identity still carries a cache suffix")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile index and samples")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.check:
        problems = check()
        for problem in problems:
            print(f"FAIL {problem}")
        if problems:
            return 1
        print("index and samples agree")
        return 0
    return apply()


if __name__ == "__main__":
    raise SystemExit(main())
