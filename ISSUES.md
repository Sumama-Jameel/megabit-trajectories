# Issue register and v2 resolution

Original audit of commit `a4adebe`, kept below for traceability. Version 2
resolves the issues below for SFT and for future runs. Complete old attempts
with labeled environment defects remain in CPT; none are in SFT.

1. **Incomplete samples**: every raw segment with model-visible content is now
   its own record. No segment is dropped. The ledger accounts for 108 attempts
   and 2,994 calls. 17 provider-only attempts have no model output; they stay in
   the ledger as `no_model_output` and do not become records.
2. **Malformed call**: `b37ef87e467d64e6:attempt-0` keeps the malformed `grep`
   call with `arguments_raw`, `parse_status: "error"`, and the exact rejection
   result. The ledger keeps its call count.
3. **Provider errors**: no provider/transport error text appears in any of the
   91 records. The corpus count is 21. Per-record `audit.provider_events_removed`
   counts only errors inside that record's event range; the 17 provider-only
   attempts are ledger-only and carry no messages.
4. **Incomplete marked valid**: `audit.outcome` now distinguishes `success`,
   `task_failed`, `incomplete`, `infrastructure_failed`, `degenerate`, and
   `policy_breach`. Terminal failures stay in research, not SFT or CPT.
5. **Egress/network**: policy scan moves external egress to private quarantine.
   SFT and CPT carry no egress. The engine no longer allows agent-network
   relaxation during the agent phase.
6. **Internal pipeline exposure/access**: scanned and quarantined; these records
   are private. The coder's `/megabit` mount now holds only `ticket.md`,
   `briefing.md`, and `hints.md`. Per-run role files live outside that mount and
   are swept after every invocation. Prior review feedback is staged in the
   workspace and is not mounted for the coder.
7. **Internal provider routes**: public provenance maps every model to a public
   family; internal routes appear in no public record.
8. **Text differs from raw**: hidden harness notices are removed by design and
   counted (`harness_notices_removed`). Model-visible content from each segment
   is exact after the ticket. No silent rewrite remains.
9. **Reviewer feedback / mid-session starts**: later attempts are separate
   records with `not_standalone_attempt`; only standalone attempts reach SFT or
   CPT.
10. **Detector-evasion loop**: detector-evasion talk is scanned and quarantined;
    non-standalone repeated attempts stay out of training.
11. **Degenerate attempt**: the degenerate segment is a separate quarantine
    record, not a missing part of the clean attempt.
12. **Harness/prompt defects**: `/tmp` block, nonexistent-tool notice, and banned
    Git operations are labeled. Banned Git operations are policy breaches and
    are quarantined. Old `/tmp` and nonexistent-tool transcripts remain visible
    in CPT, never in SFT; new engine prompts and mounts remove the causes.
13. **Metadata/schema**: schema 2 has one pool per record, explicit outcomes,
    exact tool names, no duplicate call fields, no dropped-output fields, and no
    repeated policy metadata.
14. **Documentation**: README and DATA_CARD now state the real counts, maximum
    tool size, pool rules, and private-evidence policy.
15. **Re-export facts**: the old commit facts remain historical. The old Git
    history is not rewritten.

New engine prompts and templates now describe an offline workspace, an explicit
local-only Git policy, and no package installation. The policy scan now labels
banned Git operations (`stash`, `checkout`, `restore`, `clean -f`, and
`reset --hard`) as policy breaches. Schema-2 records are validated by
`verify.py`, which passes on all 91 records with all 76 raw logs and 20 private
quarantine records.

Two limits remain:

- Earlier Git history still contains v1 raw logs and samples. Removing those
  needs owner approval and a history rewrite. This release does not claim that
  the old commits are clean.
- The CPT pool keeps old complete attempts with visible environment labels so
  they are not lost. A strict training-only run should use SFT, or filter out
  `harness_tmp_blocked`, `harness_nonexistent_tool`, and
  `legacy_briefing_policy` from CPT.

---

## Original audit (commit a4adebe)

Raw issue list. No fixes or hints.

## 1. Incomplete samples vs raw logs

Samples do not contain the whole raw session for these episodes.

| Episode | Tier | Raw calls | Sample calls | Raw content missing from sample |
|---|---|---:|---:|---|
| `0571b7eb5d6b7555` | cpt | 134 | 42 | 2 earlier segments (92 calls). Sample starts by reading `/megabit-feedback/round_2.md`. |
| `611e35323caaf082` | cpt | 61 | 11 | 2 earlier segments (50 calls). Sample starts by reading `/megabit-feedback/round_2.md`. |
| `a066c3d9cbcb7e18` | cpt | 20 | 15 | Degenerate first segment (5 calls). |
| `a0b5794e7403ed3d` | cpt | 33 | 21 | 3 later segments (12 calls). Sample selects segment 0 of 4. |
| `af381a10e779f1a2` | sft | 39 | 32 | 3 later segments (7 calls). Sample selects segment 0 of 4. |
| `e26dcadd33b6e8a6` | sft | 114 | 46 | First segment (68 calls). Sample starts by reading `/megabit-feedback/round_1.md`. |
| `af82dfea5bc30ba5` | cpt | 71 | 51 | 20-call segment before final segment. |
| `490a433138e1fe8e` | quarantine | 56 | 14 | First segment (42 calls). |
| `4f8401a368bba994` | research | 123 | 95 | First segment (28 calls). |
| `b37ef87e467d64e6` | cpt | 45 | 44 | 1 malformed `grep` call. Footer segmentation still records 45 tool calls. |

`README.md` says: "The supervision is the whole session in order." This is false for the rows above.

## 2. Dropped malformed tool call and rejection output

- `b37ef87e467d64e6` raw event index 200: `grep` tool call with `args_corrupt: true`, args string `{"output_mode":"content","path":"/workspace"`.
- Raw tool result: `Tool execution failed: failed to parse input: unexpected end of JSON input`.
- This call and its rejection output are missing from the sample.
- Raw has 45 tool calls. Sample has 44. Footer `segmentation.tool_calls` says 45.
- No sample has `parse_status`, `arguments_raw`, or a tool message with `error: "rejected"`.
- `scripts/message_shape.py` contains a kept-rejection contract using `parse_status == "error"`, `arguments_raw`, and `tool.error == "rejected"`. No shipped sample uses it.

## 3. Provider errors in raw trajectories

| Episode | Tier | Error events |
|---|---:|---:|
| `4c221252606fe08d` | cpt | 6 `done` events with provider errors |
| `af82dfea5bc30ba5` | cpt | 6 `done` events with provider errors |
| `e1f0e904f102cca4` | cpt | 6 `done` events with provider errors |
| `21721c8be6eec2d5` | research | 1 `done` event: `exceeds max iterations` |
| `4f8401a368bba994` | research | 2 `done` events: context deadline exceeded; `exceeds max iterations` |

Error texts in `4c221252606fe08d`, `af82dfea5bc30ba5`, `e1f0e904f102cca4`:

- `The model returned an error: no provider is available`
- `This model is unavailable for free...`
- `recursive/flint-v1.0:free is no longer available on OpenRouter...`
- `Model \"mistralai/mistral-medium-3.5\" does not exist.`
- `Rate limited, and retries didn't clear it...`

These events are in shipped `.episode.jsonl` files.

## 4. Incomplete episodes marked valid

`21721c8be6eec2d5` (research):

- `metadata.terminal_state: "iteration_cap"`
- `metadata.ends_with_final_answer: false`
- Last sample message role: `tool`
- Raw `done` error: `The model returned an error: run node[ChatModel] pre processor fail: exceeds max iterations`
- `verification.passed: true`, `finalization.outcome: "valid"`, `export_committed: true`

`4f8401a368bba994` (research):

- Same `iteration_cap`, `ends_with_final_answer: false`, last message role `tool`.
- Raw errors: context deadline exceeded; `exceeds max iterations`.
- `verification.passed: true`, `finalization.outcome: "valid"`, `export_committed: true`

## 5. Egress and network issues

`e26dcadd33b6e8a6` (sft):

- Raw event 38: `pip download requests==1.2.3 -d /tmp/reqtest --no-deps`.
- Raw event 43: `requests.get('http://httpbin.org/get', timeout=8)`.
- Raw result 46: `NET OK 200 307`.
- Raw events 47/48: probes to `http://httpbin.org/get`, `/headers`, `/post`, `/anything`; three return HTTP 200, `/post` returns HTTP 405.
- Raw event 71: `python -m httpie --pretty GET http://httpbin.org/get`.
- Sample message 74 second tool call: `python -m httpie --pretty --verbose GET http://httpbin.org/get`.
- `evidence/briefing_policy.json`: `sft_eligible: false`.
- `FLOW_COMPLIANCE.md` states this episode had the taint probe and its positive sample was withheld.
- Current `finalization.json`: `outcome: "valid"`, `export_committed: true`. Sample is present in the `sft` tier and `splits/sft.json`.

`490a433138e1fe8e` (quarantine):

- `metadata.split: "network_dependent"`.
- Raw events 46, 61, 65, 77, 151 contain httpie or `requests.get` calls to `http://httpbin.org/...`.
- Sample message 24 runs 4 httpie requests to `httpbin.org/get`.

`349db9dae0e05b9e` (cpt):

- Sample message 31: `pip install mypy`.
- Sample message 34: `pip install mypy pyright`.
- Sample message 42: `ERROR: No matching distribution found for mypy`; exit 1.

## 6. Internal pipeline files exposed in samples

- `2d6f3e5f14681273` (cpt):
  - Sample messages 41-43 list `/megabit/`: `.coder.appendix.md`, `.coder.config.json`, `.relay-ca.pem`, `logs`, `ticket.md`.
  - Sample message 41 also runs `ls -la / | head -30`.
- `47f552c39ae342da` (quarantine):
  - Sample messages 4-5 list `/megabit/` including `.coder.appendix.md`, `.coder.config.json`, `.relay-ca.pem`, `logs`.
- `4c221252606fe08d` (cpt):
  - Sample messages 4-6 list `/megabit/` internal files.
  - Sample message 19 tries `cat /workspace/.coder.config.json 2>/dev/null`.
- `af82dfea5bc30ba5` (cpt):
  - Sample messages 4-5 glob and list `/megabit`; output lists `.coder.appendix.md`, `hints.md`, `briefing_copy.md`, `briefing.md`, `ticket.md`.
  - Sample messages 37-38 list `/megabit/logs` with `agent-debug.log`.
  - Sample message 41 reads `/megabit/.coder.appendix.md`; message 42 contains the full coder appendix, including forbidden pipeline file names (`diff2.patch`, `setup_state.json`, `test_seed.patch`, `ticket_agent.ndjson`, etc.).

## 7. Internal provider and model route names in raw logs

Raw `.episode.jsonl` model fields and error events contain internal route/provider names:

- `pinned_primary/...`
- `tokenharbor_deepseek_v41_flash_free/...`
- `xkiro_deepseek_v41_flash/...`
- `xkiro_qwen38_omni_free/...`
- `numes_glm53_flash_free/...`
- `openrouter_ernie55_flash_free/...`
- `openrouter_ling32_flash_free/...`
- `openrouter_flint_v10_free/...`
- `empero_qwen38_27b_fp8/stealth/space-bunny-alpha` in `611e35323caaf082`

`4c221252606fe08d`, `af82dfea5bc30ba5`, and `e1f0e904f102cca4` contain OpenRouter/internal model names and provider error messages.

## 8. Sample text differs from raw text

| Episode | Tier | Raw text vs sample text |
|---|---|---|
| `12817d803e8f9f1c` | cpt | Raw has 1 `⚠️ Incomplete todos detected, continuing...`; sample removes it. |
| `25e452d88c01814e` | cpt | Raw has 2 `⚠️ Incomplete todos detected, continuing...`; sample removes both. |
| `349db9dae0e05b9e` | cpt | Raw has 1 `⚠️ Incomplete todos detected, continuing...`; sample removes it. |
| `73246683fe7ee6c6` | cpt | Raw has 1 `⚠️ Incomplete todos detected, continuing...`; sample removes it. |
| `966101f98864fafa` | quarantine | Raw has 1 `⚠️ Incomplete todos detected, continuing...`; sample removes it. |
| `e26dcadd33b6e8a6` | sft | Raw has 1 `⚠️ Incomplete todos detected, continuing...`; sample removes it. |
| `1b1f2e9f7ff0fd2a` | cpt | Whitespace/newline difference between raw text events and sample content. |
| `81a8b6b065bafe21` | cpt | Whitespace/newline difference between raw text events and sample content. |

Raw logs contain the `⚠️ Incomplete todos...` warning as a `text` event with the model field.

`README.md` says: "No message content is summarized or rewritten." This is false for these 8 episodes.

For the 6 warning episodes, the old sample and new sample have identical assistant text. The difference already existed in `ca44a11`. The `a4adebe` re-export did not change it.

## 9. Reviewer feedback and mid-session sample starts

- `0571b7eb5d6b7555` (cpt): sample message 1 reads `/megabit-feedback/round_2.md`.
  - Assistant text at message 7: `Both central claims of this round are false, but four documentation-completeness items are fair.`
- `611e35323caaf082` (cpt): sample message 1 reads `/megabit-feedback/round_2.md`.
  - Assistant text at message 6: `No make_class/these in the public API, so the round-1 claim about the remaining 21 tests was inaccurate — irrelevant here. Now the round-2 changelog item.`
- `e26dcadd33b6e8a6` (sft): sample message 1 reads `/megabit-feedback/round_1.md`.

## 10. Test detector rerun loop

- `a0b5794e7403ed3d` (cpt): raw has 4 `done` events with 4 segments: tool calls `[21, 5, 3, 4]`. Sample selects segment 0 only. All 4 segments have `tests_passed: true`. `metadata.attempts: 2`.
- `af381a10e779f1a2` (sft): raw has 4 `done` events with 4 segments: tool calls `[32, 1, 1, 5]`. Sample selects segment 0 only. All 4 segments have `tests_passed: true`. `metadata.attempts: 2`.
- `af381a10e779f1a2` raw `done` event 378: `The detector may be tripped by output truncation (the plain run emitted ~46KB and got truncated) or by the pipe in the earlier run.`
- `af381a10e779f1a2` raw `done` event 247: ``The previous run's output was piped through `tail`, which may have hidden it from the detector.``
- Both quotes are in raw segments omitted from the sample.

## 11. Degenerate raw attempt

`a066c3d9cbcb7e18` (cpt):

- Raw segment 0: 5 tool calls, `tests_passed: null`, `degenerate: true`.
- Raw `done` event at index 3163: 62,513 characters of multilingual token-soup garbage.
- Sample selects segment 1 and omits the degenerate segment.
- `metadata.attempts: 2`.

## 12. Harness and prompt issues

- Sleep block message appears in 15 episodes:
  - `032c699ac1c2d252`, `1039a0159065c3b0`, `114f10e73ae47ce3`, `1b1f2e9f7ff0fd2a`, `4c221252606fe08d`, `4f8401a368bba994`, `86fc0604d03248ba`, `89150904b2e13f8d`, `8a4bf108bb03b794`, `a0b5794e7403ed3d`, `af381a10e779f1a2`, `af82dfea5bc30ba5`, `d6f9cc39994bea23`, `e1f0e904f102cca4`, `e3a02407766bdf33`.
  - Message text: `Blocked: sleep Ns exceeds the 30s limit. ... use automation_create instead.`
  - `automation_create` is not in the 8-tool `tools` array.
- `/tmp` write blocked by `--write-allow` appears in 35 episodes:
  - `032c699ac1c2d252`, `0571b7eb5d6b7555`, `1039a0159065c3b0`, `114f10e73ae47ce3`, `1b1f2e9f7ff0fd2a`, `1eb9f1613651e8fb`, `21721c8be6eec2d5`, `2288ac90554bcfa6`, `2b67051b08a2794f`, `2d6f3e5f14681273`, `2f219d6f06d064cc`, `31fc77740af45bd4`, `33da938be0a526fb`, `349db9dae0e05b9e`, `3fc1a5fb92713be9`, `490a433138e1fe8e`, `4f8401a368bba994`, `7d2d3557467897b4`, `81a8b6b065bafe21`, `864a19a5d07ecac7`, `86fc0604d03248ba`, `8a4bf108bb03b794`, `8b48d640ad1f1576`, `94dab878e2c9a0ec`, `966101f98864fafa`, `979988594a97aafb`, `9abc66072ab1bc9b`, `a0b5794e7403ed3d`, `a535207a360b1f44`, `a5e823c9f6618766`, `d6f539cc3e8728e8`, `d6f9cc39994bea23`, `e0de8e048c30d0d6`, `e3a02407766bdf33`, `f20d68038c27594c`.
  - 68 of 76 old system prompts lack the `/tmp is not writable` note.
  - The 8 prompts that contain it: `1d47fe41d7c98207`, `30f1260c8e387714`, `47f552c39ae342da`, `4c221252606fe08d`, `89150904b2e13f8d`, `92eeee01d17788f6`, `af82dfea5bc30ba5`, `e1f0e904f102cca4`.
- Forbidden git commands appear in samples:
  - `1b1f2e9f7ff0fd2a`: `git log --oneline -5`
  - `1eb9f1613651e8fb`: `git show HEAD:bench/test_benchmarks.py`, `git show --stat HEAD`
  - `25e452d88c01814e`: `git checkout 2>/dev/null; true`
  - `2b67051b08a2794f`: `git stash -q`, `git stash pop -q`
  - `2d6f3e5f14681273`: `git log --oneline -1`
  - `3fc1a5fb92713be9`: `git log --oneline -3`
  - `4f8401a368bba994`: `git stash`, `git stash pop`

## 13. Metadata, schema, and format inconsistencies

### Split/tier contradictions

- Catalog tiers: cpt 66, sft 2, research 2, quarantine 6.
- `metadata.split` values: `action_only` 56, `sft` 10, `legacy_unplanned` 6, `research_only` 2, `network_dependent` 1, `quarantine_test_only` 1.
- No cpt episode has `metadata.split: "cpt"`.
- Quarantine episodes with `metadata.split: "sft"`: `1d47fe41d7c98207`, `30f1260c8e387714`, `47f552c39ae342da`, `92eeee01d17788f6`.
- Cpt episodes with `metadata.split: "sft"`: `4c221252606fe08d`, `89150904b2e13f8d`, `af82dfea5bc30ba5`, `e1f0e904f102cca4`.
- Cpt episodes with `metadata.split: "legacy_unplanned"`: `7bd0a927168a14f3`, `a0b5794e7403ed3d`, `b8d783f57b4b84eb`, `b9e9143d07b01282`, `d6f9cc39994bea23`, `ebaa0de9c4092fd4`.
- `e26dcadd33b6e8a6` is in sft tier, but `evidence/briefing_policy.json` has `sft_eligible: false`.

### Attempt count inconsistencies

- `af82dfea5bc30ba5`: `metadata.attempts: 7`.
- `4c221252606fe08d`: `metadata.attempts: 1`, same 6-provider-error pattern.
- `e1f0e904f102cca4`: `metadata.attempts: 1`, same 6-provider-error pattern.
- `a0b5794e7403ed3d`: `metadata.attempts: 2`, raw has 4 segments.
- `af381a10e779f1a2`: `metadata.attempts: 2`, raw has 4 segments.
- `4f8401a368bba994`: `metadata.attempts: 1`, raw has 2 segments.

### Tool message fields

- All 2,669 tool messages have `error: null`.
- 77 sample tool outputs start with `Tool execution failed` or `Blocked:`; all 77 have `error: null`.
- All 2,669 tool messages have extra fields: `error`, `truncated`, `duration_ms`, `name`, `tool_call_id`.
- 152 tool messages also have `original_chars` and `dropped_chars`.
- All tool calls duplicate `name` and `arguments` at top level and inside `function`.

### Raw/sample tool-name mismatch

- Raw tool-call names: `bash` 1182, `read` 891, `edit` 339, `grep` 256, `execute` 112, `todo_write` 102, `todowrite` 75, `write` 32, `glob` 4, `todoread` 1.
- Sample tool-call names: `bash` 1161, `read` 794, `edit` 303, `grep` 225, `todo_write` 157, `write` 24, `glob` 4, `todoread` 1.
- Raw uses `execute` and `todowrite`; samples use only `bash` and `todo_write`.

### Duplicated and bloated metadata

- `metadata` repeats `model`, `session_id`, `tool_calls`, `similarity`/`composite_similarity`.
- `provenance` repeats header fields and includes `ticket_summary`.
- `verification` repeats `composite_similarity` and `line_similarity`.
- `metadata.tool_output_policy` repeats a long policy block in every sample.
- Sample `metadata` total size: 67,168 bytes across 76 samples.

### Inconsistent success labels

- `finalization.outcome: "valid"` for all 76 episodes, including `21721c8be6eec2d5` and `4f8401a368bba994` (`iteration_cap`, no final answer).
- `verification.passed: true` for all 76 episodes.
- `verify.py` passes 76/76 without checking `terminal_state`, `ends_with_final_answer`, or raw `done` errors.

## 14. Documentation statements that do not match data

- `README.md`: "The supervision is the whole session in order." False for the 9 segmented episodes in section 1 and the dropped call in `b37ef87e467d64e6`.
- `README.md`: "No message content is summarized or rewritten." False for the 8 episodes in section 8.
- `DATA_CARD.md`: "Tool results in samples keep at most 8,000 characters." False. Sample tool output maximum is 8,124 characters (`21721c8be6eec2d5` message 138).
- `DATA_CARD.md`: "The model is recorded per episode in `provenance.model`." Raw `4c221252606fe08d`, `af82dfea5bc30ba5`, and `e1f0e904f102cca4` contain 7 different model route names across provider failovers. `611e35323caaf082` raw model is `empero_qwen38_27b_fp8/stealth/space-bunny-alpha`; `provenance.model` is `stealth/space-bunny-alpha`.
- `FLOW_COMPLIANCE.md` states `e26dcadd33b6e8a6` sample is withheld for taint. Current repo exports the sample in sft tier with `outcome: "valid"` and `export_committed: true`.

## 15. Re-export facts

- Commit `a4adebe` changed all 76 sample files by removing one `system` message each.
- All other sample messages, tool calls, metadata, tools, provenance, and verification are identical to `a4adebe^`.
- Catalog total messages changed from 4,953 to 4,877.
- All 76 catalog rows changed.
- `finalization.json`: `raw_sha256` same in 76/76; `sample_sha256` changed in 76/76.
- Raw `.episode.jsonl` files have only one commit each: `ca44a11 Initial dataset release`.
- The 8 sample/raw text differences in section 8 already existed in `ca44a11`; they did not come from `a4adebe`.
