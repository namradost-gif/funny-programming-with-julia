"""Rule 6: context-window usage threshold (current window, not cumulative tokens)."""
from __future__ import annotations

from message_engine import MessageEngine

RULE = "rule_06"


def extract_percent(status_json: dict) -> float | None:
    """Pull the *current* context usage percent from a status-line payload."""
    try:
        cw = status_json.get("context_window") or {}
        pct = cw.get("used_percentage")
        if isinstance(pct, (int, float)) and not isinstance(pct, bool):
            return float(pct)
        size = cw.get("context_window_size")
        cur = cw.get("current_usage") or {}
        if isinstance(size, (int, float)) and size > 0 and isinstance(cur, dict):
            used = sum(cur.get(k, 0) or 0 for k in
                       ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            return 100.0 * used / size
    except (AttributeError, TypeError):
        pass
    return None


def check(engine: MessageEngine, sid: str, percent: float | None, now: float | None = None) -> str | None:
    """Fire once per upward threshold crossing; re-arm when usage falls below (e.g. after /compact)."""
    if percent is None:
        return None
    threshold = engine.param(RULE, "context_threshold_percent", 70)
    if percent < threshold:
        engine.state.clear_fired(sid, RULE)
        return None
    return engine.notify(sid, RULE, "crossing", now)
