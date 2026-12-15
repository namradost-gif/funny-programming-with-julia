"""Heuristic credential detection. Returns finding *kinds* only - never values."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("API key (sk-)", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("database URL with password", re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s/@]{3,}@[^\s/]+", re.I)),
    ("hardcoded secret", re.compile(
        r"""(?ix)\b[\w.-]*(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)[\w.-]*
        \s*[:=]\s*["'](?!\s*["'])(?!(?:changeme|example|your[_-]|<|\$\{|\{\{|xxx|\*\*\*|none|null|test))[^"'\s]{8,}["']""")),
]

SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".zip", ".gz", ".pdf", ".exe", ".dll", ".pyc", ".db", ".mp4"}
MAX_SCAN_BYTES = 2_000_000


def scan_text(text: str) -> list[str]:
    """Sorted unique finding kinds in text. Values are never returned."""
    if not isinstance(text, str) or not text:
        return []
    return sorted({kind for kind, rx in PATTERNS if rx.search(text)})


def scan_file(path: str | Path) -> list[str]:
    p = Path(path)
    try:
        if p.suffix.lower() in SKIP_SUFFIXES or not p.is_file() or p.stat().st_size > MAX_SCAN_BYTES:
            return []
        return scan_text(p.read_text(encoding="utf-8", errors="ignore"))
    except OSError:
        return []


def fingerprint(kinds: list[str], source: str) -> str:
    """Stable dedupe key for a finding set; contains no secret material."""
    return hashlib.sha1((source + "|" + ",".join(kinds)).encode()).hexdigest()[:16]


def warning_text(kinds: list[str], source: str) -> str:
    """Plain (non-humorous) warning. Never includes matched values."""
    return (f"SECURITY WARNING: possible credentials detected ({', '.join(kinds)}) in {source}. "
            "Do not commit them; rotate any secret that was real.")
