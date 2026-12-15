# Funny Programming with Julia

A Claude Code plugin that shows humorous Russian messages when specific development situations happen
(PR without review, leaked credentials, huge files, 4-hour sessions, ...). It is a **monitoring-only** layer:
it never blocks tools, edits code, touches Git history, creates commits/PRs, or stops agents.
The Russian messages are static strings in `messages/ru.json`, kept exactly as authored - do not edit them.

## Features
- 12 rules, each individually enabled/disabled and tunable in `config/rules.json`.
- One notification per rule per event (duplicate prevention, optional cooldown).
- Per-session state in SQLite; corrupted/missing state is recovered automatically.
- Hook failures never break Claude Code (the handler always exits 0 and only emits `systemMessage`).
- Credential warnings are plain text, never replaced by jokes, never contain the secret.

## Architecture
```
hooks/hooks.json         -> scripts/event_handler.py   (single entry point, routes events)
                             |- message_engine.py  config, rule check, dedupe, exact message lookup
                             |- git_monitor.py     read-only git / optional gh
                             |- security_monitor.py  regex secret detection (kinds only)
                             |- task_monitor.py    rules 3, 8, 9, 10, 11, 12
                             |- context_monitor.py rule 6 logic
                             `- state_manager.py   SQLite state
scripts/statusline.py    -> optional status line (only source of context %)
skills/                  -> code-review, security, task-management, session-management
```
Detection (monitors) is separate from delivery (engine + handler). No MCP server, no extra agents, no dependencies.

## Requirements
Python 3.11+ (`python3` or `python` on PATH), Claude Code. Optional: `git`, GitHub CLI `gh`. Dev: `pytest`.

## Installation
From GitHub:
```
claude plugin marketplace add namradost-gif/funny-programming-with-julia
claude plugin install funny-programming-with-julia@funny-programming-marketplace
```
From a local checkout:
```
claude plugin marketplace add /path/to/funny-programming-with-julia
claude plugin install funny-programming-with-julia@funny-programming-marketplace
```
Then run `/reload-plugins` in an open session. To try without installing: `claude --plugin-dir /path/to/funny-programming-with-julia`.
Validate: `claude plugin validate /path/to/funny-programming-with-julia`.

### Enable rule 6 (context usage)
Hook payloads do not contain context usage; only the status line does, and plugins cannot supply a status line.
Add this to your `~/.claude/settings.json` (if you already have a status line, call this script from yours):
```json
{"statusLine": {"type": "command", "command": "python /path/to/funny-programming-with-julia/scripts/statusline.py"}}
```
The message is queued and shown at the next hook event.

## Configuration
Edit `config/rules.json` (global `enabled`, `language`, `cooldown_seconds`, per-rule `enabled` and thresholds), or set
`FPWJ_CONFIG=/path/to/override.json` (merged over the bundled file). Invalid or missing config falls back to defaults;
invalid threshold values fall back to the default threshold. State lives in `~/.claude/funny-programming-with-julia/state.db`
(override with `FPWJ_STATE_DIR`). Example - disable rule 12 and loosen rule 7:
```json
{"rules": {"rule_12": {"enabled": false}, "rule_07": {"max_file_size_kb": 2000}}}
```

## GitHub integration
Optional. Only `gh pr view` (read-only) is used to check whether a PR already exists (rule 2). Without `gh`, or when it is
not authenticated, the result is "unknown" and rule 2 still fires (it cannot prove a PR exists). Rule 1/5 do not need `gh`.

## Rules and support level
| Rule | Trigger | Level |
|---|---|---|
| 1 PR without review | `gh pr create` succeeded (URL in output) and no completed review recorded for current branch+commit | Automatic, only for PRs created via `gh pr create` in Bash |
| 2 PR after review | `gh pr create` requested after a recorded review of the current commit, no existing PR | Automatic (+ optional `gh`) |
| 3 Complex feature | A task is completed (`TaskCompleted` / `TaskUpdate`/`TodoWrite` completed) and diff vs session start is >= 5 files and >= 300 lines | **Best-effort** heuristic |
| 4 Credentials | Regex scan of written content (Write/Edit), staged diff after `git add/commit/push`, uncommitted diff at PR creation | Automatic, heuristic (no entropy analysis) |
| 5 Repeated review | 2+ completed reviews on the same branch | Automatic, see "review detection" |
| 6 Context 70% | Status-line `context_window.used_percentage` >= threshold; re-armed when usage drops (compaction) | Requires status-line setup |
| 7 Huge file | `Read` without a small `limit` on a file > 500 KB or > 10 000 lines | Automatic |
| 8 Stuck task | 30 min since prompt with no progress (commit, green tests, completed task, finished subagent) | **Best-effort**; checked only on hook events, not by a timer |
| 9 Many errors | After an edit, test/lint command output has >= 5 errors or >= 3 critical markers | **Best-effort** (recognizes common tools' output; warnings ignored) |
| 10 Skills burst | 5+ `Skill` tool calls in 10 minutes | Automatic |
| 11 Long agents | 2+ agents active over 2 h (SubagentStart/Stop) | Automatic, evaluated on hook events |
| 12 Long session | 4 h since first event of the session | Automatic, evaluated on hook events |

**Review detection:** a review counts as completed when a skill whose name contains "review" finishes, a subagent whose
type contains "review" stops, or `gh pr review` is run. Reviews done outside Claude Code are invisible to the plugin.
Review state is per session; a new commit makes the previous review not apply to the new HEAD.

**Limitations (honest list):** there is no background process, so time-based rules (8, 11, 12) fire on the next hook
event after the threshold; PRs created via web UI/other tools are not seen; the `Skill` tool input field name is not
documented, the handler accepts `skill`/`name`/`command`; secret detection is regex-based and can miss or over-report;
rule 3 cannot truly judge feature complexity.

## Security considerations
Secret values are never logged, stored or printed - only the kind of finding. The plugin stores no source code,
credentials or transcripts, only timestamps, counters and opaque keys. It never modifies or rotates credentials.

## Troubleshooting
- No messages: check `claude plugin list`, `/reload-plugins`, and that `python3` or `python` runs.
- Rule 6 silent: the status line is not configured (see above).
- Run a hook by hand: `echo '{"session_id":"x","hook_event_name":"PreToolUse","tool_name":"Read","tool_input":{"file_path":"big.txt"}}' | python scripts/event_handler.py`
- Reset state: delete `~/.claude/funny-programming-with-julia/state.db`.

## Development and testing
```
pip install -r requirements-dev.txt
pytest
```
Tests use mocks for Git/GitHub and Claude Code events; no real repository or network is needed.

## Author
Yuliya Los. Licensed under MIT (see `LICENSE`).
