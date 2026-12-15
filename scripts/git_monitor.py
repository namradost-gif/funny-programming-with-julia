"""Read-only Git / optional GitHub CLI helpers. Never mutates a repo."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

TIMEOUT = 8


def _run(args: list[str], cwd: str | None) -> str | None:
    try:
        r = subprocess.run(args, cwd=cwd or None, capture_output=True, text=True,
                           encoding="utf-8", errors="ignore", timeout=TIMEOUT)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def git_available() -> bool:
    return shutil.which("git") is not None


def gh_available() -> bool:
    return shutil.which("gh") is not None


def is_repo(cwd: str | None) -> bool:
    return git_available() and (_run(["git", "rev-parse", "--is-inside-work-tree"], cwd) or "").strip() == "true"


def head_sha(cwd: str | None) -> str | None:
    out = _run(["git", "rev-parse", "HEAD"], cwd) if git_available() else None
    return out.strip() if out else None


def current_branch(cwd: str | None) -> str | None:
    out = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd) if git_available() else None
    return out.strip() if out else None


def staged_diff(cwd: str | None) -> str:
    return (_run(["git", "diff", "--cached", "--no-color", "-U0"], cwd) or "") if git_available() else ""


def diff_added_text(diff: str) -> str:
    """Only added lines of a unified diff (what could introduce a secret)."""
    return "\n".join(l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++"))


def diff_stats(cwd: str | None, base: str = "HEAD") -> tuple[int, int]:
    """(files changed, lines added+deleted) of the working tree vs base."""
    out = _run(["git", "diff", "--numstat", base], cwd) if git_available() else None
    files = lines = 0
    for row in (out or "").splitlines():
        parts = row.split("\t")
        if len(parts) >= 2:
            files += 1
            lines += sum(int(p) for p in parts[:2] if p.isdigit())
    return files, lines


# -- command classification (pure; used on PreToolUse/PostToolUse Bash input) --
_PR_CREATE = re.compile(r"\bgh\s+pr\s+create\b")
_COMMIT = re.compile(r"\bgit\s+(?:-\w+\s+\S+\s+)*commit\b")
_GIT_ADD = re.compile(r"\bgit\s+add\b")
_GIT_PUSH = re.compile(r"\bgit\s+push\b")


def is_pr_create(cmd: str) -> bool:
    return bool(_PR_CREATE.search(cmd or ""))


def is_commit_like(cmd: str) -> bool:
    return bool(_COMMIT.search(cmd or "") or _GIT_ADD.search(cmd or "") or _GIT_PUSH.search(cmd or ""))


def parse_pr_url(text: str) -> str | None:
    m = re.search(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+", text or "")
    return m.group(0) if m else None


def pr_exists_for_branch(cwd: str | None) -> bool | None:
    """True/False via gh, None if unknown (gh missing / not authenticated)."""
    if not gh_available():
        return None
    out = _run(["gh", "pr", "view", "--json", "number"], cwd)
    if out is None:
        return None  # gh errors both for 'no PR' and for auth problems; treat as unknown
    try:
        return "number" in json.loads(out)
    except ValueError:
        return None


def completed_review_count(pr_url: str, cwd: str | None = None) -> int | None:
    """Number of completed (APPROVED / CHANGES_REQUESTED / COMMENTED) reviews; None if unknown."""
    if not gh_available() or not pr_url:
        return None
    out = _run(["gh", "pr", "view", pr_url, "--json", "reviews"], cwd)
    if out is None:
        return None
    try:
        reviews = json.loads(out).get("reviews", [])
    except ValueError:
        return None
    return sum(1 for r in reviews if r.get("state") in {"APPROVED", "CHANGES_REQUESTED", "COMMENTED"})
