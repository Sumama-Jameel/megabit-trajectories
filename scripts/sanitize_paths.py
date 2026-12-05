#!/usr/bin/env python3
"""Remove workstation paths from the published corpus.

The corpus recorded absolute paths from the machine that produced it:
``/home/<user>/Private/MegaBit/...`` in evidence and provenance, ``/tmp/mb-*``
in build notes. Those paths leak a machine layout, name a user, and point at
directories no consumer has. They are also why a third party cannot rerun the
setup.

What this script will and will not touch is the whole point:

    rewritten   metadata: evidence/*.json, config.snapshot.json,
                setup_state.json, logs/*, verify_report.json, and every field
                of a sample that is not ``messages``
    never       ``*.episode.jsonl`` and the ``messages`` array

Message content is the record of what the model actually saw. Rewriting it
would change the evidence, so it is inventoried instead: the file and count go
into ``forensic/content_path_inventory.json``, every occurrence is reviewed
once, and the validator fails if a new one appears.

Modes:

    --check       report what would change, write nothing
    --apply       rewrite, write redaction_map.json, refresh recorded digests
    --inventory   write forensic/content_path_inventory.json (content only)
    --revert      restore every rewritten file from the frozen tag

No original string is stored in ``redaction_map.json``. Storing it would
recreate the leak. Each record keeps the sha256 of what was removed and the
byte offset, which is enough to prove the edit and to audit it, and the
originals stay in git at ``dataset-v3.1-frozen``.

Usage:

    python3 scripts/sanitize_paths.py --check
    python3 scripts/sanitize_paths.py --apply
    python3 scripts/sanitize_paths.py --revert

Exit codes: 0 clean or applied, 1 findings in check mode, 2 cannot run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP_PATH = ROOT / "redaction_map.json"
INVENTORY_PATH = ROOT / "forensic" / "content_path_inventory.json"
FROZEN_TAG = "dataset-v3.1-frozen"

# Order matters. The engine root is a named namespace, then any other home
# directory becomes a generic workspace, then the build scratch directory.
# A path character never includes a quote, backslash, whitespace or closing
# bracket. The backslash matters most: inside JSON text an embedded quote is
# written \" and eating that backslash produces an unterminated string. A
# parsed-and-redumped substitute would avoid the issue but would reformat every
# shipped file, so the pattern is made escape-safe instead.
PATH_CHARS = r"[^\s\"'`,)\]}\\]"

RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("engine_root", "<engine>",
     re.compile(r"/home/[A-Za-z0-9._-]+/Private/MegaBit(?:" + PATH_CHARS + r"*)?")),
    ("home_dir", "<workspace>",
     re.compile(r"/home/[A-Za-z0-9._-]+(?:" + PATH_CHARS + r"*)?")),
    ("mac_home", "<workspace>",
     re.compile(r"/Users/[A-Za-z0-9._-]+(?:" + PATH_CHARS + r"*)?")),
    ("build_scratch", "<workspace>/build",
     re.compile(r"/tmp/mb-[A-Za-z0-9._-]+(?:" + PATH_CHARS + r"*)?")),
]

CONTENT_SUFFIXES = (".episode.jsonl",)
SKIP_DIRS = {".git", "dist", "reports", "__pycache__", "keys", "node_modules",
             ".pytest_cache", ".ruff_cache"}
SKIP_NAMES = {"PLAN_TRAJECTORIES.md", "REMEDIATION_PLAN_V4.md"}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_text(path.read_text(encoding="utf-8"))


def scrub_text(text: str) -> tuple[str, list[dict]]:
    """Replace path patterns, recording what was removed and where."""
    records: list[dict] = []
    for kind, replacement, pattern in RULES:
        pieces: list[str] = []
        last = 0
        for match in pattern.finditer(text):
            pieces.append(text[last:match.start()])
            pieces.append(replacement)
            records.append({
                "kind": kind,
                "offset": match.start(),
                "removed_sha256": sha256_text(match.group(0)),
                "removed_chars": len(match.group(0)),
                "replacement": replacement,
            })
            last = match.end()
        if records and pieces:
            pieces.append(text[last:])
            text = "".join(pieces)
    return text, records


def messages_span(text: str) -> tuple[int, int]:
    """Byte span of the ``messages`` value inside a one line sample.

    Samples are written by more than one dumper over their history: some escape
    non-ASCII, some do not, so a parse and redump is not byte stable. The scrub
    therefore edits the raw text and simply refuses to touch this span. The span
    is found by brace matching over the raw bytes, which is exact because the
    samples are one JSON object per line.
    """
    key = '"messages"'
    start = text.find(key)
    if start < 0:
        return (0, 0)
    open_paren = text.find("[", start)
    if open_paren < 0:
        return (0, 0)
    depth = 0
    in_string = False
    escaped = False
    for i in range(open_paren, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return (open_paren, i + 1)
    return (0, 0)


def scrub_file_text(name: str, text: str) -> tuple[str, list[dict]]:
    """Scrub metadata text, leaving the messages array untouched."""
    if not name.endswith(".sample.jsonl"):
        return scrub_text(text)
    start, end = messages_span(text)
    if not start and not end:
        return scrub_text(text)
    head, records_head = scrub_text(text[:start])
    tail, records_tail = scrub_text(text[end:])
    for item in records_head:
        item["field"] = "metadata"
    for item in records_tail:
        item["field"] = "metadata"
    return head + text[start:end] + tail, records_head + records_tail


def candidates() -> list[Path]:
    out = []
    for path in sorted(ROOT.rglob("*")):
        if path.is_dir():
            continue
        if any(part in SKIP_DIRS for part in path.parts) or path.name in SKIP_NAMES:
            continue
        if path.suffix in (".zip", ".png", ".jpg", ".sig"):
            continue
        if path.name.endswith(CONTENT_SUFFIXES):
            continue
        if path.suffix not in (".json", ".jsonl", ".ndjson", ".md", ".log",
                               ".txt", ".yaml", ".yml"):
            continue
        out.append(path)
    return out


def has_pattern(text: str) -> bool:
    return any(pattern.search(text) for _, _, pattern in RULES)


def scan() -> list[dict]:
    findings = []
    for path in candidates():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if not has_pattern(text):
            continue
        rel = path.relative_to(ROOT).as_posix()
        clean, records = scrub_file_text(path.name, text)
        if records:
            findings.append({"path": rel, "count": len(records)})
    return findings


def content_inventory() -> dict:
    """Content paths are recorded, never rewritten."""
    files: dict[str, int] = {}
    areas: dict[str, int] = {"raw": 0, "sample_messages": 0}
    for path in sorted((ROOT / "episodes").rglob("*.jsonl")):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel.endswith(".episode.jsonl"):
            hits = sum(len(p.findall(text)) for _, _, p in RULES)
            if hits:
                files[rel] = hits
                areas["raw"] += hits
            continue
        if not rel.endswith(".sample.jsonl"):
            continue
        row = json.loads(text.splitlines()[0])
        hits = sum(len(p.findall(json.dumps(row.get("messages"), ensure_ascii=False)))
                   for _, _, p in RULES)
        if hits:
            files[rel] = hits
            areas["sample_messages"] += hits
    return {
        "kind": "megabit.forensic.content_path_inventory",
        "generated_by": "scripts/sanitize_paths.py --inventory",
        "policy": (
            "Message content and raw episode logs are the record of what the "
            "model saw. They are inventoried here and never rewritten. A new "
            "occurrence fails validate.py L10 until it is reviewed and this "
            "file is regenerated."
        ),
        "files": dict(sorted(files.items())),
        "totals": {"files": len(files), "occurrences": sum(files.values()), **areas},
    }


def refresh_digests(changed: list[str]) -> list[str]:
    """Update every recorded sample digest for files that were rewritten."""
    notes = []
    for rel in changed:
        if not rel.endswith(".sample.jsonl"):
            continue
        episode = Path(rel).parts[1]
        new_digest = sha256_file(ROOT / rel)
        for record in (ROOT / "episodes" / episode / "finalization.json",
                       ROOT / "episodes" / episode / "evidence" / "manifest.json"):
            if not record.exists():
                continue
            doc = json.loads(record.read_text(encoding="utf-8"))
            if doc.get("sample_sha256") == new_digest:
                continue
            doc["sample_sha256"] = new_digest
            record.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                              encoding="utf-8")
            notes.append(f"{record.relative_to(ROOT).as_posix()}: sample_sha256 refreshed")
    return notes


def parses(path: Path, text: str) -> bool:
    try:
        if path.suffix == ".jsonl" or path.suffix == ".ndjson":
            for line in text.splitlines():
                if line.strip():
                    json.loads(line)
        elif path.suffix == ".json":
            json.loads(text)
    except json.JSONDecodeError:
        return False
    return True


def apply() -> int:
    planned: list[tuple[Path, str, str, list[dict]]] = []
    for path in candidates():
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if not has_pattern(text):
            continue
        before = sha256_text(text)
        clean, records = scrub_file_text(path.name, text)
        if not records:
            continue
        if not parses(path, clean):
            print(f"ABORT {path.relative_to(ROOT)}: rewrite would not parse, nothing written")
            return 1
        planned.append((path, text, clean, records))

    changed = []
    records_by_file = {}
    for path, text, clean, records in planned:
        rel = path.relative_to(ROOT).as_posix()
        path.write_text(clean, encoding="utf-8")
        changed.append(rel)
        records_by_file[rel] = {
            "before_sha256": sha256_text(text),
            "after_sha256": sha256_text(clean),
            "occurrences": len(records),
            "replacements": records,
        }
    notes = refresh_digests(changed)
    previous = {}
    if MAP_PATH.exists():
        previous = json.loads(MAP_PATH.read_text(encoding="utf-8")).get("files") or {}
    previous.update(records_by_file)
    doc = {
        "kind": "megabit.redaction.map",
        "schema": 1,
        "generated_by": "scripts/sanitize_paths.py --apply",
        "policy": (
            "Records the sha256, byte offset and length of every removed string. "
            "Original text is not stored here; it stays in git at "
            f"{FROZEN_TAG}."
        ),
        "tag": FROZEN_TAG,
        "rule_kinds": {kind: replacement for kind, replacement, _ in RULES},
        "files": dict(sorted(previous.items())),
        "totals": {
            "files": len(previous),
            "occurrences": sum(v["occurrences"] for v in previous.values()),
        },
    }
    MAP_PATH.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    inv = content_inventory()
    INVENTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    INVENTORY_PATH.write_text(json.dumps(inv, indent=1, sort_keys=True) + "\n",
                              encoding="utf-8")
    print(f"sanitized {len(changed)} file(s), {sum(v['occurrences'] for v in records_by_file.values())} occurrence(s)")
    for note in notes:
        print(f"  {note}")
    print(f"content inventory: {inv['totals']['occurrences']} occurrence(s) in "
          f"{inv['totals']['files']} file(s), recorded not rewritten")
    return 0


def reanchor_by_context(frozen: str, current: str,
                        pending: list[tuple[int, int, str, dict]]) -> list[int]:
    """Locate replacement tokens when the file was rebuilt after sanitizing.

    Context is cut at neighbouring replacement spans, so an adjacent pair of
    removed paths cannot swallow the other one's text.
    """
    offsets: list[int] = []
    counts: dict[str, int] = {}
    for _, _, token, _ in pending:
        counts[token] = counts.get(token, 0) + 1
    positions: dict[str, list[int]] = {
        token: [i for i in range(len(current)) if current.startswith(token, i)]
        for token in counts
    }
    if all(len(positions[token]) == count for token, count in counts.items()):
        used: dict[str, int] = {}
        for _, _, token, _ in pending:
            index = used.get(token, 0)
            offsets.append(positions[token][index])
            used[token] = index + 1
        return offsets
    for index, (pos, length, token, _) in enumerate(pending):
        left = pending[index - 1][0] + pending[index - 1][1] if index else 0
        right = pending[index + 1][0] if index + 1 < len(pending) else len(frozen)
        chosen = None
        for ctx in (48, 160, 512):
            before = frozen[max(left, pos - ctx):pos]
            after = frozen[pos + length:min(right, pos + length + ctx)]
            needle = before + token + after
            found = current.find(needle)
            if found >= 0 and current.find(needle, found + 1) < 0:
                chosen = found + len(before)
                break
        if chosen is None:
            tokens = [i for i in range(len(current))
                      if current.startswith(token, i)]
            if len(tokens) != 1:
                raise ValueError(f"replacement {token!r} is not unique")
            chosen = tokens[0]
        offsets.append(chosen)
    return offsets


def refresh_map() -> int:
    """Re-anchor the recorded byte offsets to the published files.

    The map was written before a later sample rebuild moved the metadata
    farther down the file, so its offsets no longer point at the replacement
    tokens. The original strings still exist at the frozen tag. Find each one
    by its recorded digest, then locate the same context in the current file.
    Only the map changes; no corpus file is rewritten.
    """
    path = MAP_PATH
    if not path.exists():
        print("nothing to refresh: redaction_map.json missing")
        return 2
    doc = json.loads(path.read_text(encoding="utf-8"))
    files = doc.get("files") or {}
    notes: list[str] = []
    obsolete: list[str] = []
    for rel, entry in sorted(files.items()):
        current_path = ROOT / rel
        if not current_path.is_file():
            obsolete.append(rel)
            continue
        try:
            result = subprocess.run(
                ["git", "show", f"{FROZEN_TAG}:{rel}"],
                cwd=ROOT, capture_output=True, text=True)
        except OSError as exc:
            print(f"FAIL {rel}: cannot read the frozen version ({exc})")
            return 1
        if result.returncode != 0:
            print(f"FAIL {rel}: not present at {FROZEN_TAG}")
            return 1
        frozen = result.stdout
        current = current_path.read_text(encoding="utf-8")
        replacements = entry.get("replacements") or []
        if any(current.count(item["replacement"]) == 0 for item in replacements):
            # A later reconciliation removed the path outright (for example a
            # local clone name became a canonical GitHub URL). There is no
            # redaction left in the published bytes to account for.
            obsolete.append(rel)
            continue
        entry["before_sha256"] = sha256_text(frozen)
        pending = []
        seen: dict[str, int] = {}
        for item in entry.get("replacements") or []:
            length = int(item["removed_chars"])
            target = item["removed_sha256"]
            hits = [i for i in range(len(frozen) - length + 1)
                    if sha256_text(frozen[i:i + length]) == target]
            used = seen.get(target, 0)
            if not hits or used >= len(hits):
                print(f"FAIL {rel}: removed text matched {len(hits)} times")
                return 1
            seen[target] = used + 1
            pending.append((hits[used], length, item["replacement"], item))
        pending.sort(key=lambda row: row[0])
        pieces: list[str] = []
        offsets: list[int] = []
        last = 0
        for pos, length, token, _ in pending:
            pieces.append(frozen[last:pos])
            offsets.append(sum(len(piece) for piece in pieces))
            pieces.append(token)
            last = pos + length
        pieces.append(frozen[last:])
        rebuilt = "".join(pieces)
        if rebuilt != current and len(rebuilt) != len(current):
            try:
                offsets = reanchor_by_context(frozen, current, pending)
            except ValueError as exc:
                print(f"FAIL {rel}: {exc}")
                return 1
        for (_, _, token, item), offset in zip(pending, offsets):
            if not current.startswith(token, offset):
                print(f"FAIL {rel}: replacement token is not at offset {offset}")
                return 1
            item["offset"] = offset
        entry["after_sha256"] = sha256_file(current_path)
        notes.append(rel)
    for rel in obsolete:
        files.pop(rel, None)
    doc["files"] = files
    doc["totals"] = {
        "files": len(files),
        "occurrences": sum(int(e.get("occurrences") or 0)
                           for e in files.values()),
    }
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n",
                    encoding="utf-8")
    print(f"re-anchored {len(notes)} redaction records to the published files; "
          f"dropped {len(obsolete)} with no replacement left in the data")
    return 0


def revert() -> int:
    if not MAP_PATH.exists():
        print("nothing to revert: redaction_map.json missing")
        return 2
    doc = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    paths = sorted(doc.get("files") or {})
    if not paths:
        print("nothing to revert")
        return 0
    result = subprocess.run(["git", "checkout", FROZEN_TAG, "--", *paths],
                            cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"revert failed: {result.stderr.strip()}")
        return 2
    MAP_PATH.unlink()
    print(f"restored {len(paths)} file(s) from {FROZEN_TAG}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Sanitize workstation paths")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--inventory", action="store_true")
    group.add_argument("--revert", action="store_true")
    group.add_argument("--refresh-map", action="store_true",
                       help="re-anchor redaction_map.json offsets to published bytes")
    args = parser.parse_args()

    if args.refresh_map:
        return refresh_map()
    if args.revert:
        return revert()
    if args.inventory:
        inv = content_inventory()
        INVENTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        INVENTORY_PATH.write_text(json.dumps(inv, indent=1, sort_keys=True) + "\n",
                                  encoding="utf-8")
        print(f"wrote {INVENTORY_PATH.relative_to(ROOT)}: "
              f"{inv['totals']['occurrences']} occurrence(s) in {inv['totals']['files']} file(s)")
        return 0
    if args.apply:
        return apply()
    findings = scan()
    for row in findings:
        print(f"FAIL {row['path']}: {row['count']} occurrence(s)")
    if findings:
        print(f"\n{len(findings)} file(s) still carry an absolute path")
        return 1
    print("no absolute paths outside message content")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
