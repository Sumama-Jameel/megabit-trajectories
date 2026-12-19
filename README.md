# MegaBit Trajectories

v1. 76 real coding-agent sessions recorded in a sandbox. An agent reads a ticket, explores a repository, calls tools, runs tests, hits errors and recovers. Every shipped sample is checked offline by `verify.py`.

## What this is

This is transcript data for the agent loop: read, plan, act, observe, fail, repair. The supervision is the whole session in order. Tool results are the text the tools actually returned, including failures.

Each episode carries its upstream repository, base and target commit, SPDX licence, generating model, session id and task fingerprint. The upstream answer is not in the workspace: the repository is rebased onto a fresh root commit.

## Get started

```bash
git clone https://github.com/Sumama-Jameel/megabit-trajectories.git
cd megabit-trajectories
python3 verify.py --quiet
```

Load a tier, not a directory listing:

```python
import json

plan = json.load(open("splits/cpt.json"))       # or sft.json
ep = json.load(open(plan["episodes"][0]["path"]))
print(ep["provenance"]["repo_name"], ep["provenance"]["license_spdx"])
print(len(ep["messages"]), "messages,", len(ep["tools"]), "tools")
```

Every row in `catalog.json` and `splits/*.json` carries the sha256 of its sample file. Check the digest before training.

## Composition

| Item | Value |
|---|---|
| Episodes | 76 |
| Messages | 4,877 |
| Raw tool calls | 2,994 |
| Tool calls in samples | 2,669 |
| Tool calls per episode | median 30, mean 35.1, range 11 to 100 |
| Upstream repositories | attrs, cli, click, libuv, packaging, tenacity |
| Distinct tools | 8 |
| Tool outputs capped | 152, observed maximum 8,124 characters |
| Composite similarity median | 0.662 |
| Licence | MIT for this packaging; upstream code keeps its own |

## Splits

| File | Episodes | Tool calls | Use |
|---|---|---|---|
| `splits/cpt.json` | 66 | 2,238 | continued pretraining on full transcripts |
| `splits/sft.json` | 2 | 78 | supervised tier, the shape of a complete session |
| `splits/research.json` | 2 | 195 | analysis and study |
| `splits/quarantine.json` | 6 | 158 | held out from trainers |

Every episode is in exactly one tier. `catalog.json` lists all 76 for reference and is not a training input.

## Record shape

Each sample is one JSON object in OpenAI chat format. `messages[]` starts with the user ticket and continues with assistant and tool turns in order. Every message has a string `content`; a call-only assistant turn uses `""`. Every call has `id`, `type: "function"`, a flat `name` and `arguments`, and a nested `function` object. `arguments` is always a JSON object. Tool results carry `tool_call_id` and `name`, and follow the turn that opened them. Parallel calls share one assistant turn.

```python
import json

def render(record):
    for message in record["messages"]:
        if message.get("content"):
            print(message["content"], end="")
        for call in message.get("tool_calls") or []:
            print(json.dumps(call["arguments"]))
```

No message content is summarized or rewritten. Tool outputs longer than 8,000 characters are cut on line boundaries into a 6,000-character head and a 2,000-character tail, with a marker that states what was dropped. The full text stays in the raw `episode.jsonl`.

## Files

```
episodes/<task_id>/
  <task_id>.episode.jsonl    raw event log
  <task_id>.sample.jsonl     chat record
  ticket.md                  what the agent was asked to do
  briefing.md                workspace facts it was given
  hints.md                   file paths it was allowed to see
  finalization.json          verdict and sha256 of both JSONL files
  evidence/briefing_policy.json  git guidance and supervised-tier eligibility
splits/                      four tier files
catalog.json                 76 rows with tier, digest and size
counts.json                  episode and tool-call totals
convert_formats.py           export helper for downstream notebooks
verify.py                    offline integrity check
```

## Verify

```bash
python3 verify.py
python3 verify.py --quiet
```

It recomputes both sha256 values per episode, checks header and footer presence, tool-call counts, the export verdict, provenance fields and the recorded task MAC verdict. It does not re-run the sandbox.

## Licences

Packaging: MIT. Upstream source code keeps its original licence: Apache-2.0, MIT, BSD-3-Clause and BSD-2-Clause. Upstream notices travel in `THIRD_PARTY_NOTICES.md`.
