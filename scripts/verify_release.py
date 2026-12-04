#!/usr/bin/env python3
"""Verify a release archive without trusting the code that built it.

``release.py`` can be wrong in the same way twice. This script therefore
reimplements the checks from the manifest and the zip alone, using only the
standard library, and never imports the builder.

It answers:

    does every file in the zip match the sha256 in the manifest?
    does the manifest list exactly the files in the zip?
    does the zip's own digest match the sidecar and the manifest?
    does the tree digest recompute?
    is any withheld document inside the archive?
    does any metadata file still carry an absolute path?
    is the signature valid, when a key is present?

Usage:

    python3 scripts/verify_release.py
    python3 scripts/verify_release.py --zip path/to.zip --manifest path/to.json

Exit codes: 0 verified, 1 a check failed, 2 the inputs cannot be read.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ZIP = ROOT / "dist" / "megabit-trajectories-v3.2.zip"
DEFAULT_MANIFEST = ROOT / "release_manifest.json"
KEY = ROOT / "keys" / "release_hmac.key"
FORBIDDEN = ["REMEDIATION_REPORT", "PLAN_TRAJECTORIES", "REMEDIATION_PLAN",
             "keys/", "__pycache__", ".git/"]
PATH_PATTERNS = [re.compile(p) for p in (
    r"/home/[A-Za-z0-9._-]+/", r"/Users/[A-Za-z0-9._-]+/", r"/tmp/mb-")]
TEXT_SUFFIXES = (".json", ".md", ".yaml", ".yml", ".py", ".txt", ".toml")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the release archive")
    parser.add_argument("--zip", default=str(DEFAULT_ZIP))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--require-signature", action="store_true")
    args = parser.parse_args()
    zip_path, manifest_path = Path(args.zip), Path(args.manifest)
    problems: list[str] = []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        archive = zipfile.ZipFile(zip_path)
    except (OSError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
        print(f"verify_release cannot run: {exc}")
        return 2

    files = manifest.get("files") or []
    declared = {item["path"]: item for item in files}
    names = archive.namelist()

    if manifest.get("zip_sha256") != sha(zip_path.read_bytes()):
        problems.append("zip digest differs from manifest zip_sha256")
    sidecar = zip_path.with_suffix(zip_path.suffix + ".sha256")
    if sidecar.exists():
        recorded = sidecar.read_text(encoding="utf-8").split()[0]
        if recorded != manifest.get("zip_sha256"):
            problems.append("sidecar digest differs from manifest zip_sha256")
    else:
        problems.append(f"sidecar missing: {sidecar.name}")

    missing = sorted(set(declared) - set(names))
    extra = sorted(set(names) - set(declared))
    for name in missing[:20]:
        problems.append(f"declared but absent: {name}")
    for name in extra[:20]:
        problems.append(f"present but undeclared: {name}")

    tree = hashlib.sha256()
    total = 0
    for name in sorted(names):
        data = archive.read(name)
        total += len(data)
        item = declared.get(name)
        if item and item.get("sha256") != sha(data):
            problems.append(f"digest mismatch: {name}")
        if item and item.get("bytes") != len(data):
            problems.append(f"size mismatch: {name}")
        tree.update(name.encode("utf-8") + b"\x00" + sha(data).encode("ascii") + b"\n")
        for forbidden in FORBIDDEN:
            if forbidden in name:
                problems.append(f"withheld path in archive: {name}")
        # The validator and the contract name these patterns on purpose, and
        # sanitize_paths is the detector itself. Scanning them would flag the
        # tools that exist to catch leaks.
        scanned = not (name.startswith("scripts/") or name.startswith("schema/"))
        if scanned and name.endswith(TEXT_SUFFIXES) and len(data) < 2_000_000:
            text = data.decode("utf-8", "ignore")
            for pattern in PATH_PATTERNS:
                if pattern.search(text):
                    problems.append(f"absolute path in {name}")
                    break

    if tree.hexdigest() != manifest.get("tree_sha256"):
        problems.append("tree digest differs from manifest tree_sha256")
    if len(files) != manifest.get("file_count"):
        problems.append("manifest file_count differs from its file list")
    if total != manifest.get("total_bytes"):
        problems.append("manifest total_bytes differs from the archive")

    signature = manifest.get("signature")
    if signature:
        body = json.dumps({k: v for k, v in manifest.items() if k != "signature"},
                          sort_keys=True, separators=(",", ":")).encode()
        if not KEY.exists():
            if args.require_signature:
                problems.append("signature present but the key is not available")
        else:
            expected = hmac.new(KEY.read_bytes().strip(), body,
                                hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature.get("value", "")):
                problems.append("signature does not verify")
    elif args.require_signature:
        problems.append("archive is unsigned")

    for problem in problems[:40]:
        print(f"FAIL {problem}")
    if len(problems) > 40:
        print(f"     ... {len(problems) - 40} more")
    if problems:
        return 1
    print(f"release verified: {len(files)} files, {total:,} bytes, "
          f"tree {manifest['tree_sha256'][:16]}, "
          f"{'signed' if signature else 'unsigned'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
