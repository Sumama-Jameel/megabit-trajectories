#!/usr/bin/env python3
"""Render every number in the documentation from metrics.json.

The corpus used to claim 591 repaired parallel blocks when the real figure was
455, a 0.5723 line median when it was 0.5670, and "every episode is verified"
when four rows were archived. Each of those was typed by hand and drifted.

Docs now hold markers and nothing else:

    <!-- metrics:begin composition -->
    <!-- metrics:end composition -->

The block body is replaced on every run. Prose lives in the document; numbers
live in metrics.json; this script is the only bridge between them.

Usage:

    python3 scripts/render_docs.py            write the blocks
    python3 scripts/render_docs.py --check    fail if a block is stale

Exit codes: 0 current or written, 1 stale in check mode, 2 cannot run.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ["README.md", "DATA_CARD.md"]
BEGIN = "<!-- metrics:begin {name} -->"
END = "<!-- metrics:end {name} -->"
MARKER = re.compile(r"<!-- metrics:begin (?P<name>[a-z_]+) -->")


def load(name: str) -> dict:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def num(value: int | float) -> str:
    return f"{value:,}"


def pct(part: int, whole: int) -> str:
    return f"{part}/{whole}"


def repo_links() -> dict[str, str]:
    """repo_name -> canonical url, read from the samples themselves."""
    out = {}
    for path in sorted((ROOT / "episodes").glob("*/*.sample.jsonl")):
        row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        prov = row["provenance"]
        out.setdefault(prov["repo_name"], prov["repo_url"])
    return out


def episode_rows(metrics: dict) -> list[dict]:
    index = {row["task_id"]: row for row in load("episodes/index.json")}
    catalog = {row["task_id"]: row for row in load("catalog.json")["episodes"]}
    rows = []
    for task_id, entry in catalog.items():
        row = json.loads((ROOT / entry["path"]).read_text(encoding="utf-8").splitlines()[0])
        index_row = index.get(task_id, {})
        seconds = index_row.get("seconds")
        rows.append({
            "task_id": task_id,
            "repo": row["provenance"]["repo_name"],
            "license": row["provenance"]["license_spdx"],
            "composite": float(row["metadata"].get("composite_similarity") or 0.0),
            "calls": entry["tool_calls"],
            "rounds": row["metadata"].get("review_rounds"),
            "tests": row["metadata"].get("tests_passed"),
            "minutes": (round(seconds / 60) if isinstance(seconds, (int, float))
                        else None),
            "tier": entry["tier"],
        })
    return sorted(rows, key=lambda r: (-r["composite"], r["task_id"]))


def block_badges(metrics: dict) -> str:
    verified = sum(1 for row in load("episodes/index.json")
                   if row.get("status") == "verified")
    total = metrics["episodes"]
    return "\n".join([
        f"[![Episodes](https://img.shields.io/badge/Episodes-{total}-blue)](#composition)",
        f"[![Verified](https://img.shields.io/badge/Verified-{verified}%2F{total}-success)](scripts/validate.py)",
        f"[![Tool calls](https://img.shields.io/badge/Tool%20calls-{metrics['tool_calls']['total']:,}-informational)](#composition)",
        "[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)",
        "[![Python](https://img.shields.io/badge/Language-Python-3776AB?logo=python&logoColor=white)](#read-this-before-you-pretrain)",
    ])


def block_composition(metrics: dict) -> str:
    index = load("episodes/index.json")
    verified = sum(1 for row in index if row.get("status") == "verified")
    archived = len(index) - verified
    corpus = metrics["corpus"]
    calls = metrics["tool_calls"]
    msg = metrics["messages"]
    repos = ", ".join(sorted(metrics["repos"]))
    return "\n".join([
        "| Item | Value |",
        "|---|---|",
        f"| Episodes | {metrics['episodes']} |",
        f"| Verified at export | {pct(verified, metrics['episodes'])} |",
        f"| Archived, kept for provenance | {archived} |",
        f"| Raw tool_call events in episode logs | {num(corpus['raw_tool_calls'])} |",
        f"| Tool calls in published samples | {num(calls['total'])} |",
        f"| Calls restored from a failed attempt | {num(corpus['restored_tool_calls'])} |",
        f"| Raw calls intentionally absent from samples | {num(corpus['left_out_tool_calls'])} |",
        f"| Messages in samples | {num(msg['total'])} "
        f"({msg['by_role']['system']:,} system, {msg['by_role']['user']:,} user, "
        f"{msg['by_role']['assistant']:,} assistant, {msg['by_role']['tool']:,} tool) |",
        f"| Assistant turns carrying a call | {num(msg['assistant_turns_with_calls'])} "
        f"({num(calls['turns_with_parallel_calls'])} with parallel calls) |",
        f"| Tool results recording an error | {metrics['quality']['tool_error_results']} |",
        f"| Repositories | {repos} |",
        f"| Tool calls per episode | median {calls['median_per_episode']}, "
        f"mean {calls['mean_per_episode']}, range {calls['min_per_episode']} to {calls['max_per_episode']} |",
        f"| Tool outputs capped in samples | {num(metrics['truncation']['messages'])} "
        f"(observed maximum {num(metrics['truncation']['observed_max_message_chars'])} chars) |",
        f"| Composite similarity median | {metrics['similarity']['composite_median']:.4f} |",
        f"| Line similarity median | {metrics['similarity']['line_median']:.4f} |",
        f"| Episodes ending on a text answer | {metrics['quality']['ends_with_final_answer']} |",
        f"| License | MIT for this packaging; upstream code keeps its own |",
    ])


def block_splits(metrics: dict) -> str:
    docs = {tier: load(f"splits/{tier}.json") for tier in metrics["splits"]}
    lines = ["| Tier | Episodes | Tool calls | Hand this to |",
             "|---|---|---|---|"]
    use = {
        "sft": "a supervised fine-tuning trainer, and nothing else",
        "cpt": "continued pretraining on agent transcripts",
        "research": "analysis, not a trainer",
        "quarantine": "nobody; kept for provenance",
    }
    for tier in ("sft", "cpt", "research", "quarantine"):
        doc = docs[tier]
        lines.append(f"| `{tier}` | {doc['count']} | {num(doc['tool_calls'])} | {use[tier]} |")
    lines += ["",
              "`splits/sft.json` is the only file that states instruction-tuning "
              "eligibility. `catalog.json` lists all 72 episodes for audit and is not "
              "a training input."]
    return "\n".join(lines)


def block_episodes(metrics: dict) -> str:
    links = repo_links()
    lines = ["| Episode | Repository | Sim | Tool calls | Review rounds | Tests pass | Time | Tier |",
             "|---|---|---|---|---|---|---|---|"]
    for row in episode_rows(metrics):
        repo = row["repo"]
        url = links.get(repo)
        label = f"[{repo}]({url})" if url else repo
        minutes = f"{row['minutes']} min" if row["minutes"] is not None else "not recorded"
        tests = "yes" if row["tests"] else "no"
        lines.append(
            f"| [`{row['task_id']}`](episodes/{row['task_id']}/) | {label} "
            f"({row['license']}) | {row['composite']:.3f} | {row['calls']} "
            f"| {row['rounds']} | {tests} | {minutes} | `{row['tier']}` |")
    lines += ["",
              "`Sim` is composite similarity against the human patch, 1.000 meaning "
              "identical. The ship gate is composite >= 0.45; line similarity is a "
              "stricter sub-score and may sit below it. `Tier` is the row's membership "
              "in `splits/`: only `sft` rows are instruction-tuning material."]
    return "\n".join(lines)


def block_licenses(metrics: dict) -> str:
    lines = ["| License | Episodes |", "|---|---|"]
    for spdx, count in sorted(metrics["licenses"].items(),
                              key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| {spdx} | {count} |")
    return "\n".join(lines)


def block_models(metrics: dict) -> str:
    configured = metrics.get("models_configured") or {}
    lines = ["| Served model | Episodes |", "|---|---|"]
    for model, count in sorted(metrics["models"].items(),
                               key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"| `{model}` | {count} |")
    if configured:
        lines += ["", "| Configured model | Episodes |", "|---|---|"]
        for model, count in sorted(configured.items(),
                                   key=lambda kv: (-kv[1], kv[0])):
            lines.append(f"| `{model}` | {count} |")
        rerouted = metrics.get("models_rerouted", 0)
        routes = metrics.get("model_routes") or {}
        detail = ", ".join(f"`{name}` {count}" for name, count in
                           sorted(routes.items(), key=lambda kv: (-kv[1], kv[0])))
        lines += ["",
                  f"The provider served a different model than the run configured on "
                  f"{rerouted} of {metrics['episodes']} episodes, through routing or "
                  f"failover ({detail}). `episodes/models.json` records both for "
                  f"every episode, and `provenance.model` is always the served model."]
    return "\n".join(lines)


def block_attempts(metrics: dict) -> str:
    parts = [f"{count} episode(s) with {tries} attempt(s)"
             for tries, count in sorted(metrics["attempts"].items())]
    review = [f"{count} with {rounds} review round(s)"
              for rounds, count in sorted(metrics["review_rounds"].items())]
    terminal = [f"{state.replace('_', ' ')}: {count}"
                for state, count in sorted(metrics["terminal_state"].items())]
    return "\n".join([
        f"- Attempts: {', '.join(parts)}.",
        f"- Review rounds: {', '.join(review)}.",
        f"- Terminal state: {', '.join(terminal)}.",
    ])


def block_reasoning(metrics: dict) -> str:
    reasoning = metrics["reasoning"]
    return "\n".join([
        f"- {reasoning['episodes_with_reasoning']} episodes carry native reasoning "
        f"({num(reasoning['messages'])} messages, {num(reasoning['chars'])} characters).",
        f"- {reasoning['episodes_without_reasoning']} carry none. Thinking was not "
        "captured for this corpus version, so it is pretraining material: the "
        "supervision is the transcript, not a labelled rationale.",
        f"- {reasoning['episodes_unrecoverable']} requested reasoning that could not be "
        "recovered and say so in `metadata.reasoning_unrecoverable`.",
    ])


def block_git_guidance(metrics: dict) -> str:
    policies = []
    for path in sorted((ROOT / "episodes").glob("*/evidence/briefing_policy.json")):
        policies.append(json.loads(path.read_text(encoding="utf-8")))
    correct = sum(1 for p in policies if p.get("git_guidance") == "correct")
    false = sum(1 for p in policies if p.get("git_guidance") == "false_git_useless")
    eligible = sum(1 for p in policies if p.get("sft_eligible"))
    total = len(policies)
    return "\n".join([
        "| Git guidance in the briefing | Episodes | SFT eligible |",
        "|---|---|---|",
        f"| Correct | {correct} | yes |",
        f"| `false_git_useless` | {false} | no, shipped as a labelled negative |",
        f"| Total | {total} | {eligible} marked eligible |",
    ])


def block_coverage(metrics: dict) -> str:
    path = ROOT / "reports" / "value.json"
    if not path.exists():
        return "Coverage has not been audited yet. Run `make audit`."
    doc = json.loads(path.read_text(encoding="utf-8"))
    lines = ["| Dimension | This release | Promised minimum |", "|---|---|---|"]
    for dimension in doc["coverage"]:
        value = dimension["value"]
        shown = f"{value:.2f}" if isinstance(value, float) else f"{value}"
        lines.append(f"| {dimension['id'].replace('_', ' ')} | {shown} "
                     f"| {dimension['minimum']} |")
    signals = doc.get("signals") or {}
    lines += ["", "Signals that are published but not promised:", ""]
    for key, value in signals.items():
        lines.append(f"- {key.replace('_', ' ')}: {value}")
    return "\n".join(lines)


def block_size(metrics: dict) -> str:
    files = metrics["files"]
    return (f"{num(files['payload_files'])} files, {files['payload_mb']} MB under "
            f"`episodes/`, plus the split, schema and documentation files. The release "
            "archive total is recorded in `release_manifest.json`.")


BLOCKS = {
    "badges": block_badges,
    "composition": block_composition,
    "splits": block_splits,
    "episodes": block_episodes,
    "licenses": block_licenses,
    "models": block_models,
    "attempts": block_attempts,
    "reasoning": block_reasoning,
    "git_guidance": block_git_guidance,
    "coverage": block_coverage,
    "size": block_size,
}


def render_doc(text: str, metrics: dict) -> tuple[str, list[str]]:
    problems = []
    out = []
    position = 0
    for match in MARKER.finditer(text):
        name = match.group("name")
        if name not in BLOCKS:
            problems.append(f"unknown block {name}")
            continue
        end_tag = END.format(name=name)
        end = text.find(end_tag, match.end())
        if end < 0:
            problems.append(f"block {name} has no end marker")
            continue
        body = BLOCKS[name](metrics)
        out.append(text[position:match.end()])
        out.append("\n" + body + "\n")
        out.append(end_tag)
        position = end + len(end_tag)
    out.append(text[position:])
    return "".join(out), problems


def check(root: Path = ROOT) -> list[str]:
    try:
        metrics = load("metrics.json")
        catalog = load("catalog.json")
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        return [f"documentation cannot be checked: {exc}"]
    if not catalog.get("episodes"):
        return ["catalog.json is empty"]
    problems = []
    for name in DOCS:
        path = root / name
        if not path.exists():
            problems.append(f"{name}: missing")
            continue
        text = path.read_text(encoding="utf-8")
        if not MARKER.search(text):
            problems.append(f"{name}: no generated blocks")
            continue
        rendered, notes = render_doc(text, metrics)
        problems.extend(f"{name}: {note}" for note in notes)
        if rendered != text:
            stale = [m.group("name") for m in MARKER.finditer(text)
                     if BLOCKS[m.group("name")](metrics) not in text]
            detail = f"stale block(s): {', '.join(stale)}" if stale else "stale block body"
            problems.append(f"{name}: {detail}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Render documentation metrics")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        metrics = load("metrics.json")
        load("catalog.json")
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"render_docs cannot run: {exc}")
        return 2
    if args.check:
        problems = check()
        for problem in problems:
            print(f"FAIL {problem}")
        if problems:
            return 1
        print("documentation matches metrics")
        return 0
    for name in DOCS:
        path = ROOT / name
        text = path.read_text(encoding="utf-8")
        rendered, notes = render_doc(text, metrics)
        path.write_text(rendered, encoding="utf-8")
        for note in notes:
            print(f"  {name}: {note}")
        print(f"rendered {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
