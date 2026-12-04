# MegaBit Trajectories

<!-- metrics:begin badges -->
[![Episodes](https://img.shields.io/badge/Episodes-72-blue)](#composition)
[![Verified](https://img.shields.io/badge/Verified-68%2F72-success)](scripts/validate.py)
[![Tool calls](https://img.shields.io/badge/Tool%20calls-2,482-informational)](#composition)
[![License](https://img.shields.io/badge/License-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/Language-Python-3776AB?logo=python&logoColor=white)](#read-this-before-you-pretrain)
<!-- metrics:end badges -->

**Real coding-agent trajectories, recorded in a real sandbox. 72 sessions where an agent reads a repository, calls tools, runs the tests, hits real errors, and recovers. Every episode passed its export gate, every tool output is genuine, and the whole thing is MIT licensed.**

---

## What This Solves

A coding agent does not fail because it cannot write a function. It fails because it calls a tool with the wrong schema, edits the wrong file, misreads a traceback, and then repeats the same mistake. Static code teaches none of that. Synthetic trajectories teach a version of it that never happened.

It is pretraining data for four capabilities:

- **Coding.** Real commits from real open source repositories: packaging, click, attrs, tenacity, cli.
- **Planning.** A ticket is read, the repository is explored, the next step is chosen, edits happen in a sensible order, and the session ends when the work verifies. The planning is visible in the todo lists, the greps before the edits, and the tests before the final answer.
- **Tool calls.** Every call carries its full JSON schema, its arguments, and the exact output the tool returned. Malformed calls stay in the data.
- **Recovery from failures.** Failed commands, rejected calls, broken tests and the steps that fixed them are kept in order, not filtered out.

The claim is not that a model becomes better at everything. It is narrower and measurable: this is pretraining data for the loop of act, observe, fail, repair.

Research on process data points the same way. Understanding by Reconstruction showed gains on coding and agentic benchmarks after continuing pretraining on reconstructed trajectories. daVinci-Agency got +47% relative on Toolathlon from 239 long-horizon trajectories. Toucan's 1.5M real tool-calling trajectories produced models that beat GPT-4.5-Preview on BFCL V3. Megabit's contribution is simpler: it ships the trajectories with real execution and an audit, instead of a pipeline and a promise.

---

## Try It In 60 Seconds

No install, no API key, no service:

```bash
git clone https://github.com/Sumama-Jameel/megabit-trajectories.git
cd megabit-trajectories

# Check every sha256 and verdict (72/72 should pass)
python3 verify.py

# Look at one episode
head -c 1200 episodes/012ad533e237baaf/012ad533e237baaf.sample.jsonl
```

Load it into a training or inspection loop:

```python
import json

plan = json.load(open("splits/sft.json"))          # or cpt.json for pretraining
ep = json.load(open(plan["episodes"][0]["path"]))
print(ep["provenance"]["repo_name"], ep["provenance"]["license_spdx"])
print(len(ep["messages"]), "messages,", len(ep["tools"]), "tools")
print(ep["messages"][0]["content"][:400])       # the system prompt
```

Load from `splits/`, never from a directory glob: the glob includes archived and
research rows that are not training material. Each row carries the sha256 of its
file, so verify the digest before training.

Each file is a single JSON object. `messages` is OpenAI chat format, `tools` is OpenAI function-calling format, so it drops into most SFT stacks without a converter.

---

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

Every number above is rendered from `metrics.json`, which is computed from the files by `scripts/metrics.py`. If a number here disagrees with the data, the build fails.

Parallel calls reached the raw log as consecutive call events. The samples ship each batch as one assistant turn holding several calls, with ids and arguments unchanged, so it is a grouping change rather than a content change. A strict chat loader reads every message as shipped.

One call in the corpus carries stream-truncated arguments that no parser can read. The sample layer excludes that call and its tool result, because an unpaired result is not valid chat structure; the raw log keeps both verbatim, marked `args_corrupt: true`. `episodes/failures.jsonl` indexes it, so the recovery arc stays in the corpus in its original bytes. The calls that are in the raw log and not in a sample are counted in the table and itemised per episode in `evidence/calls.json`.

## Splits

A trainer needs to know what is safe to train on. `training_manifest.json` was a flat list of 72 files with no eligibility column, so a trainer taking it at face value trained on archived and research rows. The tiers now ship as explicit files.

<!-- metrics:begin splits -->
| Tier | Episodes | Tool calls | Hand this to |
|---|---|---|---|
| `sft` | 2 | 78 | a supervised fine-tuning trainer, and nothing else |
| `cpt` | 62 | 2,051 | continued pretraining on agent transcripts |
| `research` | 2 | 195 | analysis, not a trainer |
| `quarantine` | 6 | 158 | nobody; kept for provenance |

`splits/sft.json` is the only file that states instruction-tuning eligibility. `catalog.json` lists all 72 episodes for audit and is not a training input.
<!-- metrics:end splits -->

`episodes/<id>/evidence/briefing_policy.json` states the git guidance each session received, and `schema/split.rules.json` is the decision table that assigns tiers. Every rule id appears on the rows it produced, so a reviewer can check a decision without reading code.

### Message shape

```
system    role prompt: what tools exist, what the workspace is, what is hidden
user      the ticket: what to change and how it will be judged
assistant content: "Read the failing test first."
          tool_calls: [{id, type: "function", name: "read",
                        arguments: {"file_path": "tests/test_x.py"},
                        function: {name: "read",
                                   arguments: {"file_path": "tests/test_x.py"}}}]
tool      the exact output of that call, capped with a marker if huge
assistant ...
tool      a failing test run
assistant the fix, the retry, the passing run
```

Every message carries a string `content`; when a turn is only a call, the
string is `""`, never absent. Every call carries `id`, `type: "function"`,
the flat `name` and `arguments` for older readers, and the nested
`function` object that strict templates read. `arguments` is always a JSON
object, never a string. A narration that announces a call lives in that
call's own turn, so no two assistant turns sit next to each other.

Render a message without double-encoding:

```python
import json

def render(record):
    for m in record["messages"]:
        if m.get("content"):
            print(m["content"], end="")
        for call in m.get("tool_calls") or []:
            print(json.dumps(call["arguments"]))   # exactly once
```

Every assistant step and every tool result is in order. Nothing is summarized and nothing is invented.

### Files per episode

```
episodes/<task_id>/
  <task_id>.episode.jsonl    raw event log: header, every event, footer
  <task_id>.sample.jsonl     training record: messages[] + tools + provenance
  ticket.md                  what the agent was asked to do
  briefing.md                workspace facts it was given
  hints.md                   file paths it was allowed to see
  feedback/round_N.md        reviewer reports for each review round
  logs/                      coder, reviewer, ticket agent, setup, retries
  config.snapshot.json       run config, secrets redacted
  setup_state.json           10-step setup record
  finalization.json          verdict + sha256 of both JSONL files
```

The ground-truth patch is not shipped. The agent's own work is: `produced_diff` in the episode footer and the final patch in the sample messages.

---

## Why It Is Usable

- **Real execution only.** Every tool call ran in a Docker sandbox. Outputs are stored as the tool produced them, including the failures.
- **The answer was not in the room.** The workspace is rebased onto a fresh root commit, so `git log`, `git diff` and the reflog cannot reveal the human fix.
- **Verified, not asserted.** An episode ships only if the project's tests pass and the agent's diff clears a composite similarity gate against the human patch. `verify.py` re-checks all 72 files offline.
- **Self-describing records.** Each sample carries its tool catalog, the alias table, the tool-output policy, the message-normalization record, `split`, `ends_with_final_answer`, and `terminal_state`. A consumer can filter without opening the raw log.
- **Provenance per episode.** Repository, base and target commit, SPDX license, model, session, task HMAC and the verification report travel with the data.
- **Failure is data.** Malformed commands, rejected calls, broken installs and the recovery after them are kept. Two episodes ended at the iteration cap and are labelled `research_only` instead of deleted.
- **Rename it to your vocabulary.** `retag_tools.py` rewrites the shell tool to `SHELL` or `execute`, the reader to `view`, in one command, with a `--check` mode. Renaming there and back is byte-identical.

---

## Pretrain On It

This is continued-pretraining data, not an instruction-tuning set. There is no per-step label or preference to optimize against; the supervision is the whole transcript, in order. The corpus is deliberately boring to load and hard to fake.

1. **Train from a tier, not from a file listing.** `splits/cpt.json` holds 62 verified sessions for continued pretraining. The 2 `research` rows show what a session looks like when it runs out of budget, which is useful context for a model that has to decide when to stop, and the 6 `quarantine` rows are archived or non-reproducible and belong to nobody.
2. **Pack whole sessions.** The median sample is about 62k characters, roughly 15k tokens; the largest is about 230k characters. Pack at your context length and keep the order. Do not shuffle messages inside an episode.
3. **Keep tool results verbatim.** Cap markers are part of the record. Do not re-summarize them, or you throw away the failure signal.
4. **Measure the loop, not a vibe.** Tool-call schema validity, tool-call parse rate, tests passed at the end of a session, and recovery rate (does the session fix its own failed call) are the scores this data is built to move. A held-out protocol test is the right instrument, not a general coding leaderboard.

Our first attempt used a fine-tune, which is the wrong tool for transcript data. It raised tool-call schema validity on our held-out protocol test from 43% to 80%, but the full battery showed regressions in other instruments, so we rebuilt the corpus and are retraining. No clean win yet, and no claim of one.

All fine-tuning results from this dataset live in [megabit-finetune](https://github.com/Sumama-Jameel/megabit-finetune) — the pipelines, evaluation harness, and every reported number. Check that repo before you train or fine-tune on this corpus.

If you pretrain on it, tell us the numbers, including the bad ones. That is how this gets useful.

---

## How It Compares

| Project | Real execution | Human answer hidden | Ships data | Scale |
|---|---|---|---|---|
| **MegaBit Trajectories** | **Yes, Docker sandbox** | **Yes, fresh root commit** | **Yes, 72 verified episodes, MIT** | 72 episodes, 5 repos, Python |
| Rig (AgentGen) | Yes | Yes | No, internal to their model | 200k+ episodes, 52 languages |
| Understanding by Reconstruction | No, tool outputs are simulated | No, whole repo is ground truth | Paper corpus | Academic |
| daVinci-Agency | Partial | No | OSS dataset | 239 trajectories |
| SWE-smith / SWE-Gym / R2E-Gym | Yes | Issue-based | OSS datasets | Tens of thousands |
| Toucan (IBM) | Yes | No | OSS dataset | 1.5M trajectories |
| CodeDelta | Not applicable | Not applicable | Free export tool | Commit pairs, no agent process |

Most of these are bigger. Rig is two orders of magnitude bigger with a trained model on top. The difference is what is shipped: execution-grounded episodes with an audit trail, a verifier, and a license record per episode, rather than a pipeline or a paper.

---

## The Episodes

<!-- metrics:begin episodes -->
| Episode | Repository | Sim | Tool calls | Review rounds | Tests pass | Time | Tier |
|---|---|---|---|---|---|---|---|
| [`3fc1a5fb92713be9`](episodes/3fc1a5fb92713be9/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 1.000 | 26 | 1 | yes | 40 min | `cpt` |
| [`611e35323caaf082`](episodes/611e35323caaf082/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 1.000 | 11 | 3 | yes | 12 min | `cpt` |
| [`86fc0604d03248ba`](episodes/86fc0604d03248ba/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 1.000 | 21 | 1 | yes | 37 min | `cpt` |
| [`8a4bf108bb03b794`](episodes/8a4bf108bb03b794/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 1.000 | 28 | 1 | yes | 18 min | `cpt` |
| [`99a4bccd5addbb0e`](episodes/99a4bccd5addbb0e/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 1.000 | 16 | 1 | yes | 20 min | `cpt` |
| [`b37ef87e467d64e6`](episodes/b37ef87e467d64e6/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 1.000 | 44 | 1 | yes | 6 min | `cpt` |
| [`d6f9cc39994bea23`](episodes/d6f9cc39994bea23/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 1.000 | 35 | 1 | yes | 9 min | `cpt` |
| [`92eeee01d17788f6`](episodes/92eeee01d17788f6/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.975 | 14 | 1 | yes | not recorded | `quarantine` |
| [`8bb1081352bda3fc`](episodes/8bb1081352bda3fc/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.938 | 30 | 1 | yes | 5 min | `cpt` |
| [`af381a10e779f1a2`](episodes/af381a10e779f1a2/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.928 | 32 | 1 | yes | 40 min | `sft` |
| [`a0b5794e7403ed3d`](episodes/a0b5794e7403ed3d/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.913 | 21 | 1 | yes | 26 min | `cpt` |
| [`12817d803e8f9f1c`](episodes/12817d803e8f9f1c/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.898 | 17 | 1 | yes | 26 min | `cpt` |
| [`23fcc876cc35b523`](episodes/23fcc876cc35b523/) | [tenacity](https://github.com/jd/tenacity) (Apache-2.0) | 0.877 | 18 | 1 | yes | 7 min | `cpt` |
| [`aeb75d2533b23d63`](episodes/aeb75d2533b23d63/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.875 | 18 | 1 | yes | 21 min | `cpt` |
| [`114f10e73ae47ce3`](episodes/114f10e73ae47ce3/) | [tenacity](https://github.com/jd/tenacity) (Apache-2.0) | 0.861 | 50 | 1 | yes | 14 min | `cpt` |
| [`3a35d6717919075a`](episodes/3a35d6717919075a/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.850 | 33 | 1 | yes | 6 min | `cpt` |
| [`73246683fe7ee6c6`](episodes/73246683fe7ee6c6/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.835 | 24 | 1 | yes | 5 min | `cpt` |
| [`400b4635d276b767`](episodes/400b4635d276b767/) | [tenacity](https://github.com/jd/tenacity) (Apache-2.0) | 0.809 | 12 | 1 | yes | 5 min | `cpt` |
| [`a066c3d9cbcb7e18`](episodes/a066c3d9cbcb7e18/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.780 | 15 | 1 | yes | 8 min | `cpt` |
| [`864a19a5d07ecac7`](episodes/864a19a5d07ecac7/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.765 | 31 | 1 | yes | 10 min | `cpt` |
| [`afd00fe36c2ad88c`](episodes/afd00fe36c2ad88c/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.765 | 26 | 1 | yes | 6 min | `cpt` |
| [`1b1f2e9f7ff0fd2a`](episodes/1b1f2e9f7ff0fd2a/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.743 | 29 | 1 | yes | 31 min | `cpt` |
| [`979988594a97aafb`](episodes/979988594a97aafb/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.741 | 27 | 1 | yes | 12 min | `cpt` |
| [`a535207a360b1f44`](episodes/a535207a360b1f44/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.741 | 42 | 1 | yes | 15 min | `cpt` |
| [`31fc77740af45bd4`](episodes/31fc77740af45bd4/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.735 | 39 | 1 | yes | 23 min | `cpt` |
| [`fe34f71ffe61ad61`](episodes/fe34f71ffe61ad61/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.731 | 26 | 1 | yes | 8 min | `cpt` |
| [`e053a2849dddbebe`](episodes/e053a2849dddbebe/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.728 | 20 | 1 | yes | 6 min | `cpt` |
| [`2f219d6f06d064cc`](episodes/2f219d6f06d064cc/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.726 | 37 | 1 | yes | 18 min | `cpt` |
| [`57b500b3a9ee36b6`](episodes/57b500b3a9ee36b6/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.725 | 25 | 1 | yes | 8 min | `cpt` |
| [`b9e9143d07b01282`](episodes/b9e9143d07b01282/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.709 | 17 | 1 | yes | 11 min | `cpt` |
| [`407fa06b826e1657`](episodes/407fa06b826e1657/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.691 | 29 | 1 | yes | 27 min | `cpt` |
| [`efd63c576c434d63`](episodes/efd63c576c434d63/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.678 | 57 | 1 | yes | 15 min | `cpt` |
| [`4f8401a368bba994`](episodes/4f8401a368bba994/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.672 | 95 | 1 | yes | 41 min | `research` |
| [`30f1260c8e387714`](episodes/30f1260c8e387714/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.668 | 24 | 1 | yes | not recorded | `quarantine` |
| [`8b48d640ad1f1576`](episodes/8b48d640ad1f1576/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.665 | 46 | 1 | yes | 10 min | `cpt` |
| [`e0de8e048c30d0d6`](episodes/e0de8e048c30d0d6/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.660 | 29 | 1 | yes | 9 min | `cpt` |
| [`33da938be0a526fb`](episodes/33da938be0a526fb/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.658 | 27 | 1 | yes | 10 min | `cpt` |
| [`fd65634c348f1601`](episodes/fd65634c348f1601/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.650 | 56 | 1 | yes | 21 min | `cpt` |
| [`012ad533e237baaf`](episodes/012ad533e237baaf/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.649 | 26 | 1 | yes | 14 min | `cpt` |
| [`5760e3b4271e5d3e`](episodes/5760e3b4271e5d3e/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.641 | 50 | 1 | yes | 11 min | `cpt` |
| [`349db9dae0e05b9e`](episodes/349db9dae0e05b9e/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.637 | 69 | 1 | yes | 22 min | `cpt` |
| [`2b67051b08a2794f`](episodes/2b67051b08a2794f/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.619 | 51 | 1 | yes | 14 min | `cpt` |
| [`2288ac90554bcfa6`](episodes/2288ac90554bcfa6/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.615 | 40 | 1 | yes | 25 min | `cpt` |
| [`44a7dbbd48675f67`](episodes/44a7dbbd48675f67/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.611 | 23 | 1 | yes | 8 min | `cpt` |
| [`ebaa0de9c4092fd4`](episodes/ebaa0de9c4092fd4/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.598 | 12 | 1 | yes | 11 min | `cpt` |
| [`e3a02407766bdf33`](episodes/e3a02407766bdf33/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.587 | 30 | 1 | yes | 34 min | `cpt` |
| [`9abc66072ab1bc9b`](episodes/9abc66072ab1bc9b/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.584 | 19 | 1 | yes | 8 min | `cpt` |
| [`1f3dfd68ce2f10fd`](episodes/1f3dfd68ce2f10fd/) | [tenacity](https://github.com/jd/tenacity) (Apache-2.0) | 0.583 | 24 | 1 | yes | 21 min | `cpt` |
| [`7bd0a927168a14f3`](episodes/7bd0a927168a14f3/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.583 | 16 | 1 | yes | 3 min | `cpt` |
| [`b8d783f57b4b84eb`](episodes/b8d783f57b4b84eb/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.582 | 27 | 1 | yes | 47 min | `cpt` |
| [`7d2d3557467897b4`](episodes/7d2d3557467897b4/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.576 | 33 | 1 | yes | 8 min | `cpt` |
| [`1039a0159065c3b0`](episodes/1039a0159065c3b0/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.574 | 35 | 1 | yes | 24 min | `cpt` |
| [`e26dcadd33b6e8a6`](episodes/e26dcadd33b6e8a6/) | [cli](https://github.com/httpie/cli) (BSD-3-Clause) | 0.569 | 46 | 2 | yes | 15 min | `sft` |
| [`2d6f3e5f14681273`](episodes/2d6f3e5f14681273/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.566 | 43 | 1 | yes | 12 min | `cpt` |
| [`81a8b6b065bafe21`](episodes/81a8b6b065bafe21/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.562 | 95 | 1 | yes | 36 min | `cpt` |
| [`032c699ac1c2d252`](episodes/032c699ac1c2d252/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.559 | 19 | 1 | yes | 28 min | `cpt` |
| [`490a433138e1fe8e`](episodes/490a433138e1fe8e/) | [cli](https://github.com/httpie/cli) (BSD-3-Clause) | 0.552 | 14 | 1 | yes | 12 min | `quarantine` |
| [`a5e823c9f6618766`](episodes/a5e823c9f6618766/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.548 | 44 | 1 | yes | 16 min | `cpt` |
| [`21721c8be6eec2d5`](episodes/21721c8be6eec2d5/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.547 | 100 | 1 | yes | 46 min | `research` |
| [`f20d68038c27594c`](episodes/f20d68038c27594c/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.541 | 70 | 1 | yes | 18 min | `cpt` |
| [`4c434330ee44b096`](episodes/4c434330ee44b096/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.539 | 27 | 1 | yes | 5 min | `cpt` |
| [`0571b7eb5d6b7555`](episodes/0571b7eb5d6b7555/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.538 | 42 | 3 | yes | 34 min | `cpt` |
| [`1d47fe41d7c98207`](episodes/1d47fe41d7c98207/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.534 | 25 | 1 | yes | not recorded | `quarantine` |
| [`94dab878e2c9a0ec`](episodes/94dab878e2c9a0ec/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.534 | 39 | 1 | yes | 13 min | `cpt` |
| [`1bdf5e7c144469b8`](episodes/1bdf5e7c144469b8/) | [tenacity](https://github.com/jd/tenacity) (Apache-2.0) | 0.530 | 25 | 1 | yes | 9 min | `cpt` |
| [`1eb9f1613651e8fb`](episodes/1eb9f1613651e8fb/) | [attrs](https://github.com/python-attrs/attrs) (MIT) | 0.519 | 58 | 1 | yes | 23 min | `cpt` |
| [`467619066bf26662`](episodes/467619066bf26662/) | [tenacity](https://github.com/jd/tenacity) (Apache-2.0) | 0.514 | 12 | 1 | yes | 5 min | `cpt` |
| [`d6f539cc3e8728e8`](episodes/d6f539cc3e8728e8/) | [click](https://github.com/pallets/click) (BSD-3-Clause) | 0.498 | 31 | 1 | yes | 10 min | `cpt` |
| [`25e452d88c01814e`](episodes/25e452d88c01814e/) | [packaging](https://github.com/pypa/packaging) (Apache-2.0) | 0.491 | 35 | 1 | yes | 20 min | `cpt` |
| [`c929463c84ceb538`](episodes/c929463c84ceb538/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.481 | 74 | 1 | yes | 11 min | `cpt` |
| [`47f552c39ae342da`](episodes/47f552c39ae342da/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.460 | 30 | 1 | yes | not recorded | `quarantine` |
| [`966101f98864fafa`](episodes/966101f98864fafa/) | [click](https://github.com/pallets/click) (BSD-2-Clause) | 0.452 | 51 | 1 | yes | 20 min | `quarantine` |

`Sim` is composite similarity against the human patch, 1.000 meaning identical. The ship gate is composite >= 0.45; line similarity is a stricter sub-score and may sit below it. `Tier` is the row's membership in `splits/`: only `sft` rows are instruction-tuning material.
<!-- metrics:end episodes -->

## Read This Before You Pretrain

- **72 sessions, about 5.0M characters, roughly 1.3M tokens at four characters per token.** Nearly every character is a real action or a real observation, so the density is high. That makes it a strong component in a pretraining mixture. It is not a corpus to pretrain on alone, and a gain here is a protocol-instrument result, not a general capability claim.
- **Python only.** Five mainstream libraries. No systems code, no frontend, no infrastructure.
- **The tickets are near-spec.** Every ticket names the files to look at and every episode ships a hints file with paths; the QA tests are seeded from the human patch. The median recorded change is 22 added and 5 removed lines over 2 files.
- **Not contamination-free.** The target commit is public, so the fix is derivable from upstream. Use it for training and research, not as a clean leaderboard.
- **Tool-heavy, and unevenly so.** `bash` is 1,021 of 2,482 calls, `glob` has 3, `todoread` has 1. There is no standalone no-tool task: the 70 text-only turns are final answers inside a tool session. A model trained on this alone drifts toward always calling a tool.
- **Two episodes are labelled `research_only`** because they ended at the iteration cap, and both record an agent-written test log inside their final diff. They are kept and flagged, not hidden.
- **Fine-tuning results live in [megabit-finetune](https://github.com/Sumama-Jameel/megabit-finetune).** Check it before training or fine-tuning on this corpus; it holds the pipelines, evaluation harness, and all the reported numbers.

---

## Verify

```bash
python3 verify.py            # 72/72, exit 0
python3 verify.py --quiet
```

It re-computes both sha256 values per episode, checks header and footer presence, tool-call counts, the export verdict, provenance fields, and the recorded `task_mac_valid` verdict (it does not re-derive the HMAC). It does not re-run the sandbox; it checks that the record you downloaded is the record that was published.

Metadata no longer carries the build machine's layout: evidence, configs, logs and the non-message fields of every sample name `<engine>` or `<workspace>` where an absolute path used to be. `redaction_map.json` records the digest and byte offset of every string that was replaced, and the original text stays in git at tag `dataset-v3.1-frozen`, so a repair is reviewable and reversible with `scripts/sanitize_paths.py --revert`.

Message content and raw logs are the record of what the model saw. They are inventoried in `forensic/content_path_inventory.json` and never rewritten: changing them would change the evidence. `scripts/validate.py` fails if a new path appears that the inventory does not list.

The digests in `finalization.json` cover the published bytes, so `verify.py` still passes 72/72 after the metadata edits.

---

## Rename The Tools

```bash
python3 retag_tools.py --dump-profile > lab.json
python3 retag_tools.py --corpus . --profile lab.json --out ../renamed
python3 retag_tools.py --corpus ../renamed --profile lab.json --check
```

It rewrites tool call names, tool result names, each sample's catalog, `episodes/tools.json` and the `finalization.json` digest. Message content is never touched. No dependencies.

---

## Change The Format

The samples ship as JSONL with `messages[]`, a `tools` catalog and flat call records (`id`, `name`, `arguments`). If your stack wants native `tool_calls`, ShareGPT, Hermes or one rendered text per episode, convert instead of hand-editing 72 files:

```bash
python3 convert_formats.py --list
python3 convert_formats.py --corpus . --format openai   --out ../ft/openai
python3 convert_formats.py --corpus . --format sharegpt --out ../ft/sharegpt
python3 convert_formats.py --corpus . --format hermes   --out ../ft/hermes
python3 convert_formats.py --corpus . --format text     --out ../ft/text
python3 convert_formats.py --corpus . --format sharegpt --out ../ft/sharegpt --check
```

It writes a new tree and never the corpus. `MANIFEST.json` records the source sha256, the output sha256 and a logical digest per episode; `--check` re-derives every episode from the corpus and exits non-zero if one message, call id or result moved. The rendered `text` format cannot carry a tool result's id, and the manifest states that instead of pretending otherwise.

The samples already ship parallel calls as one assistant turn with several calls, so `convert_formats.py`'s own merge pass is a no-op on them; it exists for a corpus produced by an older exporter, and `--no-merge-parallel` turns it off. Nothing is dropped either way: every call keeps its id, name and arguments.

---

## Repo Layout

```
retag_tools.py                 rename the tool vocabulary (no deps)
convert_formats.py             export to openai / sharegpt / hermes / text
merge_parallel_calls.py        merge split parallel calls (no deps)
check_shape.py                 check the merged tool-call shape (no deps)
verify.py                      offline integrity check
schema/                        the contract the validator enforces
scripts/                       validate, splits, metrics, docs, release, audit
splits/                        sft.json, cpt.json, research.json, quarantine.json
catalog.json                   all 72 rows with tier, digest and size
metrics.json                   every published number, computed from the files
episodes/
  tools.json                   the tool contract for the whole corpus
  index.json                   one row per episode
  failures.jsonl               malformed calls excluded from samples, with pointers
  <task_id>/                   one episode
Makefile                       make audit, make release, make check
TOOLS.md                       guide to the repair tools and the tool contract
DATA_CARD.md                   composition, limits, changelog
CHANGELOG.md                   every repair since v3, with the defect it closes
LICENSE                        MIT
```

### Upstream repositories

- [attrs](https://github.com/python-attrs/attrs) - under MIT
- [cli](https://github.com/httpie/cli) - under BSD-3-Clause
- [click](https://github.com/pallets/click) - under BSD-2-Clause / BSD-3-Clause
- [packaging](https://github.com/pypa/packaging) - under Apache-2.0
- [tenacity](https://github.com/jd/tenacity) - under Apache-2.0

---

## What We Need

- **Pretrain on it and report the number.** Even one instrument, even if it got worse.
- **Point the engine at another language.** Python is what is published; the engine handles JS, TS, Go and Rust.
- **Break it.** Open an issue with the episode id. The defects consumers reported in November 2026 are fixed and listed in the changelog; there are more.
- **Contribute training work to the right repo.** This repository ships the dataset only. Fine-tuning notebooks, training recipes, and evaluation-harness changes belong in https://github.com/Sumama-Jameel/megabit-finetune — open PRs there, not here. Dataset and episode fixes still go here.

---

## License

MIT. See [LICENSE](LICENSE).

Upstream source code in the corpus keeps its original license: Apache-2.0, MIT, BSD-3-Clause and BSD-2-Clause. Upstream notices travel with the data.

Built by Sumama Jameel. Contact: sumamajamil2005@gmail.com
