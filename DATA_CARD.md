# MegaBit Trajectories — Data Card

Release: v3.2, 2026-12-04. See `CHANGELOG.md` for every repair and the defect it closes.

Corpus: 72 episodes. 66 legacy samples rebuilt 2026-11-12 and remediated in place
2026-11-17, four newer click rows labelled `v2` added 2026-11-30, two further
verified rows. Raw episode files are unchanged since export.

Generator: MegaBit, a private factory. The engine is not part of this repository;
`specs/capture_contract.md` states what a batch must record to be admitted here.

License of this packaging: MIT. Upstream source code keeps its original license.

The `v2` label is a generation marker for four rows. It is not a second public
dataset and it does not imply that the engine is open. Those rows ship as ordinary
trajectories, with the same sample and episode files as every other row.

## What this is

Real coding sessions recorded step by step. An agent gets a ticket, explores a real
repository, edits files, runs commands, reads the errors, retries, and ships a
patch. Every tool call executed in a real sandbox. Nothing is simulated.

Each episode preserves the failure path, not only the final answer: malformed
commands, failed tests, rejected tool calls, retries, and the recovery that follows.
That is the part most public trajectory corpora drop.

## Composition

<!-- metrics:begin composition -->
| Item | Value |
|---|---|
| Episodes | 72 |
| Verified at export | 68/72 |
| Archived, kept for provenance | 4 |
| Raw tool_call events in episode logs | 2,787 |
| Tool calls in published samples | 2,482 |
| Calls restored from a failed attempt | 295 |
| Raw calls intentionally absent from samples | 305 |
| Messages in samples | 4,588 (72 system, 72 user, 1,962 assistant, 2,482 tool) |
| Assistant turns carrying a call | 1,892 (489 with parallel calls) |
| Tool results recording an error | 60 |
| Repositories | attrs, cli, click, packaging, tenacity |
| Tool calls per episode | median 29, mean 34.5, range 11 to 100 |
| Tool outputs capped in samples | 152 (observed maximum 8,124 chars) |
| Composite similarity median | 0.6593 |
| Line similarity median | 0.5670 |
| Episodes ending on a text answer | 70 |
| License | MIT for this packaging; upstream code keeps its own |
<!-- metrics:end composition -->

Every value is rendered from `metrics.json`, which `scripts/metrics.py` computes
from the files themselves. The audit fails if the documentation and the data
disagree, which is how the v3 numbers drifted: 591 repaired parallel blocks that
were really 455, a line median of 0.5723 that was really 0.5670, "every episode is
verified" when four rows were archived.

### Upstream licenses

<!-- metrics:begin licenses -->
| License | Episodes |
|---|---|
| Apache-2.0 | 28 |
| MIT | 18 |
| BSD-3-Clause | 17 |
| BSD-2-Clause | 9 |
<!-- metrics:end licenses -->

Each episode's `provenance.license_spdx` records the licence detected at the base
commit. Upstream repositories retain their licenses and copyright. If you
redistribute derived data, keep the upstream notices.

### Generating models

<!-- metrics:begin models -->
| Served model | Episodes |
|---|---|
| `deepseek-v4.1-flash:free` | 37 |
| `stealth/space-bunny-alpha` | 34 |
| `codestral-latest` | 1 |

| Configured model | Episodes |
|---|---|
| `stealth/space-bunny-alpha` | 34 |
| `deepseek-v4.1-flash:free` | 28 |
| `qwen/qwen3.8-max:free` | 6 |
| `z-ai/glm-5.3-flash:free` | 4 |

The provider served a different model than the run configured on 11 of 72 episodes, through routing or failover (`pinned_primary` 60, `tokenharbor_deepseek_v41_flash_free` 10, `empero_qwen38_27b_fp8` 1, `failover` 1). `episodes/models.json` records both for every episode, and `provenance.model` is always the served model.
<!-- metrics:end models -->

The model is recorded per episode in `provenance.model`. It matters for training
because a model's habits become the corpus's habits, and three sources is a wider
base than one.

`provenance.model` is the model the provider **served**, read from the request log.
`config.snapshot.json` names the model the run **configured**, and on eleven
episodes the provider routed or failed over to something else. Both are published
in `episodes/models.json` with the routing prefix, so the disagreement a reviewer
finds between a sample and its config snapshot is explained rather than silent.

### Sessions, attempts and reviews

<!-- metrics:begin attempts -->
- Attempts: 65 episode(s) with 1 attempt(s), 5 episode(s) with 2 attempt(s), 2 episode(s) with 3 attempt(s).
- Review rounds: 69 with 1 review round(s), 1 with 2 review round(s), 2 with 3 review round(s).
- Terminal state: final answer: 70, iteration cap: 2.
<!-- metrics:end attempts -->

An attempt is one run of the agent inside an episode. A superseded attempt stays in
the raw log and is excluded from the sample; `metadata.attempt_segments` records
each one, whether it was included, and what replaced it.

### Reasoning

<!-- metrics:begin reasoning -->
- 4 episodes carry native reasoning (61 messages, 241,581 characters).
- 68 carry none. Thinking was not captured for this corpus version, so it is pretraining material: the supervision is the transcript, not a labelled rationale.
- 2 requested reasoning that could not be recovered and say so in `metadata.reasoning_unrecoverable`.
<!-- metrics:end reasoning -->

## Similarity, stated precisely

The ship gate is **composite similarity >= 0.45**, not line similarity. Composite is
a weighted score over file overlap, line similarity, token similarity and hunk
containment. Line similarity is a stricter sub-score and can fall below 0.45 while
the composite passes. Do not read the corpus as "every line matches the human
patch": the composite median is 0.6593 and the exact-match count is small.

Two rows carry `provenance.source_verified: false` with the reason recorded: the
task record had no SPDX id, so the licence check could not produce a positive
result even though the repository's licence was detected. Their
`evidence/upstream.json` shows the commit and ancestor checks passing. The
conservative verdict is kept rather than overwritten.

### v2 source-aware score

The 2026-11-19 engine adds `diff_score_v2`: source-file overlap plus the four
existing components, with rejection of targets that change only tests, docs or a
licence. The v1 rows cannot carry that score because this repository publishes
target diff hashes and file lists, not target diff text. Their manifests say
`version: v1_not_recomputed` and state the reason. That is a missing input, not a
passing score. The six newer rows record v2.

## Git guidance in the briefings

Twenty-one legacy episodes were run with a prompt that called `git status`,
`git diff` and `git log` useless. The statement was wrong for inspecting the
agent's own work. The archived prompt bytes are unchanged, because they are the
record of what the agent saw.

Each episode carries `evidence/briefing_policy.json`. A row marked
`false_git_useless` is a labelled negative example: an agent reaching for git where
git did not help is supervision worth keeping, and hiding it would be the actual
problem. `splits/sft.json` lists one of these rows with
`flags.negative_example = false_git_useless`.

<!-- metrics:begin git_guidance -->
| Git guidance in the briefing | Episodes | SFT eligible |
|---|---|---|
| Correct | 51 | yes |
| `false_git_useless` | 21 | no, shipped as a labelled negative |
| Total | 72 | 51 marked eligible |
<!-- metrics:end git_guidance -->

The current engine template allows `git status` and `git diff`, and a unit test in
the engine forbids the old sentence from returning.

## Coverage and limits

<!-- metrics:begin coverage -->
| Dimension | This release | Promised minimum |
|---|---|---|
| repositories | 5 | 5 |
| languages | 1 | 1 |
| models | 3 | 2 |
| tools | 8 | 6 |
| episodes | 72 | 60 |
| verified share | 0.94 | 0.9 |
| sft rows | 2 | 2 |
| failure signal | 60 | 30 |
| reasoning episodes | 4 | 4 |

Signals that are published but not promised:

- episodes that continued after a failure: 41
- episodes that hit the iteration cap: 2
- episodes with a failed tool result: 41
- episodes with more than one review round: 3
- episodes with restored calls: 7
<!-- metrics:end coverage -->

These are the limits a consumer should hold us to:

- **This is a tool-calling corpus, not a coding-performance corpus.** It teaches
  the shape of a session: read, plan, call, fail, repair. Fine-tuning on it
  improved tool-call emission and did not improve coding or tool selection, and
  it barely generalised to an external tool benchmark. Read the corpus that way
  and it is useful; read it as a coding benchmark and it will disappoint you.
- **Python only.** Five mainstream libraries: packaging, click, attrs, tenacity,
  cli. No systems code, no frontend, no infrastructure.
- **The tickets are near-spec.** Each names the files to look at, and each episode
  ships a hints file with paths. The QA tests are seeded from the human patch.
- **Not contamination-free.** The target commit is public, so the fix is derivable
  from upstream. Use this for training and research, not as a clean leaderboard.
- **Reasoning is a bonus.** Four episodes carry native reasoning. Thinking was not
  captured at this corpus version, so this is pretraining material. The supervision
  is the transcript in order, not a labelled rationale.
- **Small.** 72 episodes and about 1.3M tokens. A component in a mixture, not a
  corpus to train on alone.
- **No standalone no-tool task.** The 70 text-only assistant turns are final
  answers inside tool sessions, not independent questions answered without a
  tool. Train on this corpus alone and a model can drift toward calling a tool
  for everything; add no-tool examples to the mixture if that matters to you.
- **Tool distribution is uneven.** `bash` is 1,021 of 2,482 calls; `glob` has 3
  and `todoread` has 1. The corpus teaches shell-driven work far better than
  navigation, and a model trained on it will over-use the shell.
- **Parallel-call turns may carry an empty content string**, never a missing one.
  The narration that announces a batch sits in the turn before it, so a
  three-call turn with `content: ""` is the shipped shape rather than damage.
- **Two episodes hit the iteration cap** and are labelled `research`. Two more
  produced only a test log; that log is classified under `tooling_artifacts`
  instead of posing as a source change.

## Files

```
verify.py                    offline integrity check
TOOLS.md                     guide to the repair tools and the tool contract
schema/                      the contract the validator enforces
scripts/                     validate, splits, metrics, docs, release, audit
splits/                      sft.json, cpt.json, research.json, quarantine.json
specs/                       capture contract and coverage targets
catalog.json                 every episode with tier, digest and size
metrics.json                 every published number, computed from the files
episodes/
  tools.json                 the tool contract for the whole corpus
  index.json                 one row per episode (sim, calls, split, status)
  failures.jsonl             malformed calls excluded from samples, with pointers
  <task_id>/
    <task_id>.episode.jsonl  raw log: header, every event, footer
    <task_id>.sample.jsonl   training format: messages, provenance, verification, tools
    ticket.md                the ticket the agent received
    briefing.md              the briefing the agent received
    hints.md                 file-path hints only
    feedback/round_N.md      reviewer reports, plus round_N.json
    logs/                    coder, reviewer, ticket agent, retry journal, setup
    config.snapshot.json     run config, secrets redacted
    setup_state.json         setup-step record
    finalization.json        export verdict and sha256 of both JSONL files
    evidence/                one file per claim, listed below
```

Evidence per episode, all required:

| File | What it backs |
|---|---|
| `manifest.json` | hashes, split, plan, reasoning, harness round, provenance |
| `calls.json` | per-call disposition: kept, restored, left out, with counts |
| `plan.json` | the plan signal behind the split annotation |
| `reasoning.json` | the reasoning capture verdict |
| `harness.json` | the harness run behind `verification` |
| `review.json` | reviewer rounds and requests |
| `upstream.json` | commit, ancestor and licence checks against upstream |
| `ticket_path_audit.json` | that the ticket named real paths |
| `briefing_policy.json` | the git guidance the session received |
| `file_match_report.json` | produced files against the human patch |

Six episodes ship a `file_match_report.json` marked `derived: true`, built from the
produced and target file lists already recorded in their `evidence/manifest.json`.
The report says where it came from; it does not pretend to be an export-time record.
`scripts/check_evidence.py` fails when a trainable row is missing any required file.

## Tool contract

Every sample is self-describing. It carries a `tools` array in OpenAI
function-calling shape, and the corpus ships one copy at `episodes/tools.json`.

Canonical names: `read`, `glob`, `grep`, `edit`, `write`, `bash`, `todo_write`,
`todoread`. The harness registers some tools twice, so the samples are canonicalised
and the alternate spellings are listed in `metadata.tool_name_aliases`:

| Raw spelling | Canonical |
|---|---|
| `execute`, `shell`, `background` | `bash` |
| `todowrite` | `todo_write` |
| `edit_file`, `multi_edit` | `edit` |
| `write_file` | `write` |

The raw `episode.jsonl` keeps exactly what the model emitted.

`episodes/tools.json` carries a `sha256` field that is the digest of the **tools
array**, in canonical JSON, not of the file. Samples record the same value in
`metadata.tool_spec_sha256`. The validator recomputes it, and the file's own digest
is published separately in `metrics.json`, so the two are never confused.

If your harness uses different names, this repository ships `retag_tools.py`, a
no-dependency script that rewrites every name field, the tool catalog and the
digests in one command:

```bash
python3 retag_tools.py --corpus . --map bash=shell,read=view --out ../corpus-shell
python3 retag_tools.py --corpus ../corpus-shell --check --map bash=shell,read=view
```

Map it there and back and the samples are byte-identical. `--scope all` also renames
the raw episode's tool-event names, which changes `raw_sha256`; it is off by default
because the raw log is the record of what the model emitted.

### Tool output policy

Sample-side tool results keep at most **8,000 characters** (head 6,000, tail 2,000)
on line boundaries, plus one marker line, so the largest truncated message is 8,124
characters. That is a measurement, not a configuration value: the configured bound
is 8,131 characters including the marker. A cut message carries `truncated: true`,
`original_chars` and `dropped_chars`, and the arithmetic must close, which the
validator checks. The raw `episode.jsonl` keeps every character the tool emitted.

## Splits

<!-- metrics:begin splits -->
| Tier | Episodes | Tool calls | Hand this to |
|---|---|---|---|
| `sft` | 2 | 78 | a supervised fine-tuning trainer, and nothing else |
| `cpt` | 62 | 2,051 | continued pretraining on agent transcripts |
| `research` | 2 | 195 | analysis, not a trainer |
| `quarantine` | 6 | 158 | nobody; kept for provenance |

`splits/sft.json` is the only file that states instruction-tuning eligibility. `catalog.json` lists all 72 episodes for audit and is not a training input.
<!-- metrics:end splits -->

Two records describe a session's grouping, and they are not the same thing:

- `metadata.split` is the **historical annotation** written at export: `action_only`
  (56), `sft` (6), `legacy_unplanned` (6), `research_only` (2),
  `network_dependent` (1), `quarantine_test_only` (1).
- `splits/*.json` is the **operational tier** a trainer loads, assigned by
  `schema/split.rules.json` from status, split, tests and git guidance.

`quarantine_test_only` is `966101f98864fafa`: the human fix touched tests only, the
seeded tests were locked, and the produced diff touched LICENSE. The old composite
gate passed on the licence hunk. It stays in the corpus as evidence and in no
trainer file. `network_dependent` is `490a433138e1fe8e`: live httpbin.org in the
coder and the seeded tests, no egress record, so not offline-reproducible.

`metadata.tool_calls` counts calls in the shipped sample, not the raw attempt.
`b37ef87e467d64e6` has 44 in v1 because one broken grep call is excluded; its
`sample_v2.jsonl` keeps that call and has 45. Both raw records still say 45.

## Provenance and integrity

- Every mined task is stamped with an HMAC; `provenance.task_mac_valid` records it.
- `provenance.source_verified` re-checks commits and licence when the repo cache is
  present. Two rows record a conservative false, with the reason.
- `finalization.json` records the sha256 of the episode and sample files.
- `catalog.json` records the sha256 of every published sample and its tier.
- `redaction_map.json` records every absolute path replaced in metadata, with the
  digest and byte offset of the removed string. Originals stay in git at tag
  `dataset-v3.1-frozen`.
- `forensic/baseline.json` is a read-only snapshot of the tree as audited, before
  any repair.

```bash
python3 verify.py              # 72/72, exit 0
python3 scripts/validate.py --full
python3 scripts/audit_value.py
```

## Size

<!-- metrics:begin size -->
2,568 files, 79.6 MB under `episodes/`, plus the split, schema and documentation files. The release archive total is recorded in `release_manifest.json`.
<!-- metrics:end size -->

## Intended use

- Continued pretraining of coding agents and coding assistants.
- Failure and recovery research: malformed tool calls, rejected commands, retries.
- Agent harness evaluation and debugging.
- Research on process data, review loops, and test-driven iteration.
- Supervised fine-tuning from `splits/sft.json` only, and only with a plan for the
  small row count. Two rows is a sample of the format, not a training set.

This is pretraining data: the record is the whole transcript, in order, with no
per-turn labels or preferences attached.

Fine-tuning pipelines, notebooks, benchmark harness work, and all results from
fine-tuning live in https://github.com/Sumama-Jameel/megabit-finetune. Check it
before training; open PRs there, not here.

Not intended as: a leaderboard benchmark, a claim of state-of-the-art scale, or a
replacement for SWE-bench-style evaluation.

## Contact

Sumama Jameel, MegaBit
GitHub: https://github.com/Sumama-Jameel
Email: sumamajamil2005@gmail.com
