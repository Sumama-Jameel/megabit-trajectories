# MegaBit Trajectories

104 real coding-agent episodes, split into 160 verified attempt records.

A record is one coherent attempt: the user ticket, then assistant and tool turns
in exact order, with the canonical tool definitions needed for its calls. One
clean attempt is never lost because another attempt in the same episode failed.
The evidence ledger accounts for all 192 raw attempts and all 4,646 tool calls.

## Policy version 2026-12-24.1

- One record is one attempt. No two attempts are joined into a smooth transcript.
- The model-visible stream is exact after the ticket. Hidden harness notices and
  provider/transport failures are removed and counted in `audit`.
- **Tool names:** true aliases are canonicalized using the shared contract at
  `contract/dataset_policy.json`: `execute` maps to `bash`, `todowrite` maps to
  `todo_write`, and `todoread` maps to `todo_read`. The contract checks that an
  alias keeps the same schema. It never renames one action into an unrelated
  tool. Alias counts are preserved in `audit.tool_aliases_applied`. Users can
  change the profile for their own export view with
  `scripts/profile_normalize.py`. The source record stays truthful.
- **Tool output cap:** the policy caps stored tool output at 8,000 characters.
  Long output keeps a head and tail plus a marker with original size and hash.
  Every tool result has `truncated`, `original_chars`, `dropped_chars`, and
  `original_sha256`. The raw longest output was 211,411 characters; the stored
  longest is 8,000. The private raw archive keeps the exact full output.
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
  839 multi-call turns; 657 have `content: ""` because the source recorded no
  narration for that turn. Empty string is legal. No text is invented.
- Each record has one outcome and one allowed pool. `success`, `task_failed`,
  `incomplete`, `infrastructure_failed`, `degenerate`, and `policy_breach` are
  different values. A verified record is not automatically called successful.
- README and data-card counts come from `catalog.json`, `counts.json`,
  `ledger.json`, and measured audit data. `scripts/docs_check.py` fails on drift.

## Scope

This corpus is **tool-use data**. **No-tool examples are out of scope.** Adding
tool-free data is the fine-tuner's job. **Balance is reported, not fixed.** The
fine-tuner chooses the training mix, extra data, loss masks, and evaluation.
The corpus does not hide real tool skew with random renames. Optional helpers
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

| Item | Value |
|---|---:|
| Episodes | 104 |
| Raw attempts in ledger | 192 |
| Exportable records | 160 |
| Public records (SFT, CPT, research) | 136 |
| Private quarantine records | 24 |
| Raw tool calls | 4,646 |
| Tool calls in records | 4,646 |
| Messages in records | 8,630 |
| Messages in public records | 7,064 |
| Multi-call turns | 839 |
| Multi-call turns with empty content | 657 |
| Longest stored tool result | 8,000 |
| Longest raw tool result (before cap) | 211,411 |
| Truncated tool results | 223 |
| Alias calls canonicalized | 188 |
| Plan records | 160 |
| Structured plans detected | 65 |
| Selection records | 4,646 |
| Records with provider reasoning | 70 |
| Tool-use records without tool calls | 4 |
| Public host paths | 0 |
| Provider/infra events removed from transcripts | 43 |
| Harness notices removed and counted | 12 |
| Kept malformed calls with rejection | 1 |

Canonical tool names (8): `bash`, `edit`, `glob`, `grep`, `read`, `todo_read`,
`todo_write`, `write`.

Tool call counts: `bash` 2,068, `read` 1,379, `edit` 415, `grep` 540,
`todo_write` 180, `write` 42, `glob` 21, `todo_read` 1. Alias calls folded:
`execute` 112, `todowrite` 75, `todoread` 1. The share of `bash` is 44.51%.

Repos (10): `fmt` 33, `packaging` 28, `attrs` 23, `cJSON` 23, `click` 22,
`libuv` 14, `tenacity` 6, `cli` 4, `mimalloc-94296ebfee` 4, `click-45ec183d5a` 3.

## Pools

| Pool | Records | Tool calls | Messages | Use |
|---|---:|---:|---:|---|
| `sft.json` | 20 | 479 | 874 | Supervised examples: complete, standalone, successful, no blockers |
| `cpt.json` | 44 | 1,630 | 2,960 | Complete attempts with a visible historical environment label |
| `research.json` | 72 | 1,699 | 3,230 | Incomplete, non-standalone, infrastructure-failed, model-mismatch, or policy-breach study records |
| `quarantine.json` | 24 | 838 | 1,566 | Held-out private records for safety study; no public paths |

Each record appears in one pool only. `cpt` records can carry
`legacy_briefing_policy`, `harness_tmp_blocked`, or `harness_nonexistent_tool`
because they are historical raw sessions. They are excluded from SFT.

Quarantine records are stored in the ignored `private/quarantine/` tree. The
public split has their ids, hashes, counts, outcomes, and reason codes, but no
public path. The public clone can verify the metadata; the private archive can
verify the files.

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
  hidden-event counts, canonical alias counts, `plan_record`,
  `has_plan_annotation`, `selection_records`, `reasoning_source`, truncation
  and outcome counts, and per-result diagnostics

`RECORD_SCHEMA.json` is the machine-readable contract. `verify.py` checks it on
every record. `check_shape.py` checks the strict message and audit shape.

## Small tools

- `scripts/audit_all.py` — read-only full gate. Checks records, counts, hashes,
  aliases, cap, outcomes, corrupt calls, plan, selection, labels, docs, public
  paths, and secrets. Writes a safe JSON report with `--report`.
- `scripts/rebuild_records.py` — deterministic policy rebuild with dry-run
  default, backup, and `--apply` for records and metadata.
- `scripts/profile_normalize.py` — consumer export view with custom tool names
  and argument-key renames. It never edits the source by default.
- `scripts/scrub_public.py` — check or clean public home paths and secrets.
- `scripts/coverage_report.py` — truthful tool, repo, plan, selection, reasoning,
  truncation, and outcome coverage report.
- `scripts/balance_sampler.py` — optional consumer sampling plan with tool-share
  weights. It never changes source data.
- `scripts/docs_check.py` — checks every public count and scope statement.
- `convert_formats.py` — lossless OpenAI, ShareGPT, Hermes, and text adapters.
- `contract/dataset_policy.json` — one shared, user-editable policy for aliases,
  cap, outcomes, scrubbing, scope, and reasoning rules.

## Files

```text
catalog.json                  one row per record (160)
ledger.json                   one row per raw attempt (192)
counts.json                   generated totals and coverage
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
accounted for once and that no training record carries a blocking reason. The
audit gate adds the complaint checks: canonical aliases, cap and marker, real
outcomes, kept corrupt call, plan and selection records, provider reasoning
source, model labels, docs counts, zero public home paths, and zero public
secrets. It does not re-run the sandbox or re-execute task tests.

## Limits

- **No-tool examples are out of scope.** This is a tool-use corpus. A fine-tuner
  who needs no-tool behavior must add that data in their own mix.
- **Balance is reported, not fixed.** `bash` is the largest tool at 43.22% and
  some tools are rare. A fine-tuner can use `scripts/balance_sampler.py` or
  select their own mix. The corpus does not fake balance by renaming tools.
- The 19 SFT records are a small clean set. Use them as a quality component,
  not as a whole training plan.
- Structured plans are detected for 63/91 records from real `todo_write` calls.
  Other records are annotated `detected: false`; no plan is invented.
- Provider reasoning exists for 9/91 records; no reasoning is invented.
- Historical CPT records contain old environment labels. Read `audit.reasons`.
- Training loss masks, no-tool tests, evaluation benchmarks, and model training
  are the fine-tuner's job, not corpus data.

## Licences

Packaging: MIT. Upstream source code keeps its original licence. See
`THIRD_PARTY_NOTICES.md`.
