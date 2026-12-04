#!/usr/bin/env python3
"""Record which model was configured and which one actually served each episode.

A reviewer compared ``provenance.model`` with ``config.snapshot.json`` and found
eleven disagreements. Both numbers were right: the snapshot names the model the
run asked for, and the request log names the model the provider served after
routing or failover picked one. The corpus published only the second and never
said so, which reads as a label bug.

This script writes the missing record, from the two files that already exist:

    episodes/models.json

    episodes[]  task_id, configured, served, route, rerouted
    models      served model -> episode count
    configured  configured model -> episode count
    routes      routing prefix -> episode count

``route`` is the provider prefix the log added, for example ``failover`` or
``tokenharbor_deepseek_v41_flash_free``. It is empty when the provider served
the configured model directly.

    python3 scripts/build_model_index.py --check
    python3 scripts/build_model_index.py --apply

Exit codes: 0 current or written, 1 drift in check mode, 2 cannot run.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "episodes" / "models.json"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def configured_model(task_id: str) -> str | None:
    snapshot = load(ROOT / "episodes" / task_id / "config.snapshot.json")
    for entry in snapshot.get("env_vars") or []:
        if entry.get("name") == "MEGABIT_MODEL":
            value = entry.get("value")
            if value and value != "(unset)":
                return value
    return (snapshot.get("llm") or {}).get("model")


def served_model(task_id: str) -> tuple[str | None, str]:
    """Most frequent model in the request log, split into route and model."""
    counts: Counter[str] = Counter()
    for path in sorted((ROOT / "episodes" / task_id / "logs").glob("*.ndjson")):
        with path.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                value = event.get("model")
                if isinstance(value, str) and value:
                    counts[value] += 1
    if not counts:
        return None, ""
    raw = counts.most_common(1)[0][0]
    effective = load(ROOT / "episodes" / task_id / f"{task_id}.sample.jsonl") \
        .get("provenance", {}).get("model")
    if effective and raw.endswith(effective):
        route = raw[: -len(effective)].rstrip("/")
        return effective, route
    return raw, ""


def build() -> dict:
    episodes = []
    served_counts: Counter[str] = Counter()
    configured_counts: Counter[str] = Counter()
    route_counts: Counter[str] = Counter()
    for path in sorted((ROOT / "episodes").glob("*/*.sample.jsonl")):
        task_id = path.parent.name
        row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        published = row["provenance"].get("model")
        configured = configured_model(task_id)
        served, route = served_model(task_id)
        served = served or published
        entry = {
            "task_id": task_id,
            "configured": configured,
            "served": served,
            "published": published,
            "route": route,
            "rerouted": bool(configured and served and configured != served),
        }
        if served != published:
            entry["published_mismatch"] = True
        episodes.append(entry)
        served_counts[served] += 1
        route_counts[route or "direct"] += 1
        if configured:
            configured_counts[configured] += 1
    return {
        "kind": "megabit.model.index",
        "schema": 1,
        "generated_by": "scripts/build_model_index.py",
        "note": (
            "configured is the model the run asked for, from config.snapshot.json. "
            "served is the model the provider actually used, from the request log. "
            "route is the provider prefix the log added. rerouted is true when "
            "routing or failover served a different model than the one configured."
        ),
        "episodes": episodes,
        "models": dict(sorted(served_counts.items())),
        "configured": dict(sorted(configured_counts.items())),
        "routes": dict(sorted(route_counts.items())),
        "rerouted": sum(1 for e in episodes if e["rerouted"]),
        "published_mismatches": sum(1 for e in episodes if e.get("published_mismatch")),
    }


def render(doc: dict) -> str:
    return json.dumps(doc, indent=1, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Record configured and served models")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        doc = build()
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"build_model_index cannot run: {exc}")
        return 2
    if args.check:
        if not OUT.exists():
            print("FAIL episodes/models.json missing")
            return 1
        if OUT.read_text(encoding="utf-8") != render(doc):
            print("FAIL episodes/models.json differs from a fresh compute")
            return 1
        if doc["published_mismatches"]:
            print(f"FAIL {doc['published_mismatches']} episode(s) publish a model "
                  "that the request log does not support")
            return 1
        print(f"models current: {len(doc['episodes'])} episodes, "
              f"{doc['rerouted']} rerouted by the provider")
        return 0
    OUT.write_text(render(doc), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(doc['episodes'])} episodes, "
          f"{doc['rerouted']} rerouted, "
          f"{doc['published_mismatches']} published mismatches")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
