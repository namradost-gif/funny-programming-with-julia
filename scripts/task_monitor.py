"""Rules 3, 8, 9, 10, 11, 12: task, skill, agent and session duration checks.

All checks are evaluated lazily when a hook fires (no background processes), so
a notification appears on the first hook event after the threshold is exceeded.
"""
from __future__ import annotations

import hashlib
import re

from message_engine import MessageEngine

MIN = 60.0
HOUR = 3600.0


# -- Rule 8 -------------------------------------------------------------------
def mark_task_start(engine: MessageEngine, sid: str, now: float) -> None:
    engine.state.set(sid, "task_start", str(now))
    engine.state.set(sid, "task_progress", str(now))


def mark_progress(engine: MessageEngine, sid: str, now: float) -> None:
    engine.state.set(sid, "task_progress", str(now))


def check_long_task(engine: MessageEngine, sid: str, now: float) -> str | None:
    start = engine.state.get(sid, "task_start")
    last = engine.state.get(sid, "task_progress")
    if start is None or last is None:
        return None
    limit = engine.param("rule_08", "max_duration_minutes", 30) * MIN
    if now - float(last) >= limit and now - float(start) >= limit:
        return engine.notify(sid, "rule_08", f"task:{start}", now)
    return None


# -- Rule 10 ------------------------------------------------------------------
def record_skill(engine: MessageEngine, sid: str, name: str, now: float) -> str | None:
    engine.state.add_event(sid, "skill", name, now)
    window = engine.param("rule_10", "window_minutes", 10) * MIN
    limit = engine.param("rule_10", "max_skills", 5)
    recent = engine.state.events(sid, "skill", now - window)
    if len(recent) >= limit:
        # one notification per burst: key = timestamp of the burst's first skill
        return engine.notify(sid, "rule_10", f"burst:{recent[0][1]}", now)
    return None


# -- Rule 11 ------------------------------------------------------------------
def check_agents(engine: MessageEngine, sid: str, now: float) -> str | None:
    limit = engine.param("rule_11", "max_duration_hours", 2) * HOUR
    need = engine.param("rule_11", "min_agents", 2)
    old = [a for a, started in engine.state.active_agents(sid) if now - started >= limit]
    if len(old) >= need:
        return engine.notify(sid, "rule_11", "agents:" + ",".join(sorted(old)), now)
    return None


# -- Rule 12 ------------------------------------------------------------------
def check_session_length(engine: MessageEngine, sid: str, started_at: float, now: float) -> str | None:
    limit = engine.param("rule_12", "max_session_hours", 4) * HOUR
    if now - started_at >= limit:
        return engine.notify(sid, "rule_12", "session", now)
    return None


# -- Rule 9 -------------------------------------------------------------------
_COUNT_PATTERNS = [
    re.compile(r"(\d+)\s+errors?\b", re.I),             # ruff/mypy/eslint/pytest summaries
    re.compile(r"(\d+)\s+failed\b", re.I),              # pytest / jest
    re.compile(r"Found\s+(\d+)\s+errors?", re.I),       # mypy / ruff
]
_LINE_ERRORS = re.compile(r"\berror\b(?:\s+TS\d+|\[|:)", re.I)
_CRITICAL = re.compile(r"\b(critical|fatal|SyntaxError|Traceback)\b", re.I)


def count_errors(text: str) -> tuple[int, int]:
    """(errors, critical) parsed from tool output. Warnings are never counted."""
    if not isinstance(text, str) or not text:
        return 0, 0
    summary = 0
    for rx in _COUNT_PATTERNS:
        for m in rx.finditer(text):
            summary = max(summary, int(m.group(1)))
    per_line = len(_LINE_ERRORS.findall(text))
    critical = len(_CRITICAL.findall(text))
    return max(summary, per_line), critical


def check_errors(engine: MessageEngine, sid: str, output: str, now: float) -> str | None:
    errors, critical = count_errors(output)
    if errors >= engine.param("rule_09", "min_errors", 5) or \
            critical >= engine.param("rule_09", "min_critical_errors", 3):
        digest = hashlib.sha1(output.encode("utf-8", "ignore")).hexdigest()[:16]
        return engine.notify(sid, "rule_09", digest, now)
    return None


# -- Rule 3 -------------------------------------------------------------------
def check_complex_feature(engine: MessageEngine, sid: str, feature_id: str,
                          files_changed: int, lines_changed: int, now: float) -> str | None:
    """Called when a task/feature is marked completed, with its diff size."""
    if files_changed >= engine.param("rule_03", "min_files_changed", 5) and \
            lines_changed >= engine.param("rule_03", "min_lines_changed", 300):
        return engine.notify(sid, "rule_03", feature_id, now)
    return None
