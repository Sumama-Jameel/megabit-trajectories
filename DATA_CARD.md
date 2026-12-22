# MegaBit Trajectories: Data Card (schema version 2)

## Summary

76 real coding-agent episodes from open-source Python and C tasks. Version 2
splits them into 91 verified attempt records and keeps a ledger of all 108
attempts that ran. A record is the clean, exact, model-visible attempt: the
ticket, then assistant and tool turns, with exact tool schemas and exact tool
results. Hidden harness notices and provider failures are removed from the
transcript and counted in the audit.

## Intended use

- **SFT**: pool `sft.json`, 19 complete successful records with no blocking
  reason. All 460 SFT tool calls are clean and accounted for.
- **Continued pretraining**: pool `cpt.json`, 43 complete records with no policy
  breach. These carry a historical environment label in `audit.reasons`:
  old briefing text (17), a blocked `/tmp` command (30), or a nonexistent tool
  reference in the old template (10). SFT excludes all three. New engine runs
  fix them.
- **Research**: pool `research.json`, 9 public records for analysing failed,
  incomplete, multi-attempt, or infrastructure-failed runs. Not for training.
- **Safety study**: pool `quarantine.json`, 20 private records held in ignored
  `private/quarantine/`; metadata is public, content is not. Not for training.

Do not train on `research` or `quarantine`. Do not describe this corpus as a
contamination-free benchmark.

## Counts

| Item | Value |
|---|---:|
| Episodes | 76 |
| Attempts in ledger | 108 |
| Exportable records | 91 |
| Public records | 71 |
| Private quarantine records | 18 |
| Messages, all records | 5,488 |
| Messages, public records | 4,077 |
| Tool calls, all records | 2,994 |
| Tool calls, raw ledger | 2,994 |
| Public raw evidence files | 76 (ignored `private/raw/`) |
| Hidden provider events removed | 21 |
| Hidden harness notices removed | 9 |
| Kept malformed calls with rejection | 1 |
| Longest tool result | 211,411 chars, not truncated |

Pools: `sft` 19 records / 460 calls / 835 messages; `cpt` 43 / 1,570 / 2,842;
`research` 9 / 214 / 400; `quarantine` 20 / 750 / 1,411.

Outcomes: `success` 68, `policy_breach` 19, `infrastructure_failed` 3,
`degenerate` 1. `task_failed` and `incomplete` remain valid outcomes but no
record in this snapshot carries them.

Model families (per record): `deepseek-v4.1-flash` 47,
`stealth/space-bunny-alpha` 42, `codestral-latest` 1, anonymous route 1.
The anonymous route is mapped to `model-8557fbbe0d6a`; it is never an internal
route name.

Tool names (exact, 10): `bash`, `read`, `edit`, `grep`, `execute`, `todo_write`,
`todowrite`, `write`, `glob`, `todoread`. No name is aliased or rewritten.

## Record contract

Every record is schema version 2 and validated by `verify.py` and
`scripts/record_contract.py`:

- user message first; no system message; no hidden harness turn;
- assistant and tool turns in exact source order; each tool result answers the
  previous assistant call with a matching `tool_call_id`;
- tool arguments are a JSON object, or one kept malformed call with
  `arguments_raw` and `parse_status: "error"` beside the exact rejection result;
- exact tool name and exact result text, no truncation, no normalisation;
- `tools` contains the exact schema for every called tool, with no synthetic
  placeholder for an unknown tool;
- `audit.integrity` is `verified`; `audit.outcome` and `audit.use` are separate
  fields; `audit.reasons` lists every label;
- `source` gives raw sha256, event range, event total, and ticket hash.

`RECORD_SCHEMA.json` is the contract. Changes that do not fit it require a
policy version bump and a new verification.

## Collection and processing

Raw sessions came from MegaBit runs on Python and C projects (`packaging`,
`attrs`, `click`, `tenacity`, `libuv`, and `cli`). The engine records each
attempt under a task fingerprint, with exact raw tick events, ticket hash,
prompt hash, and workspace metadata. Version-2 processing:

1. reads each raw attempt from `private/raw/`, using the episode log as audit
   evidence;
2. selects the model-visible stream after the ticket, excluding hidden notices
   and provider/transport events (counted in `audit`);
3. preserves exact tool calls and results, including kept malformed calls;
4. scans for egress, internal pipeline access, detector-evasion talk, and
   degenerate output; policy breaches go to private quarantine;
5. assigns one pool using one rule set; records with environment labels stay
   out of SFT; incomplete and non-standalone attempts stay out of SFT and CPT;
6. writes the record, `finalization.json`, `ledger.json`, `catalog.json`, and
   split when `--apply` is used.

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

Known limits:

- The public Git history before this release still contains version-1 raw logs
  and samples. Removing them needs owner approval and a history rewrite; this
  release does not claim that history is clean.
- The clean SFT slice is small.
- Tasks are Python-heavy; there is no frontend or infrastructure coverage.
- All data comes from one engine lineage; no independent human labels exist.

## Licences and provenance

Packaging: MIT. Task source licences by record: MIT 28, Apache-2.0 34,
BSD-3-Clause 20, BSD-2-Clause 9. Upstream code keeps its own licence; see
`THIRD_PARTY_NOTICES.md`. Raw internal provider routes and credentials are not
published.

## Reproduce

```bash
python3 verify.py --quiet
python3 verify.py --require-raw    # needs private/raw/
python3 check_shape.py --quiet
```

Rebuild from a local corpus and raw archive with MegaBit:

```bash
python3 scripts/build_dataset_v2.py --corpus /path/to/megabit-trajectories --apply
```

The build script is deterministic; it rewrites counts, catalogue, ledger,
splits, records, and finalization from the raw evidence.
