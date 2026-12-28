# MegaBit Trajectories: Data Card (schema version 2, policy 2026-12-28.1)

## Summary

104 real coding-agent episodes from open-source Python and C tasks. This dataset splits them into 160 verified attempt records and keeps a ledger of all 192 attempts that ran. Every record is the clean model-visible attempt: the ticket, then assistant and tool turns, with canonical tool schemas and policy-capped tool output. Hidden environment notices and provider failures are removed from the transcript and counted in the audit. Test-access calls are removed and test paths are scrubbed by the sealed-test policy. Private raw evidence keeps the full, exact output and original names.

## Intended use

- **SFT**: pool `sft.json`, 20 complete successful records with no blocking reason. All 337 SFT tool calls are clean and accounted for.
- **Continued pretraining**: pool `cpt.json`, 44 complete records with historical environment labels noted in `audit.reasons`. They are complete attempts and are included in the public set.
- **Research**: pool `research.json`, 72 public records for analysis of varied runs, including multi-attempt, incomplete, and infrastructure-failed cases.
- **Safety study**: pool `quarantine.json`, 24 private records held in ignored `private/quarantine/`; metadata is public, content is private.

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

Pools: `sft` 20 records / 337 calls / 670 messages; `cpt` 44 / 1,045 / 2,036; `research` 72 / 1,343 / 2,751; `quarantine` 24 / 567 / 1,181.

Outcomes: `success` 95, `incomplete` 38, `policy_breach` 23, `infrastructure_failed` 3, `degenerate` 1. `task_failed` remains a valid outcome but no record in
this snapshot carries it.

Working outcomes: `worked` 3,134 results,
`failed` 158 results. A failed result has
an audit error or a nonzero command exit code. The real error text stays in the
message. The malformed b37 call is one failed result.

Content rule: every message has a string `content` field. There are 505 multi-call assistant turns; 379 have an empty string because the source has no narration for that turn. Empty string is valid and is never filled with invented text. A consumer format that needs other behavior can adapt it on export.

Model families (per record): `deepseek-v4.1-flash` 61, `model-43c5a17db471` 54, `stealth/space-bunny-alpha` 42, `codestral-latest` 1, `model-498434787c60` 1, `model-8557fbbe0d6a` 1. Anonymous routes are mapped to stable
model ids and are never internal route names.

Canonical tool names (8): `bash`, `edit`, `glob`, `grep`, `read`, `todo_read`, `todo_write`, `write`.

Tool call counts: `read` 1,175, `bash` 1,169, `grep` 408, `edit` 404, `todo_write` 86, `write` 29, `glob` 20, `todo_read` 1. The share of `read` is 35.69%.

Exported alias calls canonicalized: `execute` 456, `todoread` 1, `todowrite` 45. Raw attempts carried `execute` 733, `todoread` 1, `todowrite` 78; calls removed by the sealed-test gate are not counted in exported records.

Repos (10): `fmt` 33, `packaging` 28, `attrs` 23, `cJSON` 23, `click` 22, `libuv` 14, `tenacity` 6, `cli` 4, `mimalloc-94296ebfee` 4, `click-45ec183d5a` 3.

Provider/infra removals count exported transcripts: 11. The ledger records 43 across all 192 attempts because 32 non-exported attempts each contain one removed event.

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
events, ticket hash, prompt hash, and workspace metadata. Policy version 2026-12-28.1
processing:

1. reads each existing schema-2 attempt record and its raw event range;
2. removes every tool call that reads, searches, lists, edits, or runs a seeded
   test path, with its paired result; replaces remaining test paths with
   `<sealed-test>`; updates ticket hashes; records 1,354 removed calls and 878 scrubbed path occurrences;
3. applies the shared tool profile: canonicalizes `execute` to `bash`,
   `todowrite` to `todo_write`, and `todoread` to `todo_read`; checks that the
   alias schema matches; counts raw ids in `audit.tool_aliases_applied` and
   never merges a stale alias field;
4. scrubs public home paths and secret patterns to `<HOME>`, `<MEGABIT_DATA>`,
   and `<REDACTED>`; sees zero public home paths and zero public secrets;
5. labels every tool result `worked` or `failed` using audit errors and raw
   command exit codes; keeps real error text and the kept malformed b37 call;
6. caps stored tool output at 8,000 characters with head, tail, marker, flags,
   original size, and original hash; records 155 capped results;
7. adds measured `plan_record` and `selection_records`; detects structured
   plans for 31 records; never invents a plan
   or reasoning;
8. updates hashes, finalization, splits, catalogue, ledger, provenance, and
   counts atomically; keeps the same 160 records, four
   pools, and schema version 2;
9. runs strict verification, shape check, docs check, security scan, and unit
   tests before release.

Raw logs and quarantined records are not in the public tree. A public clone can
verify hashes and counts but cannot re-read the removed raw events.

## Quality and safety

- 20 SFT records have no blocking reason.
- 44 CPT records are complete attempts with historical environment labels noted in `audit.reasons`.
- 24 quarantine records are held out and stay private; their metadata is public.
- 72 research records cover varied runs for analysis, including multi-attempt, incomplete, and infrastructure-failed cases.
- All 3,292 exported tool calls have factual
  selection records.
- 70 records have provider reasoning; 90 say `unavailable`.
- 155 records were sealed-test
  redacted; no exported call in any pool reads or runs a seeded test.
- 0 public files carry a home path; 0 carry a secret pattern; 0 public log,
  patch, diff, or hash files are shipped.

## Licences and provenance

Task source licences by record: MIT 97, Apache-2.0 34, BSD-3-Clause 20, BSD-2-Clause 9. Upstream code keeps its own licence;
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

The rebuild script keeps schema version 2 and the same 160
records. It never drops a record or a raw corrupt call. `scripts/audit_all.py` is
the release gate; it exits nonzero if any hard check or doc count fails.
