#!/usr/bin/env python3
"""Keep every recorded digest true after a declared edit.

Three files record the digest of a sample: the episode's ``finalization.json``,
its ``evidence/manifest.json``, and ``catalog.json``. When a repair rewrites a
sample for a reason the contract allows, those records must move with it or the
corpus starts disagreeing with itself.

This runs as a library (``refresh``) and as a command:

    python3 scripts/rehash.py --check     prove every recorded digest matches
    python3 scripts/rehash.py --apply     rewrite records that do not

``--check`` also proves that redaction_map.json records the current bytes for
every sample it names. ``--apply`` touches sample digest fields and the
matching ``after_sha256``; it never touches raw digests and refuses a sample
whose byte length changed, because redaction offsets would move.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP_PATH = ROOT / "redaction_map.json"
CATALOG_PATH = ROOT / "catalog.json"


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
    """Update every recorded digest that covers a repaired sample.

    A byte-length change is refused: redaction_map.json records byte offsets,
    and a silent shift would make those offsets point at the wrong text.
    Regenerate catalog.json first when a repair really changes the size.
    """
    notes = []
    rel_map = {}
    if MAP_PATH.exists():
        rel_map = json.loads(MAP_PATH.read_text(encoding="utf-8")).get("files") or {}
    catalog = {}
    if CATALOG_PATH.exists():
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    for item in sample_paths:
        path = Path(item)
        if path.suffix != ".jsonl" or not path.name.endswith(".sample.jsonl"):
            continue
        if not path.is_absolute():
            path = ROOT / path
        episode = path.parent.name
        rel = path.relative_to(ROOT).as_posix()
        size = path.stat().st_size
        for row in catalog.get("episodes") or []:
            if row.get("path") == rel and row.get("bytes") != size:
                raise ValueError(f"{rel}: byte length changed from "
                                 f"{row.get('bytes')} to {size}; "
                                 "regenerate catalog.json before rehash")
        digest = sha256_file(path)
        old_digest = None
        for record in recorders(episode):
            if not record.exists():
                continue
            doc = json.loads(record.read_text(encoding="utf-8"))
            if doc.get("sample_sha256") == digest:
                continue
            old_digest = old_digest or doc.get("sample_sha256")
            doc["sample_sha256"] = digest
            record.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                              encoding="utf-8")
            notes.append(f"{record.relative_to(ROOT).as_posix()}: sample_sha256 "
                         f"-> {digest[:12]}")
        entry = rel_map.get(rel)
        if old_digest and entry and entry.get("after_sha256") == old_digest:
            entry["after_sha256"] = digest
            notes.append(f"redaction_map.json: {rel} after_sha256 -> {digest[:12]}")
    if any(note.startswith("redaction_map.json") for note in notes) and MAP_PATH.exists():
        doc = json.loads(MAP_PATH.read_text(encoding="utf-8"))
        doc["files"] = rel_map
        MAP_PATH.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                            encoding="utf-8")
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
    if MAP_PATH.exists():
        rel_map = json.loads(MAP_PATH.read_text(encoding="utf-8")).get("files") or {}
        for rel, entry in sorted(rel_map.items()):
            if not rel.endswith(".sample.jsonl"):
                continue
            target = ROOT / rel
            if not target.is_file():
                problems.append({"path": rel, "detail": "redaction map names a missing sample"})
                continue
            if entry.get("after_sha256") != sha256_file(target):
                problems.append({
                    "path": "redaction_map.json",
                    "detail": f"{rel} after_sha256 does not match the file",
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
