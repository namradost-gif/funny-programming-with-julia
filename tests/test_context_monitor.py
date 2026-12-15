import context_monitor as cm
from message_engine import MessageEngine
from statusline import process
from message_engine import load_config


def test_positive(engine):
    assert cm.check(engine, "s", 85.0)


def test_negative(engine):
    assert cm.check(engine, "s", 69.9) is None


def test_boundary_exact_70(engine):
    assert cm.check(engine, "s", 70.0)


def test_duplicate_once_per_crossing(engine):
    assert cm.check(engine, "s", 71)
    assert cm.check(engine, "s", 80) is None


def test_compaction_rearms(engine):
    assert cm.check(engine, "s", 75)
    assert cm.check(engine, "s", 20) is None   # compacted
    assert cm.check(engine, "s", 72)           # crossed again


def test_disabled(state, messages, make_config):
    eng = MessageEngine(make_config(rule_06={"enabled": False}), messages, state)
    assert cm.check(eng, "s", 99) is None


def test_custom_threshold(state, messages, make_config):
    eng = MessageEngine(make_config(rule_06={"context_threshold_percent": 50}), messages, state)
    assert cm.check(eng, "s", 50)


def test_unknown_percent(engine):
    assert cm.check(engine, "s", None) is None


def test_extract_percent():
    assert cm.extract_percent({"context_window": {"used_percentage": 42}}) == 42
    assert cm.extract_percent({"context_window": {"used_percentage": None, "context_window_size": 1000,
                                                  "current_usage": {"input_tokens": 700}}}) == 70
    assert cm.extract_percent({}) is None and cm.extract_percent({"context_window": None}) is None


def test_statusline_stores_pending(state, messages):
    cfg = load_config()
    out = process({"session_id": "s", "context_window": {"used_percentage": 71}}, state, cfg, messages, 5)
    assert out == "ctx 71%" and state.get("s", "pending_rule06") == messages["rule_06"]
