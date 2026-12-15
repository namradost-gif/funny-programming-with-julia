"""Central message engine.

Monitors detect situations and hand the engine a (rule, dedupe key). The engine
checks configuration, enforces duplicate prevention / cooldown, and returns the
exact static Russian string from messages/ru.json. It never builds or edits text.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from state_manager import StateManager

ROOT = Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or Path(__file__).resolve().parent.parent)
RULE_IDS = [f"rule_{i:02d}" for i in range(1, 13)]

DEFAULT_CONFIG = {
    "enabled": True,
    "language": "ru",
    "cooldown_seconds": 0,
    "rules": {r: {"enabled": True} for r in RULE_IDS},
}


def _read_json(path: Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_config(path: str | Path | None = None) -> dict:
    """Load rules.json merged over defaults. Missing/invalid file => defaults.

    A user override at $FPWJ_CONFIG (or <state dir>/rules.json) wins over the bundled file.
    """
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    bundled = ROOT / "config" / "rules.json"
    candidates = [Path(path)] if path else [bundled]
    if not path and os.environ.get("FPWJ_CONFIG"):
        candidates.append(Path(os.environ["FPWJ_CONFIG"]))
    for p in candidates:
        try:
            data = _read_json(p)
            if not isinstance(data, dict):
                continue
            for k in ("enabled", "language", "cooldown_seconds"):
                if k in data:
                    cfg[k] = data[k]
            rules = data.get("rules")
            if isinstance(rules, dict):
                for rid, rc in rules.items():
                    if isinstance(rc, dict):
                        cfg["rules"].setdefault(rid, {}).update(rc)
        except (OSError, ValueError):
            continue
    return cfg


def load_messages(language: str = "ru", path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "messages" / f"{language}.json"
    try:
        data = _read_json(p)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class MessageEngine:
    def __init__(self, config: dict, messages: dict, state: StateManager):
        self.config = config
        self.messages = messages
        self.state = state

    def enabled(self, rule: str) -> bool:
        if self.config.get("enabled") is not True:
            return False
        rc = self.config.get("rules", {}).get(rule)
        return isinstance(rc, dict) and rc.get("enabled") is True

    def param(self, rule: str, name: str, default):
        """Threshold lookup; invalid (wrong type) values fall back to the default."""
        val = self.config.get("rules", {}).get(rule, {}).get(name, default)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
            return default
        return val

    def notify(self, session_id: str, rule: str, key: str = "", now: float | None = None) -> str | None:
        """Return the static message if rule is enabled and not a duplicate, else None."""
        if not self.enabled(rule):
            return None
        text = self.messages.get(rule)
        if not isinstance(text, str) or not text:
            return None
        cooldown = self.config.get("cooldown_seconds", 0)
        if isinstance(cooldown, bool) or not isinstance(cooldown, (int, float)):
            cooldown = 0
        if not self.state.try_fire(session_id, rule, key, now, cooldown):
            return None
        return text
