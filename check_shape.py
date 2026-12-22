#!/usr/bin/env python3
"""Check the message and audit shape of every schema-2 record.

Reads only record files (including the private quarantine records when
present). It does not need raw logs.

Usage:
    python3 check_shape.py
    python3 check_shape.py --quiet
    python3 check_shape.py --corpus ../some-corpus --episode 012ad533e237baaf
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
from record_contract import validate_record  # noqa: E402


def records_for(root: Path, episode: str | None = None) -> list[Path]:
    paths = sorted((root / "episodes").glob("*/*.record.jsonl"))
    paths += sorted((root / "private" / "quarantine").glob("*/*.record.jsonl"))
    if episode:
        paths = [p for p in paths if episode in p.parts]
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    ap.add_argument("--episode")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    paths = records_for(root, args.episode)
    if not paths:
        print("no record files found", file=sys.stderr)
        return 2
    problems: list[str] = []
    for path in paths:
        try:
            with path.open(encoding="utf-8") as fh:
                rec = None
                for line in fh:
                    if line.strip():
                        rec = json.loads(line)
                        break
            if rec is None:
                problems.append(f"{path}: empty")
                continue
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{path}: unreadable: {exc}")
            continue
        for p in validate_record(rec):
            problems.append(f"{rec.get('id', path.name)}: {p}")
    if problems:
        for p in problems:
            print("FAIL:", p, file=sys.stderr)
        return 1
    if not args.quiet:
        print(json.dumps({"records": len(paths), "problems": 0,
                          "episode": args.episode}, indent=2))
    else:
        print(f"{len(paths)}/{len(paths)} records hold the schema-2 shape")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
