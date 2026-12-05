# Capture contract

This repository publishes trajectories. It does not produce them. The producer is
the MegaBit engine, which lives elsewhere and is not part of this repository. This
file is the boundary between the two: what a batch must record before this corpus
will accept it, and what happens to a batch that does not.

The contract is written down because the alternative is what happened in v3. Six
episodes arrived without a plan signal, four arrived with a prompt that told the
agent git was useless, twenty-one arrived labelled `sft_eligible: false` while the
trainer file listed them as training rows, and nobody noticed until a consumer did.
A batch that cannot meet this contract is not a bad batch. It is a batch labelled
honestly, and this file says which label it gets.

## Required per episode

| Record | Where | Why it must exist |
|---|---|---|
| Raw event log | `<id>.episode.jsonl` | The unedited record. Header, events, footer. Never rewritten after export. |
| Chat record | `<id>.sample.jsonl` | What a trainer loads. Derived from the raw log, content identical. |
| Ticket and briefing | `ticket.md`, `briefing.md` | What the agent was asked, and what it was told. The briefing decides whether a row is SFT material. |
| Git guidance verdict | `evidence/briefing_policy.json` | `correct` or `false_git_useless`. A false verdict is a labelled negative, not a reason to hide the row. |
| Plan signal | `evidence/plan.json` | Whether a plan existed before the first edit, and which detector said so. |
| Reasoning verdict | `evidence/reasoning.json` | Captured, not captured, or requested and unrecoverable. All three are publishable; silence is not. |
| Call accounting | `evidence/calls.json` | Kept, restored and left-out calls, summed per episode. |
| Harness record | `evidence/harness.json` | The test run behind `verification`. |
| Review record | `evidence/review.json` | The reviewer rounds and what they asked for. |
| Upstream check | `evidence/upstream.json` | Base commit is an ancestor of target, target exists, licence matches. |
| Ticket path audit | `evidence/ticket_path_audit.json` | Every path the ticket named exists in the workspace. |
| File match report | `evidence/file_match_report.json` | Produced files against the human patch, with test and source files separated. |
| Export verdict | `finalization.json` | `export_committed`, `tests_passed`, and the sha256 of both JSONL files. |

## Required per batch

1. **Every tool call was executed.** No simulated output. A batch that replays
   canned results is not admitted, whatever its size.
2. **The human answer is not in the workspace.** The repository is rebased onto a
   fresh root commit, so `git log`, `git diff` and the reflog cannot reveal the fix.
3. **The licence is recorded per episode**, detected at the base commit, with the
   SPDX id in `provenance.license_spdx`.
4. **The failing path is kept.** Malformed calls, rejected calls, failed tests and
   the recovery are events, not noise to be filtered.
5. **Truncation is metered.** A capped output carries `truncated`, `original_chars`
   and `dropped_chars`, and the raw log keeps the full text.
6. **No absolute paths leave the machine.** Metadata is rewritten to `<engine>` and
   `<workspace>`; message content is inventoried instead, because rewriting it
   would change the record.
7. **The exporter states its accounting.** Raw calls, restored calls and left-out
   calls are recorded, not inferred by a consumer.
8. **Messages are a strict chat record.** Every message has a string `content`;
   an assistant turn may be empty only when it opens calls. No two assistant
   turns sit next to each other. The system turn is first and unique, the user
   turn is second and unique.
9. **Call fields agree.** Flat `name` and `arguments` mirror `function.name` and
   `function.arguments`; `arguments` is an object. A call the harness rejected
   keeps its raw text under `arguments_raw` with `parse_status: error` and an
   object `{}` in both argument fields.
10. **Every result belongs to the call before it.** A tool result names its call,
    carries string content, and sits in the block directly after that call turn.
    Parallel results may appear in completion order, not call order.
11. **Metadata is a view of the messages.** `tool_calls`, `tool_names_used`,
    `tool_outputs_truncated`, `ends_with_final_answer`, `terminal_state` and
    `merged_parallel_tool_calls` are derived from `messages[]`, never asserted
    independently. The final text is not an accumulation of earlier assistant
    turns.
12. **A `sample_v2` layer is held to the same gate.** When a broken model-made
    call is kept, the labeled wrapper and its rejection result are validated
    with the same levels as the ordinary sample.

## Admission rules

| Situation | Outcome |
|---|---|
| Tests pass, composite >= 0.45, plan detected, git guidance correct | `sft` or `cpt`, decided by `schema/split.rules.json` |
| Tests pass, no plan signal | `cpt` only. Useful transcript, weak supervision. |
| Tests pass, `false_git_useless` briefing | `sft`, labelled as a negative example |
| Iteration cap reached | `research`, never trained on |
| Test-only human fix, or network dependent | `quarantine`, with the reason on the row |
| Exported before the plan signal existed and never re-checked | `cpt`, labelled `legacy_unplanned` |
| Evidence required by this contract is missing | Not published. The validator fails the build. |
| Reasoning requested but unrecoverable | Published, with `metadata.reasoning_unrecoverable: true` |

## What the engine must not do

- It must not rewrite a raw log after export. A repair changes the container, never
  the record.
- It must not label a row `sft_eligible: false` and also list it in a trainer file.
  One owner per decision: the label states eligibility, `splits/` states the tier,
  and the two must agree or the build fails.
- It must not drop a failure to make a score look better. A labelled failure is the
  product.

## Where this contract is enforced

| Claim | Enforced by |
|---|---|
| Sample shape, pairing, truncation, provenance | `scripts/validate.py` levels L1 to L10, L16 to L19 |
| One tier per episode, correct rule id | `scripts/build_splits.py` and L11 |
| Recorded digests match the files | `scripts/rehash.py` and L13 |
| Documentation numbers match the data | `scripts/render_docs.py` and L20 |
| Evidence completeness per tier | `scripts/check_evidence.py` and L15 |
| Reproducible archive | `scripts/release.py`, `scripts/verify_release.py` |
| Chat shape, call/result agreement, role order, final narration | L2, L3, L4, L5, L18, L23 in `scripts/validate.py` |
| Metadata derived from messages, v2 kept rejections | L21, L22 in `scripts/validate.py` |
| Shared rule implementation | `scripts/message_shape.py`, used by `check_shape.py`, `verify.py`, `validate.py` |
| Gate self-test | `scripts/validate.py --selftest`, `retag_tools.py --selftest` |
| Redaction offsets and digests | `scripts/sanitize_paths.py --refresh-map`, `scripts/rehash.py --check` |
