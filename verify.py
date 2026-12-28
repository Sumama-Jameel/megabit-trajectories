#!/usr/bin/env python3
"""Offline verifier for MegaBit Trajectories schema 2.

It checks every record, hash, source range, split, count, and ledger entry.
When the private raw logs are present locally, it also checks that each
record's recorded raw sha256 equals the real raw file.  The public tree does
not contain raw logs.

Usage:
    python3 verify.py
    python3 verify.py --quiet
    python3 verify.py --require-raw
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
from record_contract import (  # noqa: E402
    POOLS, SCHEMA_VERSION, POLICY_VERSION, SFT_BLOCKERS, TRAIN_BLOCKERS,
    validate_record,
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_single_jsonl(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    raise ValueError("record is not an object")
                return rec
    raise ValueError("record file is empty")


def verify_corpus(root: Path, require_raw: bool = False) -> dict:
    problems: list[str] = []

    def bad(msg: str) -> None:
        problems.append(msg)

    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    counts = json.loads((root / "counts.json").read_text(encoding="utf-8"))
    ledger_doc = json.loads((root / "ledger.json").read_text(encoding="utf-8"))
    if catalog.get("schema") != 2 or catalog.get("policy_version") != POLICY_VERSION:
        bad("catalog schema/policy mismatch")
    if counts.get("schema") != 2:
        bad("counts schema mismatch")
    if ledger_doc.get("policy_version") != POLICY_VERSION:
        bad("ledger policy mismatch")

    split_rows: dict[str, dict] = {}
    split_by_pool: dict[str, list[dict]] = {}
    for pool in POOLS:
        doc = json.loads((root / "splits" / f"{pool}.json").read_text(encoding="utf-8"))
        rows = doc.get("records") or []
        if doc.get("tier") != pool:
            bad(f"splits/{pool}.json has wrong tier")
        if doc.get("count") != len(rows):
            bad(f"splits/{pool}.json count mismatch")
        if doc.get("messages") != sum(int(r.get("messages", 0)) for r in rows):
            bad(f"splits/{pool}.json messages mismatch")
        if doc.get("tool_calls") != sum(int(r.get("tool_calls", 0)) for r in rows):
            bad(f"splits/{pool}.json tool_calls mismatch")
        split_by_pool[pool] = rows
        for row in rows:
            rid = row.get("record_id")
            if not rid or rid in split_rows:
                bad(f"duplicate/missing record id {rid!r}")
            split_rows[rid] = row

    episodes = sorted(p for p in (root / "episodes").iterdir()
                      if p.is_dir() and (p / "finalization.json").is_file())
    verified_records = 0
    quarantined_checked = 0
    quarantined_metadata_only = 0
    raw_checked = 0
    ledger_all: list[dict] = []
    seen_records: dict[str, dict] = {}
    all_messages = 0
    all_tool_calls = 0
    oracle_removed_checked = 0
    provider_events_checked = 0
    max_tool_chars = 0
    pool_counter: Counter[str] = Counter()
    outcome_counter: Counter[str] = Counter()
    tool_names: Counter[str] = Counter()

    for ep in episodes:
        tid = ep.name
        try:
            fin = json.loads((ep / "finalization.json").read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            bad(f"{tid}: unreadable finalization: {exc}")
            continue
        if fin.get("schema_version") != SCHEMA_VERSION:
            bad(f"{tid}: wrong finalization schema_version")
        if fin.get("task_id") != tid:
            bad(f"{tid}: task_id mismatch")
        raw_sha = str(fin.get("raw_sha256") or "")
        if len(raw_sha) != 64:
            bad(f"{tid}: invalid raw_sha256")
        raw_path = root / "private" / "raw" / tid / f"{tid}.episode.jsonl"
        if raw_path.is_file():
            if sha256_file(raw_path) != raw_sha:
                bad(f"{tid}: private raw sha256 mismatch")
            else:
                raw_checked += 1
        elif require_raw:
            bad(f"{tid}: required private raw log is missing")

        ledger = fin.get("ledger") or []
        ledger_all.extend(ledger)
        # Attempts must cover the raw range exactly once.
        expected_start = 0
        for row in sorted(ledger, key=lambda r: int(r.get("attempt_index", -1))):
            if int(row.get("event_start", -1)) != expected_start:
                bad(f"{tid}: attempt event range has a gap/overlap")
            expected_start = int(row.get("event_end", -1))
        if expected_start != int(fin.get("raw_events", -1)):
            bad(f"{tid}: attempt ranges do not end at raw_events")
        if sum(int(x.get("raw_tool_calls", 0)) for x in ledger) \
                != int(fin.get("raw_tool_calls", -1)):
            bad(f"{tid}: ledger raw tool-call total mismatch")
        fin_records = fin.get("records") or []
        if len(fin_records) != len([r for r in ledger if r.get("exported")]):
            bad(f"{tid}: exported ledger rows differ from records")
        led_by_rid = {r.get("record_id"): r for r in ledger
                      if r.get("exported")}
        for rr in fin_records:
            rid = rr.get("record_id")
            row = split_rows.get(rid)
            if row is None:
                bad(f"{tid}: record {rid} is not in any split")
                continue
            if row != rr:
                bad(f"{tid}: split row differs from finalization row for {rid}")
            use = rr.get("use")
            if use != row.get("use"):
                bad(f"{tid}: split pool mismatch for {rid}")
            if use == "quarantine":
                rel = rr.get("private_path")
                path = root / rel if rel else None
            else:
                rel = rr.get("path")
                path = root / rel if rel else None
                if not rel or rel.startswith("private/"):
                    bad(f"{tid}: public record {rid} has a private/missing path")
            if path is None or not path.is_file():
                if use == "quarantine" and not require_raw:
                    # A public clone has quarantine metadata but not the private
                    # record. Count it from the manifest; --require-raw checks
                    # the file itself.
                    quarantined_metadata_only += 1
                    verified_records += 1
                    all_messages += int(rr.get("messages", 0))
                    all_tool_calls += int(rr.get("tool_calls", 0))
                    pool_counter[use] += 1
                    outcome_counter[str(rr.get("outcome"))] += 1
                    if rid in seen_records:
                        bad(f"duplicate record {rid}")
                    seen_records[rid] = {"id": rid, "audit": {"use": use}}
                    continue
                bad(f"{tid}: record file missing for {rid}")
                continue
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != rr.get("sha256"):
                bad(f"{tid}: record sha256 mismatch for {rid}")
            if len(data) != rr.get("bytes"):
                bad(f"{tid}: record byte count mismatch for {rid}")
            try:
                rec = json.loads(data.decode("utf-8").strip())
            except Exception as exc:  # noqa: BLE001
                bad(f"{tid}: unreadable record {rid}: {exc}")
                continue
            for p in validate_record(rec):
                bad(f"{rid}: {p}")
            if rec.get("id") != rid or rec.get("episode_id") != tid:
                bad(f"{tid}: record identity mismatch for {rid}")
            audit = rec.get("audit") or {}
            oracle_removed_checked += int(
                audit.get("oracle_test_calls_removed") or 0)
            provider_events_checked += int(
                audit.get("provider_events_removed") or 0)
            if audit.get("use") != use or audit.get("outcome") != rr.get("outcome"):
                bad(f"{rid}: audit disagrees with manifest")
            if audit.get("message_count") != len(rec.get("messages") or []):
                bad(f"{rid}: message_count mismatch")
            calls = sum(len(m.get("tool_calls") or [])
                        for m in rec.get("messages") or []
                        if m.get("role") == "assistant")
            if calls != audit.get("tool_calls") or calls != rr.get("tool_calls"):
                bad(f"{rid}: tool-call count mismatch")
            if len(rec.get("messages") or []) != rr.get("messages"):
                bad(f"{rid}: manifest message count mismatch")
            src = rec.get("source") or {}
            if src.get("raw_sha256") != raw_sha:
                bad(f"{rid}: source raw_sha256 differs from finalization")
            lrow = led_by_rid.get(rid)
            if not lrow:
                bad(f"{rid}: no exported ledger row")
            else:
                if src.get("event_start") != lrow.get("event_start") \
                        or src.get("event_end") != lrow.get("event_end"):
                    bad(f"{rid}: source range differs from ledger")
                if calls != lrow.get("tool_calls"):
                    bad(f"{rid}: call count differs from ledger")
            # Training records must not carry internal exposure or egress.
            # validate_record also checks this; keep an explicit release gate.
            if use in {"sft", "cpt"} and audit.get("reasons"):
                blockers = set(audit.get("reasons") or [])
                forbidden = SFT_BLOCKERS if use == "sft" else TRAIN_BLOCKERS
                if blockers & forbidden:
                    bad(f"{rid}: training record carries a blocker")
            for m in rec.get("messages") or []:
                if m.get("role") == "tool":
                    max_tool_chars = max(max_tool_chars,
                                         len(str(m.get("content") or "")))
            for m in rec.get("messages") or []:
                if m.get("role") != "assistant":
                    continue
                for c in m.get("tool_calls") or []:
                    tool_names[str((c.get("function") or {}).get("name") or "")] += 1
            verified_records += 1
            if use == "quarantine":
                quarantined_checked += 1
            all_messages += len(rec.get("messages") or [])
            all_tool_calls += calls
            pool_counter[use] += 1
            outcome_counter[str(audit.get("outcome"))] += 1
            if rid in seen_records:
                bad(f"duplicate record {rid}")
            seen_records[rid] = rec

    if len(seen_records) != len(split_rows):
        bad("split records and record files differ in count")
    if catalog.get("episodes") != len(episodes):
        bad("catalog episode count mismatch")
    if catalog.get("records_count") != len(split_rows):
        bad("catalog record count mismatch")
    cat_by_id = {r.get("record_id"): r for r in catalog.get("records") or []}
    if set(cat_by_id) != set(split_rows):
        bad("catalog record ids differ from split ids")
    for rid, row in split_rows.items():
        if cat_by_id.get(rid) != row:
            bad(f"catalog row differs from split row for {rid}")

    if counts.get("episodes") != len(episodes):
        bad("counts.episodes mismatch")
    if counts.get("records") != len(split_rows):
        bad("counts.records mismatch")
    if counts.get("attempts") != len(ledger_all):
        bad("counts.attempts mismatch")
    if counts.get("messages") != all_messages:
        bad("counts.messages mismatch")
    if counts.get("tool_calls") != all_tool_calls:
        bad("counts.tool_calls mismatch")
    if counts.get("raw_tool_calls") != sum(
            int(x.get("raw_tool_calls", 0)) for x in ledger_all):
        bad("counts.raw_tool_calls mismatch")
    if counts.get("by_pool") != {k: pool_counter.get(k, 0) for k in POOLS}:
        bad("counts.by_pool mismatch")
    if ledger_doc.get("attempts") != ledger_all:
        bad("global ledger differs from per-episode ledgers")
    raw_total = sum(int(x.get("raw_tool_calls", 0)) for x in ledger_all)
    exported_total = sum(int(x.get("tool_calls", 0)) for x in ledger_all)
    if quarantined_metadata_only == 0:
        if exported_total + oracle_removed_checked != raw_total:
            bad("raw tool-call total differs from exported plus oracle-redacted calls")
        if counts.get("oracle_test_calls_removed") != oracle_removed_checked:
            bad("counts.oracle_test_calls_removed mismatch")
        if counts.get("provider_events_removed") != provider_events_checked:
            bad("counts.provider_events_removed mismatch")
    elif exported_total + oracle_removed_checked > raw_total:
        bad("exported plus oracle-redacted calls exceed raw tool calls")

    return {
        "problems": problems,
        "episodes": len(episodes),
        "records": verified_records,
        "public_records": sum(pool_counter[p] for p in
                              ("sft", "cpt", "research")),
        "quarantine_checked": quarantined_checked,
        "quarantine_metadata_only": quarantined_metadata_only,
        "raw_checked": raw_checked,
        "messages": all_messages,
        "tool_calls": all_tool_calls,
        "raw_tool_calls": sum(int(x.get("raw_tool_calls", 0))
                              for x in ledger_all),
        "oracle_test_calls_removed": oracle_removed_checked,
        "pools": dict(pool_counter),
        "outcomes": dict(outcome_counter),
        "max_tool_chars": max_tool_chars,
        "distinct_tools": sorted(tool_names),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--require-raw", action="store_true")
    ap.add_argument("--corpus", default=str(ROOT))
    args = ap.parse_args(argv)
    root = Path(args.corpus).resolve()
    try:
        report = verify_corpus(root, require_raw=args.require_raw)
    except Exception as exc:  # noqa: BLE001
        print(f"verify failed to read corpus: {exc}", file=sys.stderr)
        return 2
    if report["problems"]:
        for p in report["problems"][:100]:
            print("FAIL:", p, file=sys.stderr)
        if len(report["problems"]) > 100:
            print(f"... and {len(report['problems']) - 100} more", file=sys.stderr)
        return 1
    if not args.quiet:
        print(json.dumps({k: v for k, v in report.items()
                          if k != "problems"}, indent=2, sort_keys=True))
    else:
        print(f"{report['records']}/{report['records']} records verified; "
              f"{report['episodes']} episodes; {report['raw_tool_calls']} raw "
              f"tool calls accounted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
