"""Shared policy helpers for MegaBit Trajectories.

The policy lives in ``contract/dataset_policy.json``.  Every tool reads this
one file so rules do not drift between builders, audits, and converters.
Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_POLICY_PATH = ROOT / "contract" / "dataset_policy.json"


def load_policy(path: str | Path | None = None) -> dict[str, Any]:
    policy_path = Path(path) if path else DEFAULT_POLICY_PATH
    return json.loads(policy_path.read_text(encoding="utf-8"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def alias_map(policy: dict[str, Any]) -> dict[str, str]:
    return dict((policy.get("tool_profiles") or {}).get("alias_map") or {})


def canonical_tool_name(name: str, policy: dict[str, Any]) -> str:
    return alias_map(policy).get(name, name)


def truncate_marker(policy: dict[str, Any], original_chars: int,
                    kept_head: int, kept_tail: int, dropped: int,
                    digest: str) -> str:
    prefix = (policy.get("truncation") or {}).get(
        "marker_prefix", "[MEGABIT_TOOL_OUTPUT_TRUNCATED]")
    return (
        f"\n\n{prefix} original_chars={original_chars}; "
        f"kept_head={kept_head}; kept_tail={kept_tail}; "
        f"dropped_chars={dropped}; original_sha256={digest}\n\n"
    )


def truncate_tool_output(content: str,
                         policy: dict[str, Any]) -> dict[str, Any]:
    """Apply the configured output cap and keep an auditable trail.

    Returns a dict with ``content``, ``truncated``, ``original_chars``,
    ``dropped_chars``, and ``original_sha256``.  A short output is unchanged.
    A long output keeps the configured head and tail plus a marker.  The
    stored content never exceeds ``cap_chars``.
    """
    if not isinstance(content, str):
        content = "" if content is None else str(content)
    cfg = policy.get("truncation") or {}
    cap = int(cfg.get("cap_chars", 8000))
    head_limit = int(cfg.get("head_chars", 6000))
    tail_limit = int(cfg.get("tail_chars", 1800))
    prefix = cfg.get("marker_prefix", "[MEGABIT_TOOL_OUTPUT_TRUNCATED]")
    original_chars = len(content)
    digest = sha256_text(content)
    if original_chars <= cap:
        return {
            "content": content,
            "truncated": False,
            "original_chars": original_chars,
            "dropped_chars": 0,
            "original_sha256": digest,
        }

    # Build the marker with real values, then fit the body inside the cap.
    head = min(head_limit, original_chars)
    tail = min(tail_limit, max(0, original_chars - head))
    marker = truncate_marker(policy, original_chars, head, tail,
                             original_chars - head - tail, digest)
    max_body = cap - len(marker)
    if max_body < 2:
        # Degenerate cap: keep a small marker-free record but still flagged.
        # The default contract has a large cap; this branch only prevents an
        # invalid oversized output if a user sets an impossible small cap.
        marker = f"{prefix} original_chars={original_chars}; sha256={digest}"
        max_body = max(0, cap - len(marker))
        body = content[:max_body]
        return {
            "content": marker + body,
            "truncated": True,
            "original_chars": original_chars,
            "dropped_chars": original_chars - len(body),
            "original_sha256": digest,
        }
    head = min(head_limit, max_body // 2 if head_limit + tail_limit > max_body
               else head_limit)
    tail = min(tail_limit, max_body - head)
    head = min(head, max_body - tail)
    dropped = original_chars - head - tail
    marker = truncate_marker(policy, original_chars, head, tail,
                             dropped, digest)
    # Recheck after the final values in case a replacement changed width.
    while head + tail + len(marker) > cap and tail > 0:
        tail -= 1
        dropped = original_chars - head - tail
        marker = truncate_marker(policy, original_chars, head, tail,
                                 dropped, digest)
    while head + tail + len(marker) > cap and head > 0:
        head -= 1
        dropped = original_chars - head - tail
        marker = truncate_marker(policy, original_chars, head, tail,
                                 dropped, digest)
    body = content[:head] + content[original_chars - tail:]
    stored = body[:head] + marker + body[head:]
    if len(stored) > cap:
        # Keep the marker intact and only trim the body as a final guard.
        allowed = max(0, cap - len(marker))
        stored = content[:allowed] + marker
        dropped = original_chars - allowed
        marker = truncate_marker(policy, original_chars, allowed, 0,
                                 dropped, digest)
        stored = content[:allowed] + marker
    return {
        "content": stored,
        "truncated": True,
        "original_chars": original_chars,
        "dropped_chars": dropped,
        "original_sha256": digest,
    }


def _compiled(policy: dict[str, Any]) -> tuple[list[tuple[str, str]],
                                                list[re.Pattern[str]],
                                               list[re.Pattern[str]]]:
    security = policy.get("security") or {}
    literals = list((security.get("literal_replacements") or {}).items())
    replacements = security.get("regex_replacements") or []
    host_patterns = [re.compile(p) for p in security.get("host_path_patterns") or []]
    secret_patterns = [re.compile(p) for p in security.get("secret_patterns") or []]
    return literals, replacements, host_patterns, secret_patterns


def scrub_text(text: str, policy: dict[str, Any]) -> tuple[str, dict[str, int]]:
    """Replace host paths and secrets.  Returns (new_text, counts)."""
    if not isinstance(text, str):
        return text, {"host_paths": 0, "secrets": 0}
    literals, replacements, host_patterns, secret_patterns = _compiled(policy)
    counts = {"host_paths": 0, "secrets": 0}
    for old, new in literals:
        n = text.count(old)
        if n:
            text = text.replace(old, new)
            counts["host_paths"] += n
    for rule in replacements:
        pattern = re.compile(rule["pattern"])
        text, n = pattern.subn(rule.get("replace", "<HOME>"), text)
        counts["host_paths"] += n
    for pattern in host_patterns:
        text, n = pattern.subn("<HOME>", text)
        counts["host_paths"] += n
    for pattern in secret_patterns:
        text, n = pattern.subn("<REDACTED>", text)
        counts["secrets"] += n
    return text, counts


def scan_text(text: str, policy: dict[str, Any]) -> list[str]:
    """Return human-readable findings for host paths and secret patterns."""
    if not isinstance(text, str):
        return []
    _, _, host_patterns, secret_patterns = _compiled(policy)
    found: list[str] = []
    for pattern in host_patterns:
        for match in pattern.finditer(text):
            found.append(f"host_path:{match.group(0)}")
    for pattern in secret_patterns:
        for match in pattern.finditer(text):
            found.append(f"secret:{match.group(0)[:16]}")
    return found


def has_truncation_marker(text: str, policy: dict[str, Any]) -> bool:
    prefix = (policy.get("truncation") or {}).get(
        "marker_prefix", "[MEGABIT_TOOL_OUTPUT_TRUNCATED]")
    return prefix in (text or "")


def scrub_record(value: Any, policy: dict[str, Any]) -> tuple[Any, dict[str, int]]:
    """Recursively scrub strings in a JSON value (records, not raw evidence)."""
    total = {"host_paths": 0, "secrets": 0}
    if isinstance(value, str):
        return scrub_text(value, policy)
    if isinstance(value, list):
        out = []
        for item in value:
            cleaned, counts = scrub_record(item, policy)
            out.append(cleaned)
            for k in total:
                total[k] += counts[k]
        return out, total
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            cleaned, counts = scrub_record(item, policy)
            out[key] = cleaned
            for k in total:
                total[k] += counts[k]
        return out, total
    return value, total


def oracle_config(policy: dict[str, Any]) -> tuple[list[re.Pattern[str]],
                                                   list[re.Pattern[str]], str]:
    cfg = policy.get("oracle") or {}
    paths = [re.compile(p) for p in cfg.get("test_path_patterns") or []]
    runners = [re.compile(p, re.I)
               for p in cfg.get("test_runner_patterns") or []]
    return paths, runners, str(cfg.get("placeholder") or "<sealed-test>")


def has_test_access(text: str, policy: dict[str, Any],
                    include_runners: bool = True) -> bool:
    if not isinstance(text, str) or not text:
        return False
    paths, runners, _ = oracle_config(policy)
    if any(p.search(text) for p in paths):
        return True
    return include_runners and any(r.search(text) for r in runners)


def scrub_test_paths_text(text: str,
                          policy: dict[str, Any]) -> tuple[str, int]:
    if not isinstance(text, str) or not text:
        return text, 0
    paths, _, placeholder = oracle_config(policy)
    total = 0
    for pattern in paths:
        text, n = pattern.subn(placeholder, text)
        total += n
    return text, total


def scrub_test_paths(value: Any,
                     policy: dict[str, Any]) -> tuple[Any, int]:
    if isinstance(value, str):
        return scrub_test_paths_text(value, policy)
    if isinstance(value, list):
        out = []
        total = 0
        for item in value:
            cleaned, n = scrub_test_paths(item, policy)
            out.append(cleaned)
            total += n
        return out, total
    if isinstance(value, dict):
        out = {}
        total = 0
        for key, item in value.items():
            cleaned, n = scrub_test_paths(item, policy)
            out[key] = cleaned
            total += n
        return out, total
    return value, 0


def is_public_file(path: Path, root: Path) -> bool:
    rel = path.relative_to(root)
    if any(part in {".git", "private", "__pycache__", ".pytest_cache",
                    ".backups", ".freebuff"} or part.startswith(".work-")
           for part in rel.parts):
        return False
    return path.is_file()


def public_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if is_public_file(p, root))
