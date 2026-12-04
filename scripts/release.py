#!/usr/bin/env python3
"""Build the published archive, deterministically.

The v3 archive was assembled by hand. It still contained
``REMEDIATION_REPORT_2026-11-17.md``, a document that had been withdrawn from the
repository, and its manifest named ``/tmp/mb-corpus-v3/corpus`` as the root, so a
consumer could not reproduce it.

This script owns the archive:

    an explicit include list, so a withdrawn file cannot ride along
    fixed timestamps and permissions, so two builds are byte identical
    a manifest listing every file with its sha256, and a tree digest
    an optional HMAC signature, when a release key is present

Outputs, all in ``dist/`` plus two files at the repository root:

    dist/megabit-trajectories-v<version>.zip
    dist/megabit-trajectories-v<version>.zip.sha256
    release_manifest.json
    release_manifest.sig          only when keys/release_hmac.key exists

Usage:

    python3 scripts/release.py --init-key     create the signing key once
    python3 scripts/release.py                build
    python3 scripts/release.py --check        fail unless dist matches a fresh build

Exit codes: 0 built or current, 1 drift in check mode, 2 cannot run.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "3.2"
ZIP_NAME = f"megabit-trajectories-v{VERSION}.zip"
DIST = ROOT / "dist"
MANIFEST = ROOT / "release_manifest.json"
SIG = ROOT / "release_manifest.sig"
KEY = ROOT / "keys" / "release_hmac.key"
FIXED_TIME = (1980, 1, 1, 0, 0, 0)

INCLUDE_FILES = [
    "README.md", "DATA_CARD.md", "TOOLS.md", "CASE_STUDY.md",
    "THIRD_PARTY_NOTICES.md", "CHANGELOG.md", "LICENSE", ".gitignore",
    "Makefile", "catalog.json", "metrics.json", "counts.json",
    "redaction_map.json",
    "verify.py", "check_shape.py", "convert_formats.py", "retag_tools.py",
    "merge_parallel_calls.py",
    "forensic/baseline.json", "forensic/content_path_inventory.json",
]
INCLUDE_DIRS = ["episodes", "splits", "schema", "specs", "scripts"]
EXCLUDED_PARTS = {".git", "dist", "reports", "keys", "__pycache__",
                  ".pytest_cache", ".ruff_cache", "node_modules"}
# Named here so a regression is loud: none of these may ever be published.
FORBIDDEN_PATHS = [
    "REMEDIATION_REPORT_2026-11-17.md",
    "forensic/baseline.json.lock",
]


def epoch() -> int:
    value = os.environ.get("SOURCE_DATE_EPOCH")
    if value:
        return int(value)
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%ct"], cwd=ROOT,
                             capture_output=True, text=True, check=True)
        return int(out.stdout.strip())
    except (subprocess.CalledProcessError, ValueError):
        return 1764806400  # 2026-12-04T00:00:00Z


def iso(epoch_seconds: int) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(epoch_seconds, datetime.timezone.utc) \
        .strftime("%Y-%m-%dT%H:%M:%SZ")


def collect() -> list[tuple[str, bytes]]:
    entries: list[tuple[str, bytes]] = []
    for name in INCLUDE_FILES:
        path = ROOT / name
        if not path.is_file():
            raise SystemExit(f"release cannot run: {name} is missing")
        entries.append((name, path.read_bytes()))
    for directory in INCLUDE_DIRS:
        base = ROOT / directory
        if not base.is_dir():
            raise SystemExit(f"release cannot run: {directory}/ is missing")
        for path in sorted(base.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts:
                continue
            if any(part in EXCLUDED_PARTS for part in path.parts):
                continue
            rel = path.relative_to(ROOT).as_posix()
            entries.append((rel, path.read_bytes()))
    entries.sort(key=lambda item: item[0])
    names = {rel for rel, _ in entries}
    for forbidden in FORBIDDEN_PATHS:
        if forbidden in names:
            raise SystemExit(f"release refuses: {forbidden} must not ship")
    if not any(rel.startswith("episodes/") and rel.endswith(".sample.jsonl")
               for rel in names):
        raise SystemExit("release refuses: no samples in the archive")
    return entries


def write_zip(path: Path, entries: list[tuple[str, bytes]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9) as archive:
        for rel, data in entries:
            info = zipfile.ZipInfo(rel, date_time=FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest


def tree_digest(entries: list[tuple[str, bytes]]) -> str:
    h = hashlib.sha256()
    for rel, data in entries:
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        h.update(hashlib.sha256(data).hexdigest().encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def sign(manifest_body: bytes) -> dict | None:
    if not KEY.exists():
        return None
    key = KEY.read_bytes().strip()
    digest = hmac.new(key, manifest_body, hashlib.sha256).hexdigest()
    return {
        "algorithm": "hmac-sha256",
        "key_id": hashlib.sha256(key).hexdigest()[:16],
        "value": digest,
    }


def build_manifest(entries: list[tuple[str, bytes]], zip_digest: str,
                   epoch_seconds: int) -> dict:
    files = [{"path": rel, "bytes": len(data),
              "sha256": hashlib.sha256(data).hexdigest()} for rel, data in entries]
    manifest = {
        "kind": "megabit.release.manifest",
        "schema": 2,
        "version": VERSION,
        "zip": ZIP_NAME,
        "zip_sha256": zip_digest,
        "epoch": epoch_seconds,
        "generated_at": iso(epoch_seconds),
        "file_count": len(files),
        "total_bytes": sum(item["bytes"] for item in files),
        "tree_sha256": tree_digest(entries),
        "files": files,
        "excluded_parts": sorted(EXCLUDED_PARTS),
        "forbidden_paths": FORBIDDEN_PATHS,
        "note": "Built by scripts/release.py. Two builds from the same tree are byte identical: fixed timestamps, sorted entries, no wall clock.",
    }
    body = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    manifest["signature"] = sign(body)
    return manifest


def write_outputs(manifest: dict) -> None:
    MANIFEST.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
    if manifest.get("signature"):
        SIG.write_text(f"hmac-sha256:{manifest['signature']['value']}\n",
                       encoding="utf-8")
    elif SIG.exists():
        SIG.unlink()


def build() -> dict:
    entries = collect()
    zip_path = DIST / ZIP_NAME
    zip_digest = write_zip(zip_path, entries)
    (DIST / f"{ZIP_NAME}.sha256").write_text(
        f"{zip_digest}  {ZIP_NAME}\n", encoding="utf-8")
    manifest = build_manifest(entries, zip_digest, epoch())
    write_outputs(manifest)
    return manifest


def init_key() -> int:
    if KEY.exists():
        print(f"{KEY.relative_to(ROOT)} already exists")
        return 0
    KEY.parent.mkdir(parents=True, exist_ok=True)
    KEY.write_bytes(os.urandom(32).hex().encode() + b"\n")
    KEY.chmod(0o600)
    print(f"wrote {KEY.relative_to(ROOT)}; it is gitignored and never published")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the release archive")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--init-key", action="store_true")
    args = parser.parse_args()
    if args.init_key:
        return init_key()
    try:
        entries = collect()
        zip_path = DIST / ZIP_NAME
        if args.check:
            if not zip_path.exists():
                print(f"FAIL {zip_path.relative_to(ROOT)} missing")
                return 1
            fresh_entries = entries
            expected = DIST / f"{ZIP_NAME}.expected"
            digest = write_zip(expected, fresh_entries)
            same = expected.read_bytes() == zip_path.read_bytes()
            expected.unlink()
            recorded = json.loads(MANIFEST.read_text(encoding="utf-8"))
            problems = []
            if not same:
                problems.append("archive on disk differs from a fresh build")
            if recorded.get("zip_sha256") != digest:
                problems.append("manifest zip_sha256 differs from a fresh build")
            if recorded.get("tree_sha256") != tree_digest(fresh_entries):
                problems.append("manifest tree_sha256 differs from the tree")
            for problem in problems:
                print(f"FAIL {problem}")
            if problems:
                return 1
            print(f"release current: {len(fresh_entries)} files, sha256 {digest[:16]}")
            return 0
        manifest = build()
        print(f"built {ZIP_NAME}: {manifest['file_count']} files, "
              f"{manifest['total_bytes']:,} bytes, sha256 {manifest['zip_sha256'][:16]}")
        if manifest.get("signature"):
            print(f"signed with key {manifest['signature']['key_id']}")
        else:
            print("unsigned: no keys/release_hmac.key, digests only")
        return 0
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"release cannot run: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
