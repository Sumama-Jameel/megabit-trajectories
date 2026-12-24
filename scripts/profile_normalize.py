#!/usr/bin/env python3
"""Apply a user profile to one record and write a separate output copy.

Supports custom tool names and argument-key renames for consumer tooling.
The source record is never edited unless --replace is explicit.  This is an
export view, not a source-data fix; true aliases must keep the same meaning.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_pairs(values: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in values:
        if "=" not in item:
            raise SystemExit(f"expected old=new, got {item!r}")
        old, new = item.split("=", 1)
        if not old or not new:
            raise SystemExit(f"empty name in {item!r}")
        out[old] = new
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--profile", default=None,
                    help="JSON file with aliases and argument_renames")
    ap.add_argument("--rename", action="append", default=[],
                    help="tool rename old=new")
    ap.add_argument("--arg-rename", action="append", default=[],
                    help="tool:old=new argument rename")
    args = ap.parse_args(argv)
    src = Path(args.input)
    out = Path(args.output)
    if src.resolve() == out.resolve():
        raise SystemExit("use a different --output; source is read-only")
    rec = json.loads(src.read_text(encoding="utf-8").split("\n")[0])
    profile = {}
    if args.profile:
        profile = json.loads(Path(args.profile).read_text(encoding="utf-8"))
    aliases = {str(k): str(v) for k, v in (profile.get("aliases") or {}).items()}
    aliases.update(parse_pairs(args.rename))
    arg_renames = {
        str(k): {str(a): str(b) for a, b in (v or {}).items()}
        for k, v in (profile.get("argument_renames") or {}).items()
    }
    for item in args.arg_rename:
        if ":" not in item or "=" not in item:
            raise SystemExit(f"expected tool:old=new, got {item!r}")
        tool, pair = item.split(":", 1)
        old, new = pair.split("=", 1)
        arg_renames.setdefault(tool, {})[old] = new

    rec = copy.deepcopy(rec)
    for tool in rec.get("tools") or []:
        fn = tool.get("function") or {}
        if isinstance(fn.get("name"), str):
            fn["name"] = aliases.get(fn["name"], fn["name"])
    for msg in rec.get("messages") or []:
        if msg.get("role") == "tool" and isinstance(msg.get("name"), str):
            msg["name"] = aliases.get(msg["name"], msg["name"])
        if msg.get("role") != "assistant":
            continue
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            name = fn.get("name")
            if isinstance(name, str):
                fn["name"] = aliases.get(name, name)
            target = fn.get("name")
            args_value = fn.get("arguments")
            if isinstance(args_value, dict) and target in arg_renames:
                fn["arguments"] = {
                    arg_renames[target].get(k, k): v
                    for k, v in args_value.items()
                }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rec, ensure_ascii=False, sort_keys=True,
                              separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote view: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
