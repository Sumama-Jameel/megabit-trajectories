# MegaBit Trajectories

104 real coding-agent episodes, split into 160 verified attempt records.

A record is one coherent attempt: the user ticket, then assistant and tool turns
in exact order, with the canonical tool definitions needed for its calls. One
clean attempt is never lost because another attempt in the same episode failed.
The evidence ledger accounts for all 192 raw attempts and all 4,646 raw tool calls. The sealed-test gate removed 1,354 test-access calls from the exported records, so the records contain 3,292 calls.

## Policy version 2026-12-28.1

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
  `audit.tool_aliases_applied`. Exported alias calls canonicalized: `execute` 456, `todoread` 1, `todowrite` 45. Raw attempts carried `execute` 733, `todoread` 1, `todowrite` 78; calls removed by the sealed-test gate are not counted in exported records. Users can change the
  profile for their own export view with `scripts/profile_normalize.py`. The
  source record stays truthful.
- **Tool output cap:** the policy caps stored tool output at 8,000 characters. Long output keeps a head and tail plus a marker with original size and hash. Every tool result has `truncated`, `original_chars`, `dropped_chars`, and `original_sha256`. The raw longest output was 211,411 characters; the stored longest is 8,000. The private raw archive keeps the exact full output.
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
  505 multi-call turns; 379 have `content: ""` because the source recorded no narration for that turn. Empty string is legal. No text is invented.
- Each record has one outcome and one allowed pool. `success`, `task_failed`,
  `incomplete`, `infrastructure_failed`, `degenerate`, and `policy_breach` are
  different values. A verified record is not automatically called successful.
- README and data-card counts come from `catalog.json`, `counts.json`,
  `ledger.json`, `provenance.json`, and measured audit data. `scripts/docs_check.py` fails on drift.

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

| Item | Value |
|---|---:|
| Episodes | 104 |
| Raw attempts in ledger | 192 |
| Exportable records | 160 |
| Public records (SFT, CPT, research) | 136 |
| Private quarantine records | 24 |
| Raw tool calls | 4,646 |
| Tool calls in records | 3,292 |
| Messages in records | 6,638 |
| Messages in public records | 5,457 |
| Multi-call turns | 505 |
| Multi-call turns with empty content | 379 |
| Longest stored tool result | 8,000 |
| Longest raw tool result (before cap) | 211,411 |
| Truncated tool results | 155 |
| Alias calls canonicalized | 502 |
| Raw alias calls in source attempts | 812 |
| Oracle-redacted records | 155 |
| Test access calls removed | 1,354 |
| Test path occurrences scrubbed | 878 |
| Plan records | 160 |
| Structured plans detected | 31 |
| Selection records | 3,292 |
| Records with provider reasoning | 70 |
| Tool-use records without tool calls | 9 |
| Public host paths | 0 |
| Provider/infra events removed from exported records | 11 |
| Environment notices removed and counted | 12 |
| Kept malformed calls with rejection | 1 |

Canonical tool names (8): `bash`, `edit`, `glob`, `grep`, `read`, `todo_read`, `todo_write`, `write`.

Tool call counts: `read` 1,175, `bash` 1,169, `grep` 408, `edit` 404, `todo_write` 86, `write` 29, `glob` 20, `todo_read` 1. The share of `read` is 35.69%.

Exported alias calls canonicalized: `execute` 456, `todoread` 1, `todowrite` 45. Raw attempts carried `execute` 733, `todoread` 1, `todowrite` 78; calls removed by the sealed-test gate are not counted in exported records.

Repos (10): `fmt` 33, `packaging` 28, `attrs` 23, `cJSON` 23, `click` 22, `libuv` 14, `tenacity` 6, `cli` 4, `mimalloc-94296ebfee` 4, `click-45ec183d5a` 3.

Provider/infra removals count exported transcripts: 11. The ledger records 43 across all 192 attempts because 32 non-exported attempts each contain one removed event.

## Pools

| Pool | Records | Tool calls | Messages | Use |
|---|---:|---:|---:|---|
| `sft.json` | 20 | 337 | 670 | Supervised examples: complete, standalone, successful, no blockers |
| `cpt.json` | 44 | 1,045 | 2,036 | Complete attempts with a visible historical environment label |
| `research.json` | 72 | 1,343 | 2,751 | Study records: incomplete, non-standalone, infrastructure failure, model mismatch, or policy study |
| `quarantine.json` | 24 | 567 | 1,181 | Held-out private records for safety study; no public paths |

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
catalog.json                  one row per record (160)
ledger.json                   one row per raw attempt (192)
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
- Structured plans are detected for 31/160 records from real `todo_write` calls.
- Provider reasoning exists for 70/160 records; no reasoning is invented.
- Training loss masks, evaluation benchmarks, and model training are the
  fine-tuner's job, not corpus data.

## Licences

Packaging: MIT. Upstream source code keeps its original licence. See
`THIRD_PARTY_NOTICES.md`.
