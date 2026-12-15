import pytest

import task_monitor as tm
from conftest import HOUR, MIN, T0
from message_engine import MessageEngine


def eng(state, messages, make_config, **o):
    return MessageEngine(make_config(**o), messages, state)


# Rule 8
def test_r8_positive_negative_boundary(engine):
    tm.mark_task_start(engine, "s", T0)
    assert tm.check_long_task(engine, "s", T0 + 30 * MIN - 1) is None
    assert tm.check_long_task(engine, "s", T0 + 30 * MIN)  # exactly at threshold


def test_r8_progress_resets(engine):
    tm.mark_task_start(engine, "s", T0)
    tm.mark_progress(engine, "s", T0 + 25 * MIN)
    assert tm.check_long_task(engine, "s", T0 + 40 * MIN) is None
    assert tm.check_long_task(engine, "s", T0 + 55 * MIN)


def test_r8_duplicate_and_disabled(state, messages, make_config):
    e = eng(state, messages, make_config)
    tm.mark_task_start(e, "s", T0)
    assert tm.check_long_task(e, "s", T0 + HOUR)
    assert tm.check_long_task(e, "s", T0 + 2 * HOUR) is None
    d = eng(state, messages, make_config, rule_08={"enabled": False})
    tm.mark_task_start(d, "t", T0)
    assert tm.check_long_task(d, "t", T0 + HOUR) is None


# Rule 9
def test_r9_counts_ignore_warnings():
    assert tm.count_errors("12 warnings") == (0, 0)
    assert tm.count_errors("Found 7 errors in 3 files")[0] == 7
    assert tm.count_errors("= 3 failed, 10 passed =")[0] == 3
    assert tm.count_errors("")[0] == 0 and tm.count_errors(None) == (0, 0)


def test_r9_boundaries(engine):
    assert tm.check_errors(engine, "s", "Found 4 errors", T0) is None
    assert tm.check_errors(engine, "s", "Found 5 errors", T0)
    assert tm.check_errors(engine, "s", "critical\nfatal\ncritical", T0)      # 3 critical, 0 errors
    assert tm.check_errors(engine, "s", "critical\nfatal", T0) is None        # 2 critical


def test_r9_duplicate_same_report_but_new_report_fires(engine):
    assert tm.check_errors(engine, "s", "Found 6 errors", T0)
    assert tm.check_errors(engine, "s", "Found 6 errors", T0 + 1) is None
    assert tm.check_errors(engine, "s", "Found 7 errors", T0 + 2)


def test_r9_disabled(state, messages, make_config):
    e = eng(state, messages, make_config, rule_09={"enabled": False})
    assert tm.check_errors(e, "s", "Found 50 errors", T0) is None


# Rule 10
def test_r10_boundary_and_window(engine):
    for i in range(4):
        assert tm.record_skill(engine, "s", f"k{i}", T0 + i) is None
    assert tm.record_skill(engine, "s", "k4", T0 + 4)       # fifth in window


def test_r10_outside_window(engine):
    for i in range(4):
        tm.record_skill(engine, "s", "k", T0 + i * 3 * MIN)  # spread over 9+ minutes... 4 skills
    assert tm.record_skill(engine, "s", "k", T0 + 11 * MIN) is None   # first aged out of window


def test_r10_duplicate_per_burst(engine):
    for i in range(5):
        tm.record_skill(engine, "s", "k", T0 + i)
    assert tm.record_skill(engine, "s", "k", T0 + 6) is None


def test_r10_disabled(state, messages, make_config):
    e = eng(state, messages, make_config, rule_10={"enabled": False})
    assert all(tm.record_skill(e, "s", "k", T0 + i) is None for i in range(8))


# Rule 11
def test_r11(engine):
    engine.state.agent_start("s", "a1", T0)
    engine.state.agent_start("s", "a2", T0)
    assert tm.check_agents(engine, "s", T0 + 2 * HOUR - 1) is None
    assert tm.check_agents(engine, "s", T0 + 2 * HOUR)          # boundary
    assert tm.check_agents(engine, "s", T0 + 3 * HOUR) is None  # duplicate


def test_r11_needs_two_and_active(engine):
    engine.state.agent_start("s", "a1", T0)
    assert tm.check_agents(engine, "s", T0 + 5 * HOUR) is None
    engine.state.agent_start("s", "a2", T0)
    engine.state.agent_stop("s", "a2", T0 + HOUR)
    assert tm.check_agents(engine, "s", T0 + 5 * HOUR) is None


def test_r11_disabled(state, messages, make_config):
    e = eng(state, messages, make_config, rule_11={"enabled": False})
    e.state.agent_start("s", "a1", T0)
    e.state.agent_start("s", "a2", T0)
    assert tm.check_agents(e, "s", T0 + 9 * HOUR) is None


# Rule 12
def test_r12(engine):
    assert tm.check_session_length(engine, "s", T0, T0 + 4 * HOUR - 1) is None
    assert tm.check_session_length(engine, "s", T0, T0 + 4 * HOUR)
    assert tm.check_session_length(engine, "s", T0, T0 + 5 * HOUR) is None


def test_r12_disabled(state, messages, make_config):
    e = eng(state, messages, make_config, rule_12={"enabled": False})
    assert tm.check_session_length(e, "s", T0, T0 + 9 * HOUR) is None


# Rule 3
@pytest.mark.parametrize("files,lines,fires", [(5, 300, True), (4, 300, False), (5, 299, False), (1, 3, False)])
def test_r3_boundaries(engine, files, lines, fires):
    assert bool(tm.check_complex_feature(engine, "s", "f", files, lines, T0)) is fires


def test_r3_duplicate_and_disabled(state, messages, make_config):
    e = eng(state, messages, make_config)
    assert tm.check_complex_feature(e, "s", "f", 9, 900, T0)
    assert tm.check_complex_feature(e, "s", "f", 9, 900, T0) is None
    d = eng(state, messages, make_config, rule_03={"enabled": False})
    assert tm.check_complex_feature(d, "t", "f", 9, 900, T0) is None
