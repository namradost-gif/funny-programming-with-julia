import json
import subprocess
import sys
from pathlib import Path

import pytest

import event_handler as eh
from conftest import HOUR, MIN, T0
from message_engine import load_config

SCRIPT = Path(__file__).parent.parent / "scripts" / "event_handler.py"
PR_URL = "https://github.com/a/b/pull/7"


@pytest.fixture
def git(monkeypatch):
    g = eh.git
    monkeypatch.setattr(g, "head_sha", lambda cwd: "sha1")
    monkeypatch.setattr(g, "current_branch", lambda cwd: "feat")
    monkeypatch.setattr(g, "pr_exists_for_branch", lambda cwd: False)
    monkeypatch.setattr(g, "diff_stats", lambda cwd, base="HEAD": (0, 0))
    monkeypatch.setattr(g, "staged_diff", lambda cwd: "")
    monkeypatch.setattr(g, "git_available", lambda: False)
    return g


def fire(state, messages, cfg, ev, now, **kw):
    return eh.run({"session_id": kw.pop("sid", "s"), "hook_event_name": ev, **kw}, state, cfg, messages, now)


def pre_bash(cmd):
    return dict(tool_name="Bash", tool_input={"command": cmd})


def post_bash(cmd, out):
    return dict(tool_name="Bash", tool_input={"command": cmd}, tool_response={"stdout": out})


def review(state, messages, cfg, now):
    return fire(state, messages, cfg, "PostToolUse", now, tool_name="Skill", tool_input={"skill": "code-review"})


# Rule 1
def test_r1_pr_without_review(git, state, messages):
    cfg = load_config()
    out = fire(state, messages, cfg, "PostToolUse", T0, **post_bash("gh pr create", PR_URL))
    assert messages["rule_01"] in out
    assert messages["rule_01"] not in fire(state, messages, cfg, "PostToolUse", T0 + 1, **post_bash("gh pr create", PR_URL))


def test_r1_negative_review_done_or_creation_failed(git, state, messages):
    cfg = load_config()
    review(state, messages, cfg, T0)
    assert messages["rule_01"] not in fire(state, messages, cfg, "PostToolUse", T0 + 1, **post_bash("gh pr create", PR_URL))
    assert messages["rule_01"] not in fire(state, messages, cfg, "PostToolUse", T0 + 2, sid="t", **post_bash("gh pr create", "error: failed"))


def test_r1_new_commit_after_review_counts_as_unreviewed(git, state, messages, monkeypatch):
    cfg = load_config()
    review(state, messages, cfg, T0)
    monkeypatch.setattr(eh.git, "head_sha", lambda cwd: "sha2")
    assert messages["rule_01"] in fire(state, messages, cfg, "PostToolUse", T0 + 1, **post_bash("gh pr create", PR_URL))


def test_r1_disabled(git, state, messages, make_config):
    assert messages["rule_01"] not in fire(state, messages, make_config(rule_01={"enabled": False}), "PostToolUse", T0, **post_bash("gh pr create", PR_URL))


# Rule 2
def test_r2(git, state, messages):
    cfg = load_config()
    assert messages["rule_02"] not in fire(state, messages, cfg, "PreToolUse", T0, **pre_bash("gh pr create"))  # no review yet
    review(state, messages, cfg, T0 + 1)
    assert messages["rule_02"] in fire(state, messages, cfg, "PreToolUse", T0 + 2, **pre_bash("gh pr create"))
    assert messages["rule_02"] not in fire(state, messages, cfg, "PreToolUse", T0 + 3, **pre_bash("gh pr create"))


def test_r2_not_when_pr_exists_or_disabled(git, state, messages, monkeypatch, make_config):
    cfg = load_config()
    review(state, messages, cfg, T0)
    monkeypatch.setattr(eh.git, "pr_exists_for_branch", lambda cwd: True)
    assert messages["rule_02"] not in fire(state, messages, cfg, "PreToolUse", T0 + 1, **pre_bash("gh pr create"))
    monkeypatch.setattr(eh.git, "pr_exists_for_branch", lambda cwd: False)
    assert messages["rule_02"] not in fire(state, messages, make_config(rule_02={"enabled": False}), "PreToolUse", T0 + 2, **pre_bash("gh pr create"))


# Rule 5
def test_r5(git, state, messages, monkeypatch):
    cfg = load_config()
    assert messages["rule_05"] not in review(state, messages, cfg, T0)           # 1 review: below
    assert messages["rule_05"] in review(state, messages, cfg, T0 + 1)           # 2nd: boundary
    assert messages["rule_05"] not in fire(state, messages, cfg, "PostToolUse", T0 + 2, tool_name="Bash", tool_input={"command": "ls"}, tool_response="x")
    assert messages["rule_05"] in review(state, messages, cfg, T0 + 3)           # new cycle (3rd)


def test_r5_disabled(git, state, messages, make_config):
    cfg = make_config(rule_05={"enabled": False})
    review(state, messages, cfg, T0)
    assert messages["rule_05"] not in review(state, messages, cfg, T0 + 1)


def test_r5_subagent_review_counts(git, state, messages):
    cfg = load_config()
    fire(state, messages, cfg, "SubagentStop", T0, agent_id="a", agent_type="code-reviewer")
    assert messages["rule_05"] in fire(state, messages, cfg, "SubagentStop", T0 + 1, agent_id="b", agent_type="code-reviewer")


# Rule 7
def make_file(tmp_path, size_kb=None, lines=None):
    f = tmp_path / "big.txt"
    f.write_text("x\n" * lines if lines else "a" * (size_kb * 1024))
    return str(f)


@pytest.mark.parametrize("kw,fires", [
    (dict(size_kb=501), True), (dict(size_kb=500), False), (dict(size_kb=1), False),
    (dict(lines=10001), True), (dict(lines=10000), False)])
def test_r7_thresholds(git, state, messages, tmp_path, kw, fires):
    f = make_file(tmp_path, **kw)
    out = fire(state, messages, load_config(), "PreToolUse", T0, tool_name="Read", tool_input={"file_path": f})
    assert (messages["rule_07"] in out) is fires


def test_r7_small_section_duplicate_disabled_missing(git, state, messages, tmp_path, make_config):
    f = make_file(tmp_path, size_kb=900)
    cfg = load_config()
    ti = {"file_path": f, "offset": 10, "limit": 100}
    assert fire(state, messages, cfg, "PreToolUse", T0, tool_name="Read", tool_input=ti) == []
    assert messages["rule_07"] in fire(state, messages, cfg, "PreToolUse", T0, tool_name="Read", tool_input={"file_path": f})
    assert messages["rule_07"] not in fire(state, messages, cfg, "PreToolUse", T0, tool_name="Read", tool_input={"file_path": f})
    assert fire(state, messages, make_config(rule_07={"enabled": False}), "PreToolUse", T0, sid="z", tool_name="Read", tool_input={"file_path": f}) == []
    assert fire(state, messages, cfg, "PreToolUse", T0, sid="y", tool_name="Read", tool_input={"file_path": str(tmp_path / "none")}) == []


def test_r7_configurable(git, state, messages, tmp_path, make_config):
    f = make_file(tmp_path, size_kb=10)
    cfg = make_config(rule_07={"max_file_size_kb": 5})
    assert messages["rule_07"] in fire(state, messages, cfg, "PreToolUse", T0, tool_name="Read", tool_input={"file_path": f})


# Rules 8-12 through hooks
def test_r10_via_hook(git, state, messages):
    cfg, got = load_config(), []
    for i in range(5):
        got = fire(state, messages, cfg, "PreToolUse", T0 + i, tool_name="Skill", tool_input={"skill": f"s{i}"})
    assert messages["rule_10"] in got


def test_r11_agent_lifecycle_and_r12(git, state, messages):
    cfg = load_config()
    fire(state, messages, cfg, "SessionStart", T0, source="startup")
    fire(state, messages, cfg, "SubagentStart", T0, agent_id="a1", agent_type="x")
    fire(state, messages, cfg, "SubagentStart", T0, agent_id="a2", agent_type="x")
    out = fire(state, messages, cfg, "UserPromptSubmit", T0 + 4 * HOUR, prompt="hi")
    assert messages["rule_11"] in out and messages["rule_12"] in out
    assert fire(state, messages, cfg, "UserPromptSubmit", T0 + 5 * HOUR, prompt="hi") == []
    assert len(state.active_agents("s")) == 2  # notifications never stop agents


def test_r8_via_hook_and_progress(git, state, messages):
    cfg = load_config()
    fire(state, messages, cfg, "UserPromptSubmit", T0, prompt="x")
    assert messages["rule_08"] in fire(state, messages, cfg, "PreToolUse", T0 + 31 * MIN, tool_name="Bash", tool_input={"command": "ls"})


def test_r9_requires_prior_edit(git, state, messages):
    cfg = load_config()
    out_text = "Found 9 errors"
    assert messages["rule_09"] not in fire(state, messages, cfg, "PostToolUse", T0, **post_bash("ruff check .", out_text))
    fire(state, messages, cfg, "PostToolUse", T0 + 1, tool_name="Edit", tool_input={"file_path": "a.py"})
    assert messages["rule_09"] in fire(state, messages, cfg, "PostToolUse", T0 + 2, **post_bash("ruff check .", out_text))


def test_r3_on_task_completed(git, state, messages, monkeypatch):
    cfg = load_config()
    monkeypatch.setattr(eh.git, "diff_stats", lambda cwd, base="HEAD": (8, 800))
    assert messages["rule_03"] in fire(state, messages, cfg, "TaskCompleted", T0, task_id="t1")
    assert messages["rule_03"] not in fire(state, messages, cfg, "TaskCompleted", T0 + 1, task_id="t1")


def test_pending_context_message_delivered_once(git, state, messages):
    state.touch_session("s", T0)
    state.set("s", "pending_rule06", messages["rule_06"])
    cfg = load_config()
    assert messages["rule_06"] in fire(state, messages, cfg, "UserPromptSubmit", T0 + 1, prompt="x")
    assert messages["rule_06"] not in fire(state, messages, cfg, "UserPromptSubmit", T0 + 2, prompt="x")


def test_concurrent_sessions_isolated(git, state, messages):
    cfg = load_config()
    for sid in ("a", "b"):
        for i in range(5):
            out = fire(state, messages, cfg, "PreToolUse", T0 + i, sid=sid, tool_name="Skill", tool_input={"skill": "k"})
        assert messages["rule_10"] in out


def test_session_end_cleans_state(git, state, messages):
    cfg = load_config()
    fire(state, messages, cfg, "SubagentStart", T0, agent_id="a")
    fire(state, messages, cfg, "SessionEnd", T0 + 1, reason="other")
    assert state.active_agents("s") == []


# Robustness: the CLI never fails or emits blocking fields
@pytest.mark.parametrize("stdin", ["", "not json", "[]", "null", '{"hook_event_name": 5, "tool_input": "x"}',
                                   '{"hook_event_name":"PreToolUse","tool_name":"Read","tool_input":null}'])
def test_cli_malformed_input(stdin, tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, text=True,
                       env={**__import__("os").environ, "FPWJ_STATE_DIR": str(tmp_path)})
    assert r.returncode == 0


def test_cli_output_is_system_message_only(tmp_path):
    p = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write",
         "tool_input": {"file_path": "a", "content": "AK" + "IA" + "ABCDEFGHIJKLMNOP"}}
    r = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(p).encode(), capture_output=True,
                       env={**__import__("os").environ, "FPWJ_STATE_DIR": str(tmp_path)})
    data = json.loads(r.stdout.decode("utf-8"))
    assert list(data) == ["systemMessage"] and r.returncode == 0
