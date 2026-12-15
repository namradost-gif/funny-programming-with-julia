# Changelog

## 0.1.0
- Initial release: 12 rules, static Russian messages (`messages/ru.json`), JSON config, SQLite per-session state.
- Hooks: SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, SubagentStart, SubagentStop, TaskCompleted, Stop, SessionEnd.
- Optional status-line script for context usage (rule 6).
- Four skills: code-review, security, task-management, session-management.
- 119 pytest tests.
