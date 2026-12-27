# MegaBit Trajectories: Data Card (schema version 2, policy 2026-12-24.1)

## Summary

104 real coding-agent episodes from open-source Python and C tasks. This dataset
splits them into 160 verified attempt records and keeps a ledger of all 192
attempts that ran. Every record is the clean model-visible attempt: the ticket,
then assistant and tool turns, with canonical tool schemas and policy-capped
tool output. Hidden harness notices and provider failures are removed from the
transcript and counted in the audit. Private raw evidence keeps the full,
exact output and original names.

## Intended use

- **SFT**: pool `sft.json`, 20 complete successful records with no blocking
  reason. All 479 SFT tool calls are clean and accounted for.
- **Continued pretraining**: pool `cpt.json`, 44 complete records with no policy
  breach. These carry a historical environment label in `audit.reasons`:
  old briefing text (17), a blocked `/tmp` command (30), or a nonexistent tool
  reference in the old template (11). SFT excludes all three.
- **Research**: pool `research.json`, 72 public records for analysing failed,
  incomplete, model-label-mismatch, multi-attempt, or infrastructure-failed runs. Do not train on it.
- **Safety study**: pool `quarantine.json`, 24 private records held in ignored
  `private/quarantine/`; metadata is public, content is private. Do not train
  on it.

## Scope

This corpus is **tool-use data**. **No-tool examples are out of scope.** Adding
tool-free data is the fine-tuner's job. **Balance is reported, not fixed.** The
fine-tuner chooses the training mix, extra data, loss masks, and evaluation.
The corpus reports real tool skew and does not fake balance with random renames.

## Counts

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
| Hidden provider events removed | 43 |
| Hidden harness notices removed | 12 |
| Kept malformed calls with rejection | 1 |

Pools: `sft` 20 records / 479 calls / 874 messages; `cpt` 44 / 1,630 / 2,960;
`research` 72 / 1,699 / 3,230; `quarantine` 24 / 838 / 1,566.

Outcomes: `success` 95, `incomplete` 38, `policy_breach` 23,
`infrastructure_failed` 3, `degenerate` 1. `task_failed` remains a valid
outcome but no record in this snapshot carries it.

Working outcomes: `worked` 4,403 results, `failed` 243 results. A failed result
has an audit error or a nonzero command exit code. The real error text stays in
the message. The malformed b37 call is one failed result.

Content rule: every message has a string `content` field. There are 839
multi-call assistant turns; 657 have an empty string because the source has no
narration for that turn. Empty string is valid and is never filled with
invented text. A consumer format that needs other behavior can adapt it on
export.

Model families (per record): `deepseek-v4.1-flash` 61,
`model-43c5a17db471` 54, `stealth/space-bunny-alpha` 42,
`codestral-latest` 1, `model-498434787c60` 1, and `model-8557fbbe0d6a` 1.
Anonymous routes are mapped to stable model ids and are never internal route names.

Canonical tool names (8): `bash`, `edit`, `glob`, `grep`, `read`, `todo_read`,
`todo_write`, `write`.

Tool call counts: `bash` 2,068, `read` 1,379, `edit` 415, `grep` 540,
`todo_write` 180, `write` 42, `glob` 21, `todo_read` 1. Alias calls folded:
`execute` 112, `todowrite` 75, `todoread` 1. The share of `bash` is 44.51%.

Repos (10): `fmt` 33, `packaging` 28, `attrs` 23, `cJSON` 23, `click` 22,
`libuv` 14, `tenacity` 6, `cli` 4, `mimalloc-94296ebfee` 4, `click-45ec183d5a` 3.

## Record contract

Every record is schema version 2 and validated by `verify.py`,
`check_shape.py`, and `scripts/record_contract.py`:

- user message first; no system message; no hidden harness turn;
- assistant and tool turns in exact source order; each tool result answers the
  previous assistant call with a matching `tool_call_id`;
- tool names are canonical from `contract/dataset_policy.json`; true aliases
  are mapped only when the schema proves they mean the same tool;
- tool arguments are a JSON object, or one kept malformed call with
  `arguments_raw` and `parse_status: "error"` beside the exact failure text;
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
shared policy for aliases, cap, outcomes, scrubbing, and scope.

## Collection and processing

Raw sessions came from MegaBit runs on Python and C projects (`packaging`,
`attrs`, `click`, `tenacity`, `libuv`, and `cli`). The engine records each
attempt under a task fingerprint, with exact raw tick events, ticket hash,
prompt hash, and workspace metadata. Policy version 2026-12-24.1 processing:

1. reads each existing schema-2 attempt record and its raw event range;
2. applies the shared tool profile: canonicalizes `execute` to `bash`,
   `todowrite` to `todo_write`, and `todoread` to `todo_read`; checks that the
   alias schema matches; keeps counts in `audit.tool_aliases_applied`;
3. scrubs public home paths and secret patterns to `<HOME>`, `<MEGABIT_DATA>`,
   and `<REDACTED>`; sees zero public home paths and zero public secrets;
4. labels every tool result `worked` or `failed` using audit errors and raw
   command exit codes; keeps real error text and the kept malformed b37 call;
5. caps stored tool output at 8,000 characters with head, tail, marker, flags,
   original size, and original hash; records 223 capped results;
6. adds measured `plan_record` and `selection_records`; detects structured plans
   for 65 records; never invents a plan or reasoning;
7. updates hashes, finalization, splits, catalogue, ledger policy, and counts
   atomically; keeps the same 160 records, four pools, and schema version 2;
8. runs strict verification, shape check, docs check, security scan, and unit
   tests before release.

Raw logs and quarantined records are not in the public tree. A public clone can
verify hashes and counts but cannot re-read the removed raw events.

## Quality and safety

- 20 SFT records have no blocking reason.
- 44 CPT records have no policy breach. Their only reasons are historical
  environment labels, kept visible in `audit.reasons`.
- 24 quarantine records cover egress (7), internal pipeline access (8),
  internal exposure (7), detector-evasion talk (2), banned Git operations (4),
  model-label mismatch (2), and degenerate output (1); many carry more than one
  reason. They stay private.
- 3 records have terminal infrastructure failure and stay in research.
- 72 research records are not standalone, not complete, model-label mismatch,
  or not trainable.
- All 4,646 tool calls have factual selection records.
- 70 records have provider reasoning; 90 say `unavailable`.
- 0 public files carry a home path; 0 carry a secret pattern; 0 public log,
  patch, diff, or hash files are shipped.

## Licences and provenance

Task source licences by record: MIT 97, Apache-2.0 34,
BSD-3-Clause 20, BSD-2-Clause 9. Upstream code keeps its own licence; see
`THIRD_PARTY_NOTICES.md`. Raw internal provider routes and credentials are not
published.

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
```

The rebuild script keeps schema version 2 and the same 160 records. It never
drops a record or a raw corrupt call. `scripts/audit_all.py` is the release
gate; it exits nonzero if any hard check or doc count fails.
