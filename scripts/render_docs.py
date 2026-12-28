#!/usr/bin/env python3
"""Render public documentation from measured corpus data.

The rendered files are deterministic.  Run with --write after a rebuild:
README.md, DATA_CARD.md, THIRD_PARTY_NOTICES.md, and splits/README.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

POOLS = ("sft", "cpt", "research", "quarantine")
POOL_USE = {
    "sft": "Supervised examples: complete, standalone, successful, no blockers",
    "cpt": "Complete attempts with a visible historical environment label",
    "research": "Study records: incomplete, non-standalone, infrastructure "
                "failure, model mismatch, or policy study",
    "quarantine": "Held-out private records for safety study; no public paths",
}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fmt(value: int) -> str:
    return f"{int(value):,}"


def alias_line(counts: dict) -> str:
    folded = counts.get("tool_aliases_folded") or {}
    raw = counts.get("raw_tool_aliases_folded") or {}
    folded_text = ", ".join(
        f"`{name}` {fmt(n)}" for name, n in sorted(folded.items()))
    raw_text = ", ".join(
        f"`{name}` {fmt(n)}" for name, n in sorted(raw.items()))
    return (f"Exported alias calls canonicalized: {folded_text}. "
            f"Raw attempts carried {raw_text}; calls removed by the sealed-test "
            "gate are not counted in exported records.")


def tool_line(counts: dict) -> str:
    calls = counts.get("tool_counts") or {}
    total = max(1, sum(int(v) for v in calls.values()))
    parts = ", ".join(
        f"`{name}` {fmt(n)}" for name, n in
        sorted(calls.items(), key=lambda item: (-int(item[1]), item[0])))
    top = max(calls.items(), key=lambda item: (int(item[1]), item[0])) \
        if calls else ("", 0)
    share = (int(top[1]) / total) if calls else 0.0
    names = ", ".join(f"`{x}`" for x in sorted(calls))
    return (f"Canonical tool names ({len(calls)}): {names}.\n\n"
            f"Tool call counts: {parts}. The share of `{top[0]}` is "
            f"{share:.2%}.")


def repo_line(counts: dict) -> str:
    repos = counts.get("repo_counts") or {}
    parts = ", ".join(
        f"`{name}` {fmt(n)}" for name, n in
        sorted(repos.items(), key=lambda item: (-int(item[1]), item[0])))
    return f"Repos ({len(repos)}): {parts}."


def reason_text(reasons: dict, keys: tuple[str, ...]) -> str:
    parts = [f"{label} {fmt(reasons.get(key, 0))}"
             for key, label in keys if reasons.get(key, 0)]
    return ", ".join(parts) if parts else "none"


def render(root: Path) -> dict[str, str]:
    counts = load_json(root / "counts.json")
    catalog = load_json(root / "catalog.json")
    ledger = load_json(root / "ledger.json")
    prov_doc = load_json(root / "provenance.json")
    provenance = prov_doc.get("episodes") or {}
    splits = {
        pool: load_json(root / "splits" / f"{pool}.json")
        for pool in POOLS
    }
    by_pool = counts.get("by_pool") or {}
    public = sum(int(by_pool.get(p, 0)) for p in ("sft", "cpt", "research"))
    alias_total = sum(int(v) for v in
                      (counts.get("tool_aliases_folded") or {}).values())
    raw_alias_total = sum(int(v) for v in
                          (counts.get("raw_tool_aliases_folded") or {}).values())
    ledger_provider = int(counts.get("ledger_provider_events_removed") or sum(
        int(x.get("provider_events_removed", 0)) for x in
        ledger.get("attempts") or []))
    provider = int(counts.get("provider_events_removed", 0))
    provider_note = (
        f"Provider/infra removals count exported transcripts: {fmt(provider)}. "
        f"The ledger records {fmt(ledger_provider)} across all "
        f"{fmt(counts.get('attempts', 0))} attempts because "
        f"{fmt(max(0, ledger_provider - provider))} non-exported attempts "
        "each contain one removed event.")
    outcomes = counts.get("outcomes") or {}
    outcome_text = ", ".join(
        f"`{name}` {fmt(n)}" for name, n in
        sorted(outcomes.items(), key=lambda item: (-int(item[1]), item[0])))
    model_families = counts.get("model_families") or {}
    model_text = ", ".join(
        f"`{name}` {fmt(n)}" for name, n in
        sorted(model_families.items(), key=lambda item: (-int(item[1]), item[0])))
    sft_calls = int(splits["sft"].get("tool_calls", 0))
    cpt_reasons = Counter()
    research_reasons = Counter()
    quarantine_reasons = Counter()
    for row in splits["cpt"].get("records") or []:
        cpt_reasons.update(row.get("reasons") or [])
    for row in splits["research"].get("records") or []:
        research_reasons.update(row.get("reasons") or [])
    for row in splits["quarantine"].get("records") or []:
        quarantine_reasons.update(row.get("reasons") or [])

    license_counts: Counter[str] = Counter()
    for row in catalog.get("records") or []:
        ep = str(row.get("record_id") or "").split(":")[0]
        info = provenance.get(ep) or {}
        license_counts[str(info.get("license_spdx") or "unknown")] += 1
    licenses = ", ".join(
        f"{name} {n}" for name, n in
        sorted(license_counts.items(), key=lambda item: (-item[1], item[0])))

    cpt_reason_text = reason_text(cpt_reasons, (
        ("legacy_briefing_policy", "old briefing text"),
        ("harness_tmp_blocked", "a blocked `/tmp` command"),
        ("harness_nonexistent_tool", "a nonexistent tool reference"),
    ))
    quarantine_reason_text = reason_text(quarantine_reasons, (
        ("external_egress", "egress"),
        ("internal_pipeline_access", "internal pipeline access"),
        ("internal_pipeline_exposure", "internal exposure"),
        ("test_detector_evasion", "detector-evasion talk"),
        ("forbidden_git_operation", "banned Git operations"),
        ("model_label_mismatch", "model-label mismatch"),
        ("degenerate_output", "degenerate output"),
    ))

    counts_rows = [
        ("Episodes", counts.get("episodes", 0)),
        ("Raw attempts in ledger", counts.get("attempts", 0)),
        ("Exportable records", counts.get("records", 0)),
        ("Public records (SFT, CPT, research)", public),
        ("Private quarantine records", by_pool.get("quarantine", 0)),
        ("Raw tool calls", counts.get("raw_tool_calls", 0)),
        ("Tool calls in records", counts.get("tool_calls", 0)),
        ("Messages in records", counts.get("messages", 0)),
        ("Messages in public records", counts.get("public_messages", 0)),
        ("Multi-call turns", counts.get("multi_call_turns", 0)),
        ("Multi-call turns with empty content",
         counts.get("multi_call_empty_content_turns", 0)),
        ("Longest stored tool result",
         counts.get("longest_tool_result_stored_chars", 0)),
        ("Longest raw tool result (before cap)",
         counts.get("longest_tool_result_original_chars", 0)),
        ("Truncated tool results", counts.get("truncated_tool_results", 0)),
        ("Alias calls canonicalized", alias_total),
        ("Raw alias calls in source attempts", raw_alias_total),
        ("Oracle-redacted records", counts.get("oracle_redacted_records", 0)),
        ("Test access calls removed", counts.get("oracle_test_calls_removed", 0)),
        ("Test path occurrences scrubbed",
         counts.get("oracle_test_paths_scrubbed", 0)),
        ("Plan records", counts.get("plan_records", 0)),
        ("Structured plans detected", counts.get("plan_detected", 0)),
        ("Selection records", counts.get("selection_records", 0)),
        ("Records with provider reasoning",
         counts.get("reasoning_records", 0)),
        ("Tool-use records without tool calls",
         counts.get("no_tool_records", 0)),
        ("Public host paths", counts.get("public_host_path_occurrences", 0)),
        ("Provider/infra events removed from exported records", provider),
        ("Environment notices removed and counted",
         counts.get("harness_notices_removed", 0)),
        ("Kept malformed calls with rejection",
         counts.get("kept_rejections", 0)),
    ]
    table = ["| Item | Value |", "|---|---:|"]
    table.extend(f"| {label} | {fmt(value)} |" for label, value in counts_rows)
    counts_table = "\n".join(table)

    pool_rows = []
    for pool in POOLS:
        doc = splits[pool]
        pool_rows.append(
            f"| `{pool}.json` | {fmt(doc.get('count', 0))} | "
            f"{fmt(doc.get('tool_calls', 0))} | {fmt(doc.get('messages', 0))} | "
            f"{POOL_USE[pool]} |")
    pool_table = "\n".join(pool_rows)

    policy = counts.get("policy_version", "unknown")
    readme = f"""# MegaBit Trajectories

{counts.get('episodes', 0)} real coding-agent episodes, split into \
{counts.get('records', 0)} verified attempt records.

A record is one coherent attempt: the user ticket, then assistant and tool turns
in exact order, with the canonical tool definitions needed for its calls. One
clean attempt is never lost because another attempt in the same episode failed.
The evidence ledger accounts for all {fmt(counts.get('attempts', 0))} raw \
attempts and all {fmt(counts.get('raw_tool_calls', 0))} raw tool calls. The \
sealed-test gate removed {fmt(counts.get('oracle_test_calls_removed', 0))} \
test-access calls from the exported records, so the records contain \
{fmt(counts.get('tool_calls', 0))} calls.

## Policy version {policy}

- One record is one attempt. No two attempts are joined into a smooth transcript.
- The model-visible stream is exact after the ticket. Hidden environment notices and
  provider/transport failures are removed and counted in `audit`.
- **Sealed test access:** a tool call that reads, searches, lists, edits, or
  runs a seeded test path is removed together with its paired result. Test paths
  that remain in text or reasoning are replaced with `<sealed-test>`. The policy
  names the path and runner patterns in `contract/dataset_policy.json`. The
  audit fields `oracle_test_calls_removed`, `oracle_test_paths_scrubbed`, and
  `oracle_redacted` make the change visible. The private raw archive keeps the
  original evidence.
- **Tool names:** true aliases are canonicalized using the shared contract at
  `contract/dataset_policy.json`: `execute` maps to `bash`, `todowrite` maps to
  `todo_write`, and `todoread` maps to `todo_read`. The contract checks that an
  alias keeps the same schema. It never renames one action into an unrelated
  tool. Per-record counts come from the raw tool-call ids and are kept in
  `audit.tool_aliases_applied`. {alias_line(counts)} Users can change the
  profile for their own export view with `scripts/profile_normalize.py`. The
  source record stays truthful.
- **Tool output cap:** the policy caps stored tool output at \
{fmt(counts.get('tool_output_cap_chars', 8000))} characters. Long output keeps a \
head and tail plus a marker with original size and hash. Every tool result has \
`truncated`, `original_chars`, `dropped_chars`, and `original_sha256`. The raw \
longest output was {fmt(counts.get('longest_tool_result_original_chars', 0))} \
characters; the stored longest is \
{fmt(counts.get('longest_tool_result_stored_chars', 0))}. The private raw \
archive keeps the exact full output.
- **Outcomes:** every tool message has `outcome` set to `worked` or `failed`.
  A command with a nonzero exit code counts as failed. A tool error counts as
  failed. Real error text stays in the message. Malformed model calls stay in
  the record with `arguments_raw`, `parse_status: "error"`, a paired failed
  result, and the exact failure text.
- **Plan and selection metadata:** every record has `audit.plan_record` and
  `audit.has_plan_annotation`. A structured plan is detected only from a real
  `todo_write` call. If no structured plan exists, the record says
  `detected: false`; no plan is invented. Every tool call has a factual entry in
  `audit.selection_records`: available tools, chosen tool, prior outcome,
  recovery state, and argument keys.
- **Reasoning:** `reasoning_content` is kept only when the provider recorded it.
  `audit.reasoning_source` says `provider` or `unavailable`. No reasoning text
  is invented.
- **Public safety:** home paths and secret patterns are removed from public
  records with stable placeholders. The current public tree has zero home paths
  and zero secrets. Private raw evidence stays in the ignored `private/` tree.
- **Multi-call content:** every message has a string `content` field. There are
  {fmt(counts.get('multi_call_turns', 0))} multi-call turns; \
{fmt(counts.get('multi_call_empty_content_turns', 0))} have `content: ""` \
because the source recorded no narration for that turn. Empty string is legal. \
No text is invented.
- Each record has one outcome and one allowed pool. `success`, `task_failed`,
  `incomplete`, `infrastructure_failed`, `degenerate`, and `policy_breach` are
  different values. A verified record is not automatically called successful.
- README and data-card counts come from `catalog.json`, `counts.json`,
  `ledger.json`, `provenance.json`, and measured audit data. \
`scripts/docs_check.py` fails on drift.

## Scope

This corpus is **tool-use data**. Tool-free examples are added by the fine-tuner.
**Balance is reported, not fixed.** The fine-tuner chooses the training mix,
extra data, loss masks, and evaluation. The corpus does not hide real tool
skew with random renames. Optional helpers
`scripts/coverage_report.py` and `scripts/balance_sampler.py` report coverage and
produce a consumer sampling hint without changing source records.

## Get started

```bash
git clone https://github.com/Sumama-Jameel/megabit-trajectories.git
cd megabit-trajectories
python3 verify.py --quiet
python3 check_shape.py --quiet
python3 scripts/audit_all.py --quiet
python3 scripts/docs_check.py --quiet
python3 -m unittest discover -s tests -v
```

Load a pool, not a directory listing:

```python
import json

plan = json.load(open("splits/sft.json"))
row = plan["records"][0]
record = json.loads(open(row["path"]).read())
print(record["id"], record["audit"]["outcome"], record["provenance"]["model_family"])
print(len(record["messages"]), "messages,", len(record["tools"]), "tools")
print(record["audit"]["plan_record"]["detected"])
```

## Composition

{counts_table}

{tool_line(counts)}

{alias_line(counts)}

{repo_line(counts)}

{provider_note}

## Pools

| Pool | Records | Tool calls | Messages | Use |
|---|---:|---:|---:|---|
{pool_table}

Each record appears in one pool only. `cpt` records can carry
historical environment labels (kept in `audit.reasons`). They are
complete attempts and are included in the public set.

Quarantine records are stored in the ignored `private/quarantine/` tree. The
public split keeps their ids, hashes, counts, outcomes, and reason codes, but
no public path. The public clone can verify the metadata; the private archive
can verify the files.

## Record shape

Each record is one JSON object with:

- `schema_version`, `policy_version`, `id`, `episode_id`, `attempt_index`
- `messages`: user ticket first; no system message; assistant turns with
  `content`, optional provider `reasoning_content`, and optional nested
  `tool_calls` (`id`, `type: "function"`, `function.name`,
  `function.arguments`); tool turns with `tool_call_id`, canonical `name`,
  capped `content`, `outcome`, `truncated`, `original_chars`, `dropped_chars`,
  and `original_sha256`
- `tools`: canonical function-call schemas covering every call name
- `provenance`: repository, licence, commits, task fingerprint, public model
  family (never an internal route)
- `source`: raw hash, event range, raw event total, ticket hash
- `audit`: integrity, outcome, pool, reasons, test result, call counts, removed
  hidden-event counts, canonical alias counts, sealed-test counts, `plan_record`,
  `has_plan_annotation`, `selection_records`, `reasoning_source`, truncation
  and outcome counts, and per-result diagnostics

`RECORD_SCHEMA.json` is the machine-readable contract. `verify.py` checks it on
every record. `check_shape.py` checks the strict message and audit shape.

## Small tools

- `scripts/audit_all.py` - read-only full gate. Checks records, counts, hashes,
  aliases, cap, outcomes, corrupt calls, plan, selection, labels, docs, public
  paths, secrets, and sealed-test access. Writes a safe JSON report with
  `--report`.
- `scripts/rebuild_records.py` - deterministic policy rebuild with dry-run
  default, backup, and `--apply` for records and metadata.
- `scripts/render_docs.py` - regenerate public docs from measured data.
- `scripts/profile_normalize.py` - consumer export view with custom tool names
  and argument-key renames. It never edits the source by default.
- `scripts/scrub_public.py` - check or clean public home paths and secrets.
- `scripts/coverage_report.py` - truthful tool, repo, plan, selection, reasoning,
  truncation, and outcome coverage report.
- `scripts/balance_sampler.py` - optional consumer sampling plan with tool-share
  weights. It never changes source data.
- `scripts/docs_check.py` - checks every public count, scope statement, and
  generated doc.
- `convert_formats.py` - lossless OpenAI, ShareGPT, Hermes, and text adapters.
- `contract/dataset_policy.json` - one shared, user-editable policy for aliases,
  cap, outcomes, scrubbing, sealed tests, scope, and reasoning rules.

## Files

```text
catalog.json                  one row per record ({counts.get('records', 0)})
ledger.json                   one row per raw attempt ({counts.get('attempts', 0)})
counts.json                   generated totals and coverage
provenance.json               episode repository and licence index
splits/                       sft, cpt, research, quarantine
RECORD_SCHEMA.json            record and audit contract
contract/dataset_policy.json  shared user-editable policy
episodes/<task_id>/
  ticket.md                   task input
  briefing.md                 workspace facts
  hints.md                    allowed file hints
  <task>.attempt-<n>.record.jsonl   public record (when not quarantined)
  finalization.json           per-episode hashes, attempts, outcomes
  evidence/briefing_policy.json     historical briefing audit
private/raw/                  ignored raw evidence archive
private/quarantine/           ignored held-out records
verify.py                     full offline verifier
check_shape.py                strict message/audit shape check
scripts/                      small policy and audit tools
tests/                        policy regression tests
convert_formats.py            lossless format conversion helper
```

## Verify and audit

```bash
python3 verify.py --require-raw
python3 check_shape.py --quiet
python3 scripts/audit_all.py --report audit_report.json
python3 scripts/docs_check.py --quiet
python3 scripts/scrub_public.py --quiet
python3 -m unittest discover -s tests -v
```

The verifier checks every record, hash, byte count, source range, split row,
catalogue row, count, and ledger entry. It checks that every raw tool call is
accounted for once, either in an exported record or in the sealed-test removal
count, and that no training record carries a blocking reason. The audit gate
adds the complaint checks: canonical aliases, cap and marker, real outcomes,
kept corrupt call, plan and selection records, provider reasoning source, model
labels, docs counts, zero public home paths, zero public secrets, and zero
remaining test access in records. It does not re-run the sandbox or re-execute
task tests.

## Notes

- This corpus is tool-use data. Tool-free examples are added by the fine-tuner.
- Balance is reported, not fixed. Real tool skew stays visible and the fine-tuner
  can sample with `scripts/balance_sampler.py`.
- Structured plans are detected for {fmt(counts.get('plan_detected', 0))}/\
{fmt(counts.get('records', 0))} records from real `todo_write` calls.
- Provider reasoning exists for {fmt(counts.get('reasoning_records', 0))}/\
{fmt(counts.get('records', 0))} records; no reasoning is invented.
- Training loss masks, evaluation benchmarks, and model training are the
  fine-tuner's job, not corpus data.

## Licences

Packaging: MIT. Upstream source code keeps its original licence. See
`THIRD_PARTY_NOTICES.md`.
"""

    data_card = f"""# MegaBit Trajectories: Data Card (schema version 2, policy \
{policy})

## Summary

{counts.get('episodes', 0)} real coding-agent episodes from open-source Python \
and C tasks. This dataset splits them into {counts.get('records', 0)} verified \
attempt records and keeps a ledger of all {fmt(counts.get('attempts', 0))} \
attempts that ran. Every record is the clean model-visible attempt: the ticket, \
then assistant and tool turns, with canonical tool schemas and policy-capped \
tool output. Hidden environment notices and provider failures are removed from the \
transcript and counted in the audit. Test-access calls are removed and test \
paths are scrubbed by the sealed-test policy. Private raw evidence keeps the \
full, exact output and original names.

## Intended use

- **SFT**: pool `sft.json`, {fmt(by_pool.get('sft', 0))} complete successful \
records with no blocking reason. All {fmt(sft_calls)} SFT tool calls are clean \
and accounted for.
- **Continued pretraining**: pool `cpt.json`, {fmt(by_pool.get('cpt', 0))} \
complete records with historical environment labels noted in `audit.reasons`. \
They are complete attempts and are included in the public set.
- **Research**: pool `research.json`, {fmt(by_pool.get('research', 0))} public \
records for analysis of varied runs, including multi-attempt, incomplete, \
and infrastructure-failed cases.
- **Safety study**: pool `quarantine.json`, {fmt(by_pool.get('quarantine', 0))} \
private records held in ignored `private/quarantine/`; metadata is public, \
content is private.

## Scope

This corpus is **tool-use data**. **No-tool examples are out of scope.** Adding
tool-free data is the fine-tuner's job. **Balance is reported, not fixed.** The
fine-tuner chooses the training mix, extra data, loss masks, and evaluation.
The corpus reports real tool skew and does not fake balance with random renames.

## Counts

{counts_table}

Pools: `sft` {fmt(splits['sft'].get('count', 0))} records / \
{fmt(splits['sft'].get('tool_calls', 0))} calls / \
{fmt(splits['sft'].get('messages', 0))} messages; `cpt` \
{fmt(splits['cpt'].get('count', 0))} / {fmt(splits['cpt'].get('tool_calls', 0))} \
/ {fmt(splits['cpt'].get('messages', 0))}; `research` \
{fmt(splits['research'].get('count', 0))} / \
{fmt(splits['research'].get('tool_calls', 0))} / \
{fmt(splits['research'].get('messages', 0))}; `quarantine` \
{fmt(splits['quarantine'].get('count', 0))} / \
{fmt(splits['quarantine'].get('tool_calls', 0))} / \
{fmt(splits['quarantine'].get('messages', 0))}.

Outcomes: {outcome_text}. `task_failed` remains a valid outcome but no record in
this snapshot carries it.

Working outcomes: `worked` {fmt(counts.get('worked_tool_results', 0))} results,
`failed` {fmt(counts.get('failed_tool_results', 0))} results. A failed result has
an audit error or a nonzero command exit code. The real error text stays in the
message. The malformed b37 call is one failed result.

Content rule: every message has a string `content` field. There are \
{fmt(counts.get('multi_call_turns', 0))} multi-call assistant turns; \
{fmt(counts.get('multi_call_empty_content_turns', 0))} have an empty string \
because the source has no narration for that turn. Empty string is valid and is \
never filled with invented text. A consumer format that needs other behavior \
can adapt it on export.

Model families (per record): {model_text}. Anonymous routes are mapped to stable
model ids and are never internal route names.

{tool_line(counts)}

{alias_line(counts)}

{repo_line(counts)}

{provider_note}

## Record contract

Every record is schema version 2 and validated by `verify.py`,
`check_shape.py`, and `scripts/record_contract.py`:

- user message first; no system message; no hidden environment turn;
- assistant and tool turns in exact source order; each tool result answers the
  previous assistant call with a matching `tool_call_id`;
- tool names are canonical from `contract/dataset_policy.json`; true aliases
  are mapped only when the schema proves they mean the same tool; per-record
  alias counts come from raw tool-call ids;
- tool arguments are a JSON object, or one kept malformed call with
  `arguments_raw` and `parse_status: "error"` beside the exact failure text;
- no exported call reads, searches, lists, edits, or runs a seeded test path;
  removed calls and scrubbed paths are counted in `audit.oracle_*` fields;
- each tool message has `outcome: "worked" | "failed"`, plus `truncated`,
  `original_chars`, `dropped_chars`, and `original_sha256`;
- output over the 8,000-character cap keeps a head and tail and a clear marker
  with original size and hash; every long output is flagged and counted;
- `tools` contains the canonical schema for every called tool;
- `audit.integrity` is `verified`; `audit.outcome` and `audit.use` are separate
  fields; `audit.reasons` lists every label;
- `audit.plan_record` exists on every record; `detected` is true only for a
  real `todo_write` call; `has_plan_annotation` matches it;
- `audit.selection_records` has one factual entry per tool call: available
  tools, chosen tool, prior outcome, recovery state, and argument keys;
- `audit.reasoning_source` is `provider` when real provider reasoning exists,
  otherwise `unavailable`; no reasoning is invented;
- `source` gives raw sha256, event range, event total, and ticket hash.

`RECORD_SCHEMA.json` is the contract. `contract/dataset_policy.json` is the
shared policy for aliases, cap, outcomes, scrubbing, sealed tests, and scope.

## Collection and processing

Raw sessions came from MegaBit runs on Python and C projects (`packaging`,
`attrs`, `click`, `tenacity`, `libuv`, `fmt`, `cJSON`, `cli`, and `mimalloc`).
The engine records each attempt under a task fingerprint, with exact raw tick
events, ticket hash, prompt hash, and workspace metadata. Policy version {policy}
processing:

1. reads each existing schema-2 attempt record and its raw event range;
2. removes every tool call that reads, searches, lists, edits, or runs a seeded
   test path, with its paired result; replaces remaining test paths with
   `<sealed-test>`; updates ticket hashes; records \
{fmt(counts.get('oracle_test_calls_removed', 0))} removed calls and \
{fmt(counts.get('oracle_test_paths_scrubbed', 0))} scrubbed path occurrences;
3. applies the shared tool profile: canonicalizes `execute` to `bash`,
   `todowrite` to `todo_write`, and `todoread` to `todo_read`; checks that the
   alias schema matches; counts raw ids in `audit.tool_aliases_applied` and
   never merges a stale alias field;
4. scrubs public home paths and secret patterns to `<HOME>`, `<MEGABIT_DATA>`,
   and `<REDACTED>`; sees zero public home paths and zero public secrets;
5. labels every tool result `worked` or `failed` using audit errors and raw
   command exit codes; keeps real error text and the kept malformed b37 call;
6. caps stored tool output at 8,000 characters with head, tail, marker, flags,
   original size, and original hash; records \
{fmt(counts.get('truncated_tool_results', 0))} capped results;
7. adds measured `plan_record` and `selection_records`; detects structured
   plans for {fmt(counts.get('plan_detected', 0))} records; never invents a plan
   or reasoning;
8. updates hashes, finalization, splits, catalogue, ledger, provenance, and
   counts atomically; keeps the same {counts.get('records', 0)} records, four
   pools, and schema version 2;
9. runs strict verification, shape check, docs check, security scan, and unit
   tests before release.

Raw logs and quarantined records are not in the public tree. A public clone can
verify hashes and counts but cannot re-read the removed raw events.

## Quality and safety

- {fmt(by_pool.get('sft', 0))} SFT records have no blocking reason.
- {fmt(by_pool.get('cpt', 0))} CPT records are complete attempts with \
historical environment labels noted in `audit.reasons`.
- {fmt(by_pool.get('quarantine', 0))} quarantine records are held out and stay \
private; their metadata is public.
- {fmt(by_pool.get('research', 0))} research records cover varied runs for \
analysis, including multi-attempt, incomplete, and infrastructure-failed cases.
- All {fmt(counts.get('tool_calls', 0))} exported tool calls have factual
  selection records.
- {fmt(counts.get('reasoning_records', 0))} records have provider reasoning; \
{fmt(counts.get('records', 0) - counts.get('reasoning_records', 0))} say \
`unavailable`.
- {fmt(counts.get('oracle_redacted_records', 0))} records were sealed-test
  redacted; no exported call in any pool reads or runs a seeded test.
- 0 public files carry a home path; 0 carry a secret pattern; 0 public log,
  patch, diff, or hash files are shipped.

## Licences and provenance

Task source licences by record: {licenses}. Upstream code keeps its own licence;
see `THIRD_PARTY_NOTICES.md`. Raw internal provider routes and credentials are
not published.

## Reproduce and verify

```bash
python3 verify.py --require-raw
python3 check_shape.py --quiet
python3 scripts/audit_all.py --report audit_report.json
python3 scripts/docs_check.py --quiet
python3 scripts/scrub_public.py --quiet
python3 -m unittest discover -s tests -v
```

A policy rebuild uses a dry run first, then a backup:

```bash
python3 scripts/rebuild_records.py
python3 scripts/rebuild_records.py --apply
python3 scripts/render_docs.py --write
```

The rebuild script keeps schema version 2 and the same {counts.get('records', 0)}
records. It never drops a record or a raw corrupt call. `scripts/audit_all.py` is
the release gate; it exits nonzero if any hard check or doc count fails.
"""

    split_rows = []
    for pool in ("sft", "cpt", "research", "quarantine"):
        doc = splits[pool]
        split_rows.append(
            f"| `{pool}.json` | {fmt(doc.get('count', 0))} | "
            f"{fmt(doc.get('tool_calls', 0))} | {fmt(doc.get('messages', 0))} | "
            f"{POOL_USE[pool]} |")
    splits_readme = f"""# Splits

Four files. Every attempt record appears in exactly one pool.

| File | Records | Tool calls | Messages | Use |
|---|---:|---:|---:|---|
{chr(10).join(split_rows)}

Each row carries `record_id`, `attempt_index`, `use`, `path` (empty for
quarantine), `private_path`, `sha256`, `bytes`, `messages`, `tool_calls`,
`outcome`, and `reasons`. The `private_path` is inside the ignored `private/`
tree and is not part of a public clone. Check the digest in `catalog.json`
before loading a record.

Policy version {policy} adds canonical tool names, capped tool output with
flags, factual tool outcomes, plan and selection records, public path scrubbing,
sealed-test redaction, and measured audit counts. Run
`python3 scripts/audit_all.py --quiet` for the full gate.
"""

    grouped: dict[tuple[str, str, str], set[str]] = {}
    for ep, info in provenance.items():
        key = (str(info.get("repo_name") or "unknown"),
               str(info.get("repo_url") or ""),
               str(info.get("license_spdx") or "unknown"))
        grouped.setdefault(key, set()).add(str(ep))
    record_counts: Counter[str] = Counter()
    for row in catalog.get("records") or []:
        ep = str(row.get("record_id") or "").split(":")[0]
        info = provenance.get(ep) or {}
        key = (str(info.get("repo_name") or "unknown"),
               str(info.get("repo_url") or ""),
               str(info.get("license_spdx") or "unknown"))
        record_counts[key] += 1
    notice_parts = [
        "# Third-Party Notices",
        "",
        "This file records the upstream repositories and recorded SPDX licenses",
        f"for the {counts.get('episodes', 0)} episodes and "
        f"{counts.get('records', 0)} attempt records in this corpus. It covers",
        "notice disclosure only; no upstream source code is redistributed by this",
        "file. The license texts of the upstream projects remain available from",
        "the repositories linked below.",
        "",
        "Counts are derived from each episode's sample provenance",
        "(`provenance.json` and `provenance.license_spdx` in each record).",
        "",
    ]
    for (name, url, license_name), episodes in sorted(grouped.items()):
        notice_parts.extend([
            f"## {name} - {license_name}",
            "",
        ])
        if url.startswith("https://") or url.startswith("http://"):
            notice_parts.append(f"- Source: {url}")
        else:
            notice_parts.append(
                "- Source: local repository snapshot (remote URL not recorded; "
                f"repo id `{name}`)")
        notice_parts.append(
            f"- Episodes in this corpus: {len(episodes)}")
        notice_parts.append(
            f"- Records in this corpus: {record_counts[(name, url, license_name)]}")
        notice_parts.append(
            "- Episode ids: " + ", ".join(sorted(episodes)))
        notice_parts.append("")
    notice_parts.extend([
        "## Note",
        "",
        "Upstream source code remains under its original license. The corpus",
        "packaging is MIT (see LICENSE). This notice file does not grant",
        "additional rights to the upstream works.",
        "",
    ])
    notices = "\n".join(notice_parts)

    return {
        "README.md": readme,
        "DATA_CARD.md": data_card,
        "THIRD_PARTY_NOTICES.md": notices,
        "splits/README.md": splits_readme,
    }


def write_docs(root: Path) -> list[str]:
    written: list[str] = []
    for rel, text in render(root).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        old = path.read_text(encoding="utf-8") if path.is_file() else None
        if old != text:
            path.write_text(text, encoding="utf-8")
            written.append(rel)
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(ROOT))
    ap.add_argument("--write", action="store_true",
                    help="write the rendered docs (default: check only)")
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    rendered = render(root)
    if args.write:
        written = write_docs(root)
        print(json.dumps({"written": written}, indent=2))
        return 0
    stale = [rel for rel, text in rendered.items()
             if not (root / rel).is_file()
             or (root / rel).read_text(encoding="utf-8") != text]
    if stale:
        for rel in stale:
            print(f"FAIL: {rel} is stale; run scripts/render_docs.py --write",
                  file=sys.stderr)
        return 1
    print(json.dumps({"docs": "ok"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
