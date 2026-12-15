#!/usr/bin/env python3
"""Single entry point for all Claude Code hook events.

Reads the hook JSON from stdin, routes it to the monitors, and prints at most one
non-blocking `{"systemMessage": ...}`. Always exits 0: a plugin failure must never
break Claude Code, and no decision/permission fields are ever emitted.
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import git_monitor as git  # noqa: E402
import security_monitor as sec  # noqa: E402
import task_monitor as tasks  # noqa: E402
from message_engine import MessageEngine, load_config, load_messages  # noqa: E402
from state_manager import StateManager  # noqa: E402

TEST_CMD = ("pytest", "ruff", "flake8", "pylint", "mypy", "eslint", "tsc", "npm test", "npm run test",
            "npm run lint", "yarn test", "pnpm test", "cargo test", "cargo clippy", "go test", "go vet",
            "make test", "make lint", "jest", "vitest", "tox")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}


# -- helpers ------------------------------------------------------------------
def _s(v) -> str:
    return v if isinstance(v, str) else ""


def response_text(resp) -> str:
    if isinstance(resp, str):
        return resp
    if isinstance(resp, dict):
        return "\n".join(_s(resp.get(k)) for k in ("stdout", "stderr", "output", "content") if resp.get(k))
    return ""


def skill_name(tool_input) -> str:
    if isinstance(tool_input, dict):
        for k in ("skill", "name", "command"):
            if _s(tool_input.get(k)):
                return tool_input[k]
    return ""


def written_text(tool_input) -> str:
    if not isinstance(tool_input, dict):
        return ""
    parts = [_s(tool_input.get(k)) for k in ("content", "new_string", "new_source")]
    for e in tool_input.get("edits") or []:
        if isinstance(e, dict):
            parts.append(_s(e.get("new_string")))
    return "\n".join(p for p in parts if p)


def count_lines_capped(path: str, cap: int) -> int:
    n = 0
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            n += chunk.count(b"\n")
            if n > cap:
                break
    return n


def is_review_name(name: str) -> bool:
    return "review" in name.lower()


# -- handler ------------------------------------------------------------------
class Handler:
    def __init__(self, engine: MessageEngine, now: float):
        self.e = engine
        self.st = engine.state
        self.now = now
        self.out: list[str] = []

    def add(self, msg: str | None) -> None:
        if msg:
            self.out.append(msg)

    def security(self, kinds: list[str], source: str) -> None:
        """Plain warning is always shown (never suppressed); the joke is extra."""
        if not kinds:
            return
        self.out.append(sec.warning_text(kinds, source))
        self.add(self.e.notify(self.sid, "rule_04", sec.fingerprint(kinds, source), self.now))

    def handle(self, p: dict) -> list[str]:
        self.sid = _s(p.get("session_id")) or "unknown"
        self.cwd = _s(p.get("cwd")) or None
        ev = _s(p.get("hook_event_name"))
        now, sid = self.now, self.sid

        if ev == "SessionEnd":
            self.st.end_session(sid)
            return []
        if ev == "SessionStart":
            if p.get("source") == "startup":
                self.st.reset_session(sid, now)
            self.st.touch_session(sid, now)
            self.st.set(sid, "base_head", git.head_sha(self.cwd) or "")
            return []

        started = self.st.touch_session(sid, now)
        if self.st.get(sid, "base_head") is None:
            self.st.set(sid, "base_head", git.head_sha(self.cwd) or "")

        # pending status-line notification (rule 6), delivered on the next hook
        pending = self.st.get(sid, "pending_rule06")
        if pending:
            self.st.set(sid, "pending_rule06", "")
            self.add(pending)

        route = {
            "UserPromptSubmit": self.on_prompt, "PreToolUse": self.on_pre, "PostToolUse": self.on_post,
            "SubagentStart": self.on_subagent_start, "SubagentStop": self.on_subagent_stop,
            "TaskCompleted": self.on_task_completed, "PostCompact": lambda p: None,
        }.get(ev)
        if route:
            route(p)

        # time-based rules, evaluated lazily on any event (no background process)
        self.add(tasks.check_session_length(self.e, sid, started, now))
        self.add(tasks.check_agents(self.e, sid, now))
        if ev in ("PreToolUse", "PostToolUse", "Stop", "SubagentStop"):
            self.add(tasks.check_long_task(self.e, sid, now))
        return self.out

    # -- events ---------------------------------------------------------------
    def on_prompt(self, p: dict) -> None:
        tasks.mark_task_start(self.e, self.sid, self.now)

    def on_subagent_start(self, p: dict) -> None:
        aid = _s(p.get("agent_id"))
        if aid:
            self.st.agent_start(self.sid, aid, self.now)

    def on_subagent_stop(self, p: dict) -> None:
        aid = _s(p.get("agent_id"))
        if aid:
            self.st.agent_stop(self.sid, aid, self.now)
        tasks.mark_progress(self.e, self.sid, self.now)
        if is_review_name(_s(p.get("agent_type"))):
            self.record_review()

    def on_task_completed(self, p: dict) -> None:
        tasks.mark_progress(self.e, self.sid, self.now)
        self.complex_feature(_s(p.get("task_id")) or _s(p.get("task_subject")) or "task")

    def complex_feature(self, feature_id: str) -> None:
        base = self.st.get(self.sid, "base_head") or "HEAD"
        files, lines = git.diff_stats(self.cwd, base)
        self.add(tasks.check_complex_feature(self.e, self.sid, feature_id, files, lines, self.now))

    def on_pre(self, p: dict) -> None:
        tool, ti = _s(p.get("tool_name")), p.get("tool_input")
        ti = ti if isinstance(ti, dict) else {}
        if tool == "Skill":
            self.add(tasks.record_skill(self.e, self.sid, skill_name(ti) or "?", self.now))
        elif tool == "Read":
            self.check_read(ti)
        elif tool in WRITE_TOOLS:
            kinds = sec.scan_text(written_text(ti))
            self.security(kinds, f"content written to {os.path.basename(_s(ti.get('file_path'))) or 'a file'}")
        elif tool == "Bash":
            cmd = _s(ti.get("command"))
            if git.is_pr_create(cmd):
                self.pre_pr_create()

    def check_read(self, ti: dict) -> None:
        path = _s(ti.get("file_path"))
        if not path or not self.e.enabled("rule_07"):
            return
        limit = ti.get("limit")
        small = self.e.param("rule_07", "small_read_limit_lines", 2000)
        if isinstance(limit, int) and not isinstance(limit, bool) and 0 < limit <= small:
            return  # reading a small, specific section
        try:
            size = os.path.getsize(path)
            max_bytes = self.e.param("rule_07", "max_file_size_kb", 500) * 1024
            max_lines = self.e.param("rule_07", "max_lines", 10000)
            too_big = size > max_bytes or (size > 0 and count_lines_capped(path, int(max_lines)) > max_lines)
        except OSError:
            return
        if too_big:
            self.add(self.e.notify(self.sid, "rule_07", f"{path}:{size}", self.now))

    def on_post(self, p: dict) -> None:
        tool, ti = _s(p.get("tool_name")), p.get("tool_input")
        ti = ti if isinstance(ti, dict) else {}
        text = response_text(p.get("tool_response"))
        if tool in WRITE_TOOLS:
            self.st.add_event(self.sid, "edit", "", self.now)
        elif tool == "Skill":
            if is_review_name(skill_name(ti)):
                self.record_review()
        elif tool in ("TaskUpdate", "TodoWrite") and ("completed" in json.dumps(ti)):
            tasks.mark_progress(self.e, self.sid, self.now)
            self.complex_feature(_s(ti.get("taskId")) or _s(ti.get("task_id")) or "task")
        elif tool == "Bash":
            self.post_bash(_s(ti.get("command")), text)

    def post_bash(self, cmd: str, text: str) -> None:
        if git.is_pr_create(cmd):
            self.post_pr_create(text)
        elif git.is_commit_like(cmd):
            if "git commit" in cmd:
                tasks.mark_progress(self.e, self.sid, self.now)
            diff = git.diff_added_text(git.staged_diff(self.cwd))
            self.security(sec.scan_text(diff), "files prepared for commit")
        elif "gh pr review" in cmd:
            self.record_review()
        low = cmd.lower()
        if any(t in low for t in TEST_CMD):
            errors, _ = tasks.count_errors(text)
            if errors == 0 and not tasks._CRITICAL.search(text):
                tasks.mark_progress(self.e, self.sid, self.now)  # green test run = progress
            if self.st.events(self.sid, "edit"):  # only after code modifications
                self.add(tasks.check_errors(self.e, self.sid, text, self.now))

    # -- git / review rules ---------------------------------------------------
    def review_ref(self) -> str:
        return f"{git.current_branch(self.cwd) or '?'}|{git.head_sha(self.cwd) or '?'}"

    def record_review(self) -> None:
        ref = self.review_ref()
        self.st.add_event(self.sid, "review", ref, self.now)
        branch = ref.split("|")[0]
        count = sum(1 for r, _ in self.st.events(self.sid, "review") if r.split("|")[0] == branch)
        if count >= self.e.param("rule_05", "min_completed_reviews", 2):
            self.add(self.e.notify(self.sid, "rule_05", f"{branch}:{count}", self.now))

    def reviewed_current_head(self) -> bool:
        ref = self.review_ref()
        return any(r == ref for r, _ in self.st.events(self.sid, "review"))

    def pre_pr_create(self) -> None:
        # security scan of what the PR will contain (uncommitted + staged additions)
        diff = git.diff_added_text(git._run(["git", "diff", "HEAD", "--no-color", "-U0"], self.cwd) or "") \
            if git.git_available() else ""
        self.security(sec.scan_text(diff), "pull request changes")
        if self.reviewed_current_head() and git.pr_exists_for_branch(self.cwd) is not True:
            self.add(self.e.notify(self.sid, "rule_02", self.review_ref(), self.now))

    def post_pr_create(self, text: str) -> None:
        url = git.parse_pr_url(text)
        if not url:
            return  # creation not confirmed as successful
        if not self.reviewed_current_head():
            self.add(self.e.notify(self.sid, "rule_01", f"{url}|{self.review_ref()}", self.now))


def run(payload: dict, state: StateManager | None = None, config: dict | None = None,
        messages: dict | None = None, now: float | None = None) -> list[str]:
    config = config if config is not None else load_config()
    messages = messages if messages is not None else load_messages(config.get("language", "ru"))
    state = state or StateManager()
    engine = MessageEngine(config, messages, state)
    return Handler(engine, time.time() if now is None else now).handle(payload)


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            return 0
        out = run(payload)
        if out:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stdout.write(json.dumps({"systemMessage": "\n".join(out)}, ensure_ascii=False))
    except Exception as exc:  # never break Claude Code
        try:
            sys.stderr.write(f"funny-programming-with-julia: {type(exc).__name__}\n")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
