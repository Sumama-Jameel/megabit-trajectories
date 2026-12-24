#!/usr/bin/env python3
"""Create an optional consumer sampling plan with tool-share weights.

Reads a split and emits a JSON plan.  It never edits the corpus and never
renames or fakes a tool.  Weights are a consumer hint; they are approximate.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    ap.add_argument("--pool", default="sft",
                    choices=("sft", "cpt", "research", "quarantine"))
    ap.add_argument("--cap-tool", action="append", default=[],
                    help="tool=share cap hint, e.g. bash=0.4")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    split = json.loads((root / "splits" / f"{args.pool}.json").read_text(
        encoding="utf-8"))
    caps: dict[str, float] = {}
    for item in args.cap_tool:
        if "=" not in item:
            raise SystemExit(f"expected tool=share, got {item!r}")
        tool, value = item.split("=", 1)
        caps[tool] = float(value)
    rows = []
    tools: Counter[str] = Counter()
    for row in split.get("records") or []:
        rel = row.get("path") or row.get("private_path")
        path = root / rel if rel else None
        if path is None or not path.is_file():
            rows.append({"record_id": row.get("record_id"),
                         "tool_counts": {}, "weight": 1.0})
            continue
        rec = json.loads(path.read_text(encoding="utf-8").split("\n")[0])
        counts: Counter[str] = Counter()
        for msg in rec.get("messages") or []:
            for call in msg.get("tool_calls") or []:
                name = str((call.get("function") or {}).get("name"))
                counts[name] += 1
                tools[name] += 1
        rows.append({"record_id": row.get("record_id"),
                     "path": rel,
                     "tool_counts": dict(sorted(counts.items())),
                     "weight": 1.0})
    total = max(1, sum(tools.values()))
    shares = {k: v / total for k, v in tools.items()}
    for row in rows:
        weight = 1.0
        for tool, cap in caps.items():
            if tool in row["tool_counts"] and shares.get(tool, 0) > cap > 0:
                weight = min(weight, round(cap / shares[tool], 4))
        row["weight"] = weight
    plan = {
        "pool": args.pool,
        "source_record_count": len(rows),
        "tool_share": {k: round(v, 4) for k, v in sorted(shares.items())},
        "caps": caps,
        "note": "Consumer sampling hint only. No source record was changed.",
        "records": rows,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    print(f"wrote sampling plan: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
