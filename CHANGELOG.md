# Changelog

Every entry names the defect it closes and the file that closes it. Versions are
of this packaging; the underlying episodes keep their own export dates.

## v3.3, 2026-12-05

The trajectory content is unchanged: 72 episodes, 2,482 shipped calls, the same
splits. One metadata count was wrong and was repaired; everything else below is
a gate or a repair to a tool. `schema/dataset.v3.schema.json` moves to contract
version 2026-12-05.

### Defects closed

- **D16, a metadata count contradicted its own messages.** `b37ef87e467d64e6`
  shipped 44 calls while `metadata.tool_calls` said 45. The 45th was the broken
  grep call excluded from v1 and kept in `sample_v2`. The field now says 44 in
  v1; v2 stays at 45. `metadata.attempt_segments` and `finalization.json` keep
  45 because they describe the raw attempt. L21 recomputes every derived
  metadata field from `messages[]`, so the class of defect is closed, not just
  the one row. Digests moved in `finalization.json`, `evidence/manifest.json`,
  `catalog.json`, `splits/cpt.json`, `redaction_map.json` and the release.
- **D17, `retag_tools.py` renamed only the flat tool name.** A retagged sample
  carried `name: view` beside `function.name: read`, and `--check` looked only
  at the flat name. The tool now renames both, checks both, checks tool result
  names against their calls, rewrites a shipped `sample_v2` as well, and
  refreshes recorded sample digests in catalog, splits and the redaction map.
  It also drops identity entries from the alias table (`todoread` is a canonical
  name, not an alias) and writes U+2028/U+2029 as JSON escapes, so a renamed
  tree still passes the text-hygiene and tool-name levels.
  `--selftest` proves rename/check/inverse-rename is byte identical.
- **D18, the validator did not enforce the shape strict readers need.**
  Message content could be null on a call turn, flat and nested arguments could
  disagree, a tool result could name a different tool than its call, results
  could arrive after another turn, two assistant turns could sit together, and
  a duplicated final narration could pass. L2, L3, L4, L5, L18 and L23 now
  reject all of those. The rules live once in `scripts/message_shape.py`;
  `check_shape.py`, `verify.py` and `validate.py` all use them.
- **D19, the kept-rejection sample was only lightly checked.** L22 applies the
  full structural rules to `sample_v2.jsonl` and requires every kept rejection
  to keep its raw text and a paired `error: rejected` tool result.
- **D20, the redaction map had gone stale.** Its byte offsets were recorded
  before a later sample rebuild moved the metadata, and six `after_sha256`
  values no longer matched the files. `scripts/sanitize_paths.py --refresh-map`
  re-anchors offsets from the frozen tag by recorded digest and recomputes the
  file digests. Three rows whose local clone path was replaced by the canonical
  GitHub URL and one entry for a withdrawn report were dropped: there is no
  replacement left in the published bytes to account for. `scripts/rehash.py`
  now checks and refreshes `after_sha256` and refuses a repair that changes a
  sample's byte length, because offsets would silently move.
- **D21, the gate could not prove itself.** `validate.py --selftest` runs sixteen
  synthetic cases (one per known shape defect plus clean v1 and v2 fixtures)
  and fails if any expected code does not fire. `retag_tools.py --selftest`
  covers the rename round trip. Both run in `make check` and in CI.

### Scope

No episode, call, failure, rejection, ticket, tool result or split row was
removed. No message content was rewritten. Fine-tuning recipes, evaluation
harnesses and no-tool mixture data stay in `megabit-finetune`.

## v3.2, 2026-12-04

The trajectory content is unchanged. Everything below is delivery, selection,
provenance and proof. `forensic/baseline.json` records the tree as audited, and
`dataset-v3.1-frozen` tags it in git, so any repair here is reversible with
`make rollback`.

### Selection

- **D01, the split was not materialised.** `training_manifest.json` was a flat list
  of 72 files, so a trainer trained on archived and research rows. Replaced by
  `splits/{sft,cpt,research,quarantine}.json` and `catalog.json`, built by
  `scripts/build_splits.py` from `schema/split.rules.json`. The measured result is
  62 cpt, 2 sft, 2 research, 6 quarantine.
- **D02, eligibility was defined twice and the definitions disagreed.** One row was
  in the `sft` split and marked `sft_eligible: false`, and `splits/sft.json` meant
  six different things depending on which file was read. `splits/sft.json` is now
  the only statement of instruction-tuning eligibility. A false git-guidance row in
  `sft` must carry `flags.negative_example`, and `validate.py` fails otherwise.
- **D12, the corpus could not teach what it was sold as teaching.** Coverage is now
  a promise with a measurement: `specs/coverage_targets.json` lists nine dimensions
  and `scripts/audit_value.py` fails the build when one falls below its minimum.

### Provenance and identity

- **D03, archive rows contradicted their own finalisation records.** Four rows
  carried `tests_passed: null` and `attempts: null` while the sample said the tests
  passed and the session took one attempt. `scripts/reconcile_index.py` makes
  `episodes/index.json` a copy of the record, not a second opinion, and writes
  `reports/reconcile.json` listing every value it changed.
- **D04 and D13, a local clone name became the repository identity.** Three rows
  recorded `repo_name: click-45ec183d5a` and a `repo_url` under a home directory,
  splitting one repository into two in every count that grouped by repo.
  `reconcile_index.py` strips a cache suffix and takes the canonical URL from
  another episode that names the same repository, and refuses to guess when no
  episode does. All 72 rows now resolve to a GitHub URL.
- **D05, home paths in metadata.** 473 absolute paths across 354 files are now
  `<engine>` or `<workspace>`. `scripts/sanitize_paths.py` records the digest and
  byte offset of each removed string in `redaction_map.json`; the originals stay in
  git at the frozen tag. `--revert` restores them.
- **D06, home paths inside trajectory content.** Message content and raw logs are
  the record of what the model saw, so they are inventoried in
  `forensic/content_path_inventory.json` and never rewritten. `validate.py` level
  L10 fails when an occurrence appears that the inventory does not list.
- **Served model and configured model were never distinguished.** A reviewer
  compared `provenance.model` with `config.snapshot.json` and found eleven
  disagreements, which read as a labelling bug. Both were correct: the snapshot
  records what the run asked for, the request log records what the provider
  served after routing or failover. `episodes/models.json` now records both plus
  the routing prefix for every episode, `validate.py` recomputes all three, and
  the data card explains it.
- **D15, a digest that looked self referential.** `episodes/tools.json` carries
  `sha256` of the tools array in canonical JSON, not of its own file. It is now
  proven by L6 on every run, and the file's own digest is published separately in
  `metrics.json`. The field is unchanged because 72 samples reference it.

### Delivery

- **D07, the release manifest was not a function of the repository.** Its `root`
  field named a temporary build directory, and its 2,583 file paths were relative
  to that directory rather than to the repository.
  `scripts/release.py` builds the archive from an explicit include list with fixed
  timestamps and sorted entries, so two builds are byte identical, and
  `scripts/verify_release.py` reimplements every check without importing the
  builder.
- **D08, the shipped zip contradicted its own manifest.** The v3 archive still
  contained `REMEDIATION_REPORT_2026-11-17.md`, a withdrawn document, and had two
  more entries than its manifest listed. The old archive is withdrawn from the
  tree (its digest is kept in `forensic/baseline.json`), the v3.2 archive is
  rebuilt from the tree, and the verifier rejects any archive containing a
  withheld document.
- **D13, tooling logs recorded as produced files.** Two episodes listed a pytest log
  in `produced_diff_artifacts`. They are now in `metadata.tooling_artifacts`, which
  says what they are, and L19 fails when a log is listed as a source change.
- **D11, evidence was incomplete for the documented schema.** Six episodes shipped
  no `file_match_report.json`. `scripts/derive_file_match.py` builds those from the
  produced and target file lists already in their `evidence/manifest.json`, marked
  `derived: true`. `scripts/check_evidence.py` now checks all 72 against the
  required set and fails when a trainable row is missing anything.

### Numbers and proof

- **D09, documentation drift, measured.** README claimed 591 repaired parallel
  blocks (455 by measurement), a 0.5723 line median (0.5670), 33/32/1 models
  (37/34/1), six repositories (five), and "every episode is verified" when four
  were archived. The per-episode table mixed raw event counts with sample counts:
  row `0571b7eb5d6b7555` showed 134 calls where the sample holds 42.
  Every table is now rendered from `metrics.json` by `scripts/render_docs.py`, and
  `validate.py` L20 fails when a block is stale.
- **D10, metrics asserted in prose and stored twice.** `metrics.json` is the single
  source, `counts.json` is generated from it, and the two duplicate fields that
  remain (`similarity` beside `composite_similarity`) are gated for equality in L2
  and L12 instead of being deleted, so existing readers keep working.
- **D14, no gate.** `Makefile` runs twelve checks; `.github/workflows/audit.yml`
  runs them on every push and rebuilds the archive.

### Also fixed

- `verify.py` checks `catalog.json` instead of the retired `training_manifest.json`.
- `episodes/index.json` no longer carries the four silent `similarity` divergences
  found in the archive rows.
- `counts.json` reported 100 reasoning events; the corpus has 61.
- `episodes/tools.json` `truncation.max_message_chars` (8,131) and the observed
  maximum (8,124) are now reported as two separate numbers, because they are two
  different things.
- Stale generated reports are gone from the tree: `verify_report.json` (superseded
  by `verify.py` and `reports/validate.json`) and `secret_scan.json` (a scan of a
  tree that no longer exists). Audit output is regenerated per run and gitignored.
  `remediation_manifest.json` stays, because it is the ledger of the November
  remediation rather than a report about the current tree.

### Known and stated, not fixed

- Four episodes carry reasoning; 68 do not. Thinking was not captured at this
  corpus version, so this is pretraining material.
- Two rows record `source_verified: false` because the task record had no SPDX id.
  The conservative verdict is kept, and the reason travels with the row.
- The supervised tier is two rows. That is a sample of the format, not a set.
