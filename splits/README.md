# Splits

Four files. Every episode appears in exactly one.

| File | Episodes | Tool calls | Use |
|---|---|---|---|
| `cpt.json` | 62 | 2,051 | complete transcripts for continued pretraining |
| `sft.json` | 2 | 78 | complete supervised sessions |
| `research.json` | 2 | 195 | study and analysis |
| `quarantine.json` | 6 | 158 | held out from trainers |

Each row carries `task_id`, `path`, `sha256`, `bytes`, `messages`, `tool_calls` and `tier`. Check the digest in `catalog.json` before loading a sample.
