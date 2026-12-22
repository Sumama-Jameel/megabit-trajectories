# MegaBit Trajectories

Version 2. 76 real coding-agent episodes, split into 91 verified attempt records.

A record is one coherent attempt: the user ticket, then assistant and tool turns
in exact order, with the tool definitions needed for its calls. One clean attempt
is never lost because another attempt in the same episode failed. The evidence
ledger accounts for every one of the 108 raw attempts and all 2,994 tool calls.

## What changed in version 2

- One record is one attempt. No two attempts are joined into a smooth transcript.
- The model-visible stream is exact after the ticket. Hidden harness notices and
  provider/transport failures are removed and counted in `audit`.
- Tool names and arguments are preserved exactly. `execute` stays `execute`;
  `todowrite` stays `todowrite`. No alias map rewrites them.
- The exporter never truncates a tool result. The longest recorded tool output
  is 211,411 characters. The model sees the complete text.
- Malformed model calls stay in the record with `arguments_raw` and
  `parse_status: "error"`, beside their exact rejection result.
- Each record has one outcome and one allowed pool. `success`, `task_failed`,
  `incomplete`, `infrastructure_failed`, `degenerate`, and `policy_breach` are
  different values. A verified record is not automatically called successful.
- Raw logs, quarantined records, internal provider routes, and pipeline files
  are not in the public tree. Raw evidence lives in the ignored `private/` tree;
  a public clone has model-visible records and their hashes. A full raw audit
  needs the private archive.
- README and data-card counts come from `catalog.json`, `counts.json`, and
  `ledger.json`.

## Get started

```bash
git clone https://github.com/Sumama-Jameel/megabit-trajectories.git
cd megabit-trajectories
python3 verify.py --quiet
python3 check_shape.py --quiet
```

Load a pool, not a directory listing:

```python
import json

plan = json.load(open("splits/sft.json"))
row = plan["records"][0]
record = json.loads(open(row["path"]).read())
print(record["id"], record["audit"]["outcome"], record["provenance"]["model_family"])
print(len(record["messages"]), "messages,", len(record["tools"]), "tools")
```

## Composition

| Item | Value |
|---|---:|
| Episodes | 76 |
| Raw attempts in ledger | 108 |
| Exportable records | 91 |
| Public records (SFT, CPT, research) | 71 |
| Private quarantine records | 18 |
| Raw tool calls | 2,994 |
| Tool calls in records | 2,994 |
| Messages in records | 5,488 |
| Messages in public records | 4,077 |
| Longest tool result (not truncated) | 211,411 chars |
| Tool names observed | `bash`, `read`, `edit`, `grep`, `execute`, `todo_write`, `todowrite`, `write`, `glob`, `todoread` |
| Provider/infra events removed from transcripts | 21 |
| Harness notices removed and counted | 9 |
| Kept malformed calls with rejection | 1 |

## Pools

| Pool | Records | Tool calls | Messages | Use |
|---|---:|---:|---:|---|
| `sft.json` | 19 | 460 | 835 | Supervised examples: complete, standalone, successful, no blockers |
| `cpt.json` | 43 | 1,570 | 2,842 | Complete attempts with a visible historical environment label |
| `research.json` | 9 | 214 | 400 | Incomplete, non-standalone, infrastructure-failed, or policy-breach study records |
| `quarantine.json` | 20 | 750 | 1,411 | Held-out private records for safety study; no public paths |

Each record appears in one pool only. `cpt` records can carry
`legacy_briefing_policy`, `harness_tmp_blocked`, or `harness_nonexistent_tool`
because they are historical raw sessions. They are excluded from SFT. New engine
runs no longer emit those prompt defects.

Quarantine records are stored in the ignored `private/quarantine/` tree. The
public split has their ids, hashes, counts, outcomes, and reason codes, but no
public path. The public clone can verify the metadata; the private archive can
verify the files.

## Record shape

Each record is one JSON object with:

- `schema_version`, `policy_version`, `id`, `episode_id`, `attempt_index`
- `messages`: user ticket first; no system message; assistant turns with
  `content`, optional `reasoning_content`, and optional nested `tool_calls`
  (`id`, `type: "function"`, `function.name`, `function.arguments`); tool turns
  with `tool_call_id`, `name`, and exact `content`
- `tools`: exact function-call schemas covering every call name in the record
- `provenance`: repository, licence, commits, task fingerprint, public model
  family (never an internal route)
- `source`: raw hash, event range, raw event total, ticket hash
- `audit`: integrity, outcome, pool, reasons, test result, call counts, removed
  hidden-event counts, and per-result diagnostics

`RECORD_SCHEMA.json` is the machine-readable contract. `verify.py` checks it on
every record.

## Files

```
catalog.json                  one row per record (91)
ledger.json                   one row per raw attempt (108)
counts.json                   generated totals
splits/                       sft, cpt, research, quarantine
RECORD_SCHEMA.json            record and audit contract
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
convert_formats.py            format conversion helper
```

## Verify

```bash
python3 verify.py --quiet
python3 verify.py --require-raw   # when the private raw archive is present
python3 check_shape.py --quiet
```

The verifier checks every record, hash, byte count, source range, split row,
catalogue row, count, and ledger entry. It checks that every raw tool call is
accounted for once and that no training record carries a blocking reason. It
does not re-run the sandbox or re-execute the task tests.

## Limits

- Most episodes are Python; five are libuv (C). No frontend or infrastructure.
- The tools are unevenly used. Add other data if you need balance.
- The ticket seeds are near-spec and public upstream fixes exist. This is
  training and research data, not a contamination-free benchmark.
- The 19 SFT records are a small clean set. Use them as a quality component,
  not as a whole training plan.
- Historical CPT records contain old environment labels. Read `audit.reasons`.
- This release fixes the public tree. The earlier Git history still contains
  version-1 artifacts until an owner-approved history replacement is done.

## Licences

Packaging: MIT. Upstream source code keeps its original licence. See
`THIRD_PARTY_NOTICES.md`.
