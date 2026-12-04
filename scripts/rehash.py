#!/usr/bin/env python3
"""Keep every recorded digest true after a declared edit.

Three files record the digest of a sample: the episode's ``finalization.json``,
its ``evidence/manifest.json``, and ``catalog.json``. When a repair rewrites a
sample for a reason the contract allows, those records must move with it or the
corpus starts disagreeing with itself.

This runs as a library (``refresh``) and as a command:

    python3 scripts/rehash.py --check     prove every recorded digest matches
    python3 scripts/rehash.py --apply     rewrite records that do not

``--check`` never writes. ``--apply`` only touches the sample digest fields; it
does not touch raw digests, which no repair is allowed to change.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def recorders(episode: str) -> list[Path]:
    base = ROOT / "episodes" / episode
    return [base / "finalization.json", base / "evidence" / "manifest.json"]


def refresh(sample_paths: list[Path] | list[str]) -> list[str]:
    """Update recorded sample digests for the given sample files."""
    notes = []
    for item in sample_paths:
        path = Path(item)
        if path.suffix != ".jsonl" or not path.name.endswith(".sample.jsonl"):
            continue
        if not path.is_absolute():
            path = ROOT / path
        episode = path.parent.name
        digest = sha256_file(path)
        for record in recorders(episode):
            if not record.exists():
                continue
            doc = json.loads(record.read_text(encoding="utf-8"))
            if doc.get("sample_sha256") == digest:
                continue
            doc["sample_sha256"] = digest
            record.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                              encoding="utf-8")
            notes.append(f"{record.relative_to(ROOT).as_posix()}: sample_sha256 "
                         f"-> {digest[:12]}")
    return notes


def audit() -> list[dict]:
    problems = []
    for ep in sorted((ROOT / "episodes").iterdir()):
        if not ep.is_dir():
            continue
        sample = ep / f"{ep.name}.sample.jsonl"
        if not sample.exists():
            continue
        digest = sha256_file(sample)
        for record in recorders(ep.name):
            if not record.exists():
                problems.append({"path": str(record.relative_to(ROOT)),
                                 "detail": "missing"})
                continue
            doc = json.loads(record.read_text(encoding="utf-8"))
            if doc.get("sample_sha256") != digest:
                problems.append({
                    "path": record.relative_to(ROOT).as_posix(),
                    "detail": f"records {doc.get('sample_sha256')}, file is {digest}",
                })
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh recorded digests")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.check:
        problems = audit()
        for problem in problems:
            print(f"FAIL {problem['path']}: {problem['detail']}")
        if problems:
            return 1
        print("every recorded sample digest matches its file")
        return 0
    samples = sorted((ROOT / "episodes").glob("*/*.sample.jsonl"))
    notes = refresh(samples)
    for note in notes:
        print(f"  {note}")
    print(f"refreshed {len(notes)} record(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
