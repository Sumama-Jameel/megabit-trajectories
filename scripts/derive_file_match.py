#!/usr/bin/env python3
"""Write the missing file match reports from evidence already in the corpus.

Six episodes ship without ``evidence/file_match_report.json``: the four v2 click
rows and the two SFT rows. They are not missing information. Each of those
episodes records the produced file list, the target file list and the score in
``evidence/manifest.json`` under ``diff_score``, so the report can be built from
recorded facts instead of guessed ones.

A derived report says so. It carries ``derived: true`` and
``derived_from``, so nobody mistakes it for a report produced at export time.

    python3 scripts/derive_file_match.py --check
    python3 scripts/derive_file_match.py --apply
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def is_test(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return (path.startswith("tests/") or "/tests/" in path
            or name.startswith("test_") or name == "conftest.py")


def build_report(manifest: dict) -> dict | None:
    diff = manifest.get("diff_score") or {}
    files = diff.get("files") or {}
    produced = list(files.get("produced") or [])
    target = list(files.get("target") or [])
    if not produced and not target:
        return None
    matched = [p for p in target if p in produced]
    missing = [p for p in target if p not in produced]
    extra = [p for p in produced if p not in target]
    classification = {p: ("test" if is_test(p) else "source") for p in target}
    missing_source = [p for p in missing if classification[p] == "source"]
    missing_tests = [p for p in missing if classification[p] == "test"]
    return {
        "kind": "megabit.file_match_report",
        "derived": True,
        "derived_from": "evidence/manifest.json#diff_score.files",
        "derived_by": "scripts/derive_file_match.py",
        "score": diff.get("score"),
        "components": diff.get("components"),
        "classification": classification,
        "matched": matched,
        "missing": missing,
        "extra": extra,
        "missing_classification": {p: classification[p] for p in missing},
        "extra_classification": {p: ("test" if is_test(p) else "source")
                                 for p in extra},
        "missing_source": missing_source,
        "missing_tests": missing_tests,
        "extra_tests": [p for p in extra if is_test(p)],
        "source_files_matched": [p for p in matched
                                 if classification[p] == "source"],
        # Source coverage means the agent touched the source files the human
        # touched. A missing test file is not a coverage failure.
        "source_coverage": bool(files.get("target_source")) and not missing_source,
        "status": "clean" if not missing and not extra else "review",
        "source_change": diff.get("source_change"),
        "test_only_target": diff.get("test_only_target"),
        "license_only": diff.get("license_only"),
    }


def plan() -> list[tuple[Path, dict]]:
    out = []
    for ep in sorted((ROOT / "episodes").iterdir()):
        if not ep.is_dir():
            continue
        report = ep / "evidence" / "file_match_report.json"
        manifest_path = ep / "evidence" / "manifest.json"
        if report.exists() or not manifest_path.exists():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        doc = build_report(manifest)
        if doc is not None:
            out.append((report, doc))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Derive file match reports")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    rows = plan()
    if args.check:
        for path, _ in rows:
            print(f"FAIL {path.parent.parent.name}: file_match_report.json missing")
        return 1 if rows else 0
    for path, doc in rows:
        path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
        print(f"  derived {path.relative_to(ROOT)}")
    print(f"derived {len(rows)} report(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
