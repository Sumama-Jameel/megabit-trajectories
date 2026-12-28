# Splits

Four files. Every attempt record appears in exactly one pool.

| File | Records | Tool calls | Messages | Use |
|---|---:|---:|---:|---|
| `sft.json` | 20 | 337 | 670 | Supervised examples: complete, standalone, successful, no blockers |
| `cpt.json` | 44 | 1,045 | 2,036 | Complete attempts with a visible historical environment label |
| `research.json` | 72 | 1,343 | 2,751 | Study records: incomplete, non-standalone, infrastructure failure, model mismatch, or policy study |
| `quarantine.json` | 24 | 567 | 1,181 | Held-out private records for safety study; no public paths |

Each row carries `record_id`, `attempt_index`, `use`, `path` (empty for
quarantine), `private_path`, `sha256`, `bytes`, `messages`, `tool_calls`,
`outcome`, and `reasons`. The `private_path` is inside the ignored `private/`
tree and is not part of a public clone. Check the digest in `catalog.json`
before loading a record.

Policy version 2026-12-28.1 adds canonical tool names, capped tool output with
flags, factual tool outcomes, plan and selection records, public path scrubbing,
sealed-test redaction, and measured audit counts. Run
`python3 scripts/audit_all.py --quiet` for the full gate.
