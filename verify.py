#!/usr/bin/env python3
"""Check the shipped trajectory artifacts offline.

Recomputes the recorded sha256 values and checks the record structure. It
does not re-run the sandbox.

Usage:
    python3 verify.py
    python3 verify.py --quiet
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path: Path) -> list:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def find_episodes(root: Path) -> list:
    episodes = root / "episodes"
    if episodes.is_dir():
        dirs = sorted(
            d for d in episodes.iterdir()
            if d.is_dir() and (d / f"{d.name}.episode.jsonl").exists()
        )
        if dirs:
            return dirs
    found = []
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        inner = d / "episodes" / d.name
        if (inner / f"{d.name}.episode.jsonl").exists():
            found.append(inner)
    return found


def check_episode(ep: Path) -> list:
    problems = []
    fin_path = ep / "finalization.json"
    if not fin_path.exists():
        return ["missing finalization.json"]
    try:
        fin = json.loads(fin_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"unreadable finalization.json: {exc}"]

    episode_path = ep / f"{ep.name}.episode.jsonl"
    sample_path = ep / f"{ep.name}.sample.jsonl"
    if not episode_path.exists():
        problems.append("missing episode.jsonl")
    if not sample_path.exists():
        problems.append("missing sample.jsonl")
    if problems:
        return problems

    if sha256(episode_path) != fin.get("raw_sha256"):
        problems.append("episode sha256 mismatch")
    if sha256(sample_path) != fin.get("sample_sha256"):
        problems.append("sample sha256 mismatch")
    if fin.get("export_committed") is not True:
        problems.append("export_committed is not true")

    events = read_jsonl(episode_path)
    if not events:
        problems.append("empty episode.jsonl")
    else:
        if events[0].get("type") != "episode_header":
            problems.append("missing episode_header")
        if events[-1].get("type") != "episode_footer":
            problems.append("missing episode_footer")
        calls = sum(1 for event in events if event.get("type") == "tool_call")
        seg = events[-1].get("segmentation") or {}
        counts = seg.get("tool_calls")
        if not isinstance(counts, list):
            problems.append("footer segmentation missing tool_calls")
        elif sum(counts) != calls:
            problems.append(f"tool calls {calls} != footer {sum(counts)}")

    sample = read_jsonl(sample_path)
    if not sample:
        problems.append("empty sample.jsonl")
    else:
        row = sample[0]
        if not row.get("messages"):
            problems.append("sample messages empty")
        provider = row.get("provenance") or {}
        for key in ("repo_name", "base_commit", "target_commit",
                    "license_spdx", "task_fingerprint"):
            if not provider.get(key):
                problems.append(f"provenance missing {key}")
        mac = provider.get("task_mac_valid")
        if not isinstance(mac, bool):
            problems.append("task MAC verdict missing")
        elif mac is False:
            problems.append("task MAC invalid")
        if (row.get("verification") or {}).get("passed") is False:
            problems.append("verification.passed is false")
    return problems


def check_splits(root: Path, catalog_rows: list) -> list:
    """Every tier file must agree with the catalog and with itself."""
    problems = []
    by_id = {row.get("task_id"): row for row in catalog_rows}
    seen: dict[str, str] = {}
    split_dir = root / "splits"
    files = sorted(split_dir.glob("*.json")) if split_dir.is_dir() else []
    if not files:
        return ["no split files"]
    for path in files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            problems.append(f"{path.name}: unreadable ({exc})")
            continue
        tier = doc.get("tier")
        if tier != path.stem:
            problems.append(f"{path.name}: tier {tier!r} != file name")
        rows = doc.get("episodes") or []
        if doc.get("count") != len(rows):
            problems.append(f"{path.name}: count does not match rows")
        if doc.get("messages") != sum(row.get("messages") or 0 for row in rows):
            problems.append(f"{path.name}: messages do not match rows")
        if doc.get("tool_calls") != sum(row.get("tool_calls") or 0 for row in rows):
            problems.append(f"{path.name}: tool_calls do not match rows")
        for row in rows:
            task_id = row.get("task_id")
            if task_id in seen:
                problems.append(f"{task_id}: in {seen[task_id]} and {tier}")
            seen[task_id] = tier
            if row != by_id.get(task_id):
                problems.append(f"{task_id}: row differs from catalog")
    if set(seen) != set(by_id):
        problems.append("split membership differs from catalog")
    return problems


def main() -> int:
    quiet = "--quiet" in sys.argv
    dirs = find_episodes(ROOT)
    if not dirs:
        print("episodes not found")
        return 1
    failures = 0
    episode_failures = 0
    rows: list = []
    catalog_path = ROOT / "catalog.json"
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        rows = catalog.get("episodes") or []
        if len(rows) != len(dirs):
            print("FAIL catalog episode count mismatch")
            failures += 1
        for row in rows:
            target = ROOT / str(row.get("path"))
            if not target.is_file() or sha256(target) != row.get("sha256"):
                print(f"FAIL catalog checksum: {row.get('task_id')}")
                failures += 1
    except Exception as exc:
        print(f"FAIL catalog unreadable: {exc}")
        failures += 1

    for problem in check_splits(ROOT, rows):
        print(f"FAIL split: {problem}")
        failures += 1

    for ep in dirs:
        problems = check_episode(ep)
        if problems:
            failures += 1
            episode_failures += 1
            print(f"FAIL {ep.name}")
            for item in problems:
                print(f"     - {item}")
        elif not quiet:
            print(f"ok   {ep.name}")
    print(f"\n{len(dirs) - episode_failures}/{len(dirs)} episodes verified")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
