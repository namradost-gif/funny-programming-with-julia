from state_manager import StateManager


def test_session_start_stable(state):
    assert state.touch_session("a", 10) == 10
    assert state.touch_session("a", 99) == 10


def test_sessions_isolated(state):
    assert state.try_fire("a", "rule_01", "k")
    assert state.try_fire("b", "rule_01", "k")
    assert not state.try_fire("a", "rule_01", "k")
    state.add_event("a", "skill", "x", 1)
    assert state.events("b", "skill") == []
    state.end_session("a")
    assert state.has_fired("b", "rule_01", "k") and not state.has_fired("a", "rule_01", "k")


def test_corrupted_state_recovers(tmp_path):
    p = tmp_path / "state.db"
    p.write_bytes(b"this is not sqlite" * 100)
    s = StateManager(p)
    assert s.try_fire("a", "rule_01", "k")
    assert any(f.name.startswith("state.corrupt") for f in tmp_path.iterdir())


def test_unwritable_location_degrades(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    s = StateManager(blocker / "sub" / "state.db")
    assert s.try_fire("a", "r", "k") is False
    assert s.events("a", "skill") == [] and s.get("a", "k") is None


def test_persists_across_restart(tmp_path):
    StateManager(tmp_path / "s.db").try_fire("a", "rule_01", "k")
    assert not StateManager(tmp_path / "s.db").try_fire("a", "rule_01", "k")


def test_agent_lifecycle(state):
    state.agent_start("s", "a1", 1)
    state.agent_start("s", "a2", 2)
    state.agent_start("t", "a3", 3)
    assert {a for a, _ in state.active_agents("s")} == {"a1", "a2"}
    state.agent_stop("s", "a1", 5)
    assert [a for a, _ in state.active_agents("s")] == ["a2"]


def test_clear_fired_rearms(state):
    state.try_fire("s", "rule_06", "crossing")
    state.clear_fired("s", "rule_06")
    assert state.try_fire("s", "rule_06", "crossing")


def test_reset_and_prune(state):
    state.touch_session("old", 0)
    state.set("old", "k", "v")
    state.prune(max_age_days=1, now=10 * 86400)
    assert state.get("old", "k") is None
