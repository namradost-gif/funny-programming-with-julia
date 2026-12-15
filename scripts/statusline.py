#!/usr/bin/env python3
"""Optional status-line command (rule 6). Hook payloads carry no context usage, so
the status line is the only supported source. Must be enabled by the user in settings.json.

It prints a short status string, records a pending notification in local state,
and the next hook event delivers it as a non-blocking systemMessage.
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import context_monitor  # noqa: E402
from message_engine import MessageEngine, load_config, load_messages  # noqa: E402
from state_manager import StateManager  # noqa: E402


def process(payload: dict, state: StateManager, config: dict, messages: dict,
            now: float | None = None) -> str:
    pct = context_monitor.extract_percent(payload)
    sid = payload.get("session_id") if isinstance(payload.get("session_id"), str) else "unknown"
    engine = MessageEngine(config, messages, state)
    msg = context_monitor.check(engine, sid, pct, now)
    if msg:
        state.set(sid, "pending_rule06", msg)
    return "" if pct is None else f"ctx {pct:.0f}%"


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        config = load_config()
        line = process(payload if isinstance(payload, dict) else {}, StateManager(), config,
                       load_messages(config.get("language", "ru")), time.time())
        sys.stdout.write(line)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
