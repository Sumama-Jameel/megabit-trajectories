# MegaBit Trajectories: Data Card (schema version 2, policy 2026-12-24.1)

## Summary

76 real coding-agent episodes from open-source Python and C tasks. This dataset
splits them into 91 verified attempt records and keeps a ledger of all 108
attempts that ran. Every record is the clean model-visible attempt: the ticket,
then assistant and tool turns, with canonical tool schemas and policy-capped
tool output. Hidden harness notices and provider failures are removed from the
transcript and counted in the audit. Private raw evidence keeps the full,
exact output and original names.

## Intended use

- **SFT**: pool `sft.json`, 19 complete successful records with no blocking
  reason. All 460 SFT tool calls are clean and accounted for.
- **Continued pretraining**: pool `cpt.json`, 43 complete records with no policy
  breach. These carry a historical environment label in `audit.reasons`:
  old briefing text (17), a blocked `/tmp` command (30), or a nonexistent tool
  reference in the old template (10). SFT excludes all three.
- **Research**: pool `research.json`, 9 public records for analysing failed,
  incomplete, multi-attempt, or infrastructure-failed runs. Do not train on it.
- **Safety study**: pool `quarantine.json`, 20 private records held in ignored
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
| Episodes | 76 |
| Raw attempts in ledger | 108 |
| Exportable records | 91 |
| Public records (SFT, CPT, research) | 71 |
| Private quarantine records | 20 |
| Raw tool calls | 2,994 |
| Tool calls in records | 2,994 |
| Messages in records | 5,488 |
| Messages in public records | 4,077 |
| Multi-call turns | 559 |
| Multi-call turns with empty content | 421 |
| Longest stored tool result | 7,993 |
| Longest raw tool result (before cap) | 211,411 |
| Truncated tool results | 170 |
| Alias calls canonicalized | 188 |
| Plan records | 91 |
| Structured plans detected | 63 |
| Selection records | 2,994 |
| Records with provider reasoning | 9 |
| Tool-use records without tool calls | 0 |
| Public host paths | 0 |
| Hidden provider events removed | 21 |
| Hidden harness notices removed | 9 |
| Kept malformed calls with rejection | 1 |

Pools: `sft` 19 records / 460 calls / 835 messages; `cpt` 43 / 1,570 / 2,842;
`research` 9 / 214 / 400; `quarantine` 20 / 750 / 1,411.

Outcomes: `success` 68, `policy_breach` 19, `infrastructure_failed` 3,
`degenerate` 1. `task_failed` and `incomplete` remain valid outcomes but no
record in this snapshot carries them.

Working outcomes: `worked` 2,843 results, `failed` 151 results. A failed result
has an audit error or a nonzero command exit code. The real error text stays in
the message. The malformed b37 call is one failed result.

Content rule: every message has a string `content` field. There are 559
multi-call assistant turns; 421 have an empty string because the source has no
narration for that turn. Empty string is valid and is never filled with
invented text. A consumer format that needs other behavior can adapt it on
export.

Model families (per record): `deepseek-v4.1-flash` 47,
`stealth/space-bunny-alpha` 42, `codestral-latest` 1,
`model-8557fbbe0d6a` 1. The anonymous route is mapped to
`model-8557fbbe0d6a`; it is never an internal route name.

Canonical tool names (8): `bash`, `edit`, `glob`, `grep`, `read`, `todo_read`,
`todo_write`, `write`.

Tool call counts: `bash` 1,294, `read` 891, `edit` 339, `grep` 256,
`todo_write` 177, `write` 32, `glob` 4, `todo_read` 1. Alias calls folded:
`execute` 112, `todowrite` 75, `todoread` 1. The share of `bash` is 43.22%.

Repos (7): `packaging` 28, `attrs` 23, `click` 22, `tenacity` 6, `libuv` 5,
`cli` 4, `click-45ec183d5a` 3.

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
   original size, and original hash; records 170 capped results;
6. adds measured `plan_record` and `selection_records`; detects structured plans
   for 63 records; never invents a plan or reasoning;
7. updates hashes, finalization, splits, catalogue, ledger policy, and counts
   atomically; keeps the same 91 records, four pools, and schema version 2;
8. runs strict verification, shape check, docs check, security scan, and unit
   tests before release.

Raw logs and quarantined records are not in the public tree. A public clone can
verify hashes and counts but cannot re-read the removed raw events.

## Quality and safety

- 19 SFT records have no blocking reason.
- 43 CPT records have no policy breach. Their only reasons are historical
  environment labels, kept visible in `audit.reasons`.
- 20 quarantine records cover egress (7), internal pipeline access (7),
  internal exposure (4), detector-evasion talk (2), banned Git operations (4),
  and degenerate output (1); many carry more than one reason. They stay private.
- 3 records have terminal infrastructure failure and stay in research.
- 9 research records are not standalone, not complete, or not trainable.
- All 2,994 tool calls have factual selection records.
- 9 records have provider reasoning; 82 say `unavailable`.
- 0 public files carry a home path; 0 carry a secret pattern; 0 public log,
  patch, diff, or hash files are shipped.

## Licences and provenance

Packaging: MIT. Task source licences by record: MIT 28, Apache-2.0 34,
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

The rebuild script keeps schema version 2 and the same 91 records. It never
drops a record or a raw corrupt call. `scripts/audit_all.py` is the release
gate; it exits nonzero if any hard check or doc count fails.
