# Splits

Four files. Every attempt record appears in exactly one pool.

| File | Records | Tool calls | Messages | Use |
|---|---:|---:|---:|---|
| `cpt.json` | 43 | 1,570 | 2,842 | complete records with a visible historical environment label |
| `sft.json` | 19 | 460 | 835 | complete, standalone, successful, no blocking reason |
| `research.json` | 9 | 214 | 400 | study and analysis; not for training |
| `quarantine.json` | 20 | 750 | 1,411 | private held-out records; metadata only |

Each row carries `record_id`, `attempt_index`, `use`, `path` (empty for
quarantine), `private_path`, `sha256`, `bytes`, `messages`, `tool_calls`,
`outcome`, and `reasons`. The `private_path` is inside the ignored `private/`
tree and is not part of a public clone. Check the digest in `catalog.json`
before loading a record.

Policy version 2026-12-24.1 adds canonical tool names, capped tool output with
flags, factual tool outcomes, plan and selection records, public path scrubbing,
and measured audit counts. Run `python3 scripts/audit_all.py --quiet` for the
full gate.
