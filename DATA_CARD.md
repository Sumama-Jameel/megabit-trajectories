# MegaBit Trajectories — Data Card

Release v1. 72 coding-agent episodes.

## What this is

Real coding sessions recorded step by step. An agent receives a ticket, explores a real repository, edits files, runs commands, reads the errors, retries and ships a patch. Every tool call executed in a sandbox. Nothing is simulated.

Each episode preserves the path as it happened: failed commands, rejected calls, broken tests and the steps that followed. The workspace is rebased onto a fresh root commit, so the upstream fix is not available in the repository history.

## Composition

| Item | Value |
|---|---|
| Episodes | 72 |
| Messages | 4,588 (72 system, 72 user, 1,962 assistant, 2,482 tool) |
| Tool calls in samples | 2,482 |
| Tool calls in raw logs | 2,787 |
| Tool calls per episode | median 29, mean 34.5, range 11 to 100 |
| Tool outputs capped | 152, observed maximum 8,124 characters |
| Upstream repositories | attrs, cli, click, packaging, tenacity |
| Composite similarity median | 0.659 |
| Line similarity median | 0.567 |

`messages` counts are computed from the shipped samples. Raw logs keep every recorded event, including calls that do not appear in a sample.

### Upstream licences

| Licence | Episodes |
|---|---|
| Apache-2.0 | 28 |
| MIT | 18 |
| BSD-3-Clause | 17 |
| BSD-2-Clause | 9 |

Each episode records the SPDX licence detected at its base commit. Upstream repositories retain their licences and copyright.

### Generating models

| Model | Episodes |
|---|---|
| `deepseek-v4.1-flash:free` | 37 |
| `stealth/space-bunny-alpha` | 34 |
| `codestral-latest` | 1 |

The model is recorded per episode in `provenance.model`.

## Splits

| Tier | Episodes | Tool calls |
|---|---|---|
| `cpt` | 62 | 2,051 |
| `sft` | 2 | 78 |
| `research` | 2 | 195 |
| `quarantine` | 6 | 158 |

`cpt` holds complete transcripts for continued pretraining. `sft` holds two complete supervised sessions. `research` and `quarantine` are not training inputs. Each row names its tier and sha256; `catalog.json` lists all 72.

## Tool contract

Every sample carries a `tools` array in OpenAI function-calling shape. Names: `read`, `glob`, `grep`, `edit`, `write`, `bash`, `todo_write`, `todoread`. Each call has an `id`, a flat `name` and `arguments`, and the nested `function` object. `arguments` is an object, never a string.

Tool results in samples keep at most 8,000 characters: a 6,000-character head and a 2,000-character tail on line boundaries, plus a marker stating how many characters were dropped. The raw `episode.jsonl` keeps the full output.

## Provenance and integrity

- Each episode records repository, base commit, target commit, SPDX licence, model, session id, task fingerprint and task MAC verdict.
- `finalization.json` records the sha256 of the raw log and the sample.
- `catalog.json` and the split files record the sha256 of each sample.
- `verify.py` recomputes all of those values offline.

```bash
python3 verify.py
```

## Limits

- **Python only.** Five mainstream libraries: packaging, click, attrs, tenacity and cli. No systems code, frontend or infrastructure.
- **Tool-heavy, unevenly so.** `bash` is 1,021 of 2,482 calls; `glob` has 3 and `todoread` has 1. A model trained on this alone will over-use the shell.
- **No standalone no-tool task.** The 70 text-only assistant turns are final answers inside tool sessions. Add no-tool examples to a training mixture if that matters to you.
- **The tickets are near-spec.** Each names files and ships a hints file with paths. Seeded tests come from the upstream change.
- **Not contamination-free.** The target commit is public, so the fix is derivable from upstream. Use this for training and research, not as a clean benchmark.
- **Small.** 72 episodes, about 1.3M tokens. Use it as a component in a larger mixture.

## Intended use

- Continued pretraining of coding agents and assistants.
- Research on tool use, failures and recovery.
- Harness evaluation and debugging.
- The supervised tier, with the understanding that two rows are a format sample, not a training set.

Licensing: MIT for this packaging. `THIRD_PARTY_NOTICES.md` carries upstream notices.
