#!/usr/bin/env python3
"""Find or remove home paths and secrets in public corpus files.

Default is a read-only check.  ``--write`` updates text public files only.
Private raw evidence is never scanned or changed by this tool.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from dataset_policy import (  # noqa: E402
    load_policy,
    public_files,
    scan_text,
    scrub_text,
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    ap.add_argument("--policy", default=None)
    ap.add_argument("--check", action="store_true",
                    help="read-only check (default)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    policy = load_policy(args.policy)
    findings = []
    changed = 0
    for path in public_files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        hits = scan_text(text, policy)
        if not hits:
            continue
        findings.append({
            "file": str(path.relative_to(root)),
            "host_paths": sum(1 for h in hits if h.startswith("host_path:")),
            "secrets": sum(1 for h in hits if h.startswith("secret:")),
        })
        if args.write:
            cleaned, _ = scrub_text(text, policy)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(cleaned, encoding="utf-8")
            os.replace(tmp, path)
            changed += 1
    report = {"files_with_findings": len(findings), "findings": findings,
              "files_changed": changed}
    if args.quiet:
        print(json.dumps(report, sort_keys=True))
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
    if findings and not args.write:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
