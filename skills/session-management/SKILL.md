---
name: session-management
description: Manage long Claude Code sessions - context usage, skills and agents sprawl, breaks (rules 6, 10, 11, 12).
---

# Session hygiene

- **Context (rule 6):** the plugin sees context usage only via the status line. Point `statusLine.command` in your settings at `scripts/statusline.py` of this plugin (see README). When usage passes 70%, consider `/compact` or a fresh session. The plugin never compacts for you.
- **Skills (rule 10):** invoke only the skills you need; 5+ in 10 minutes triggers a notification.
- **Agents (rule 11):** check on long-running agents. The plugin never stops an agent.
- **Breaks (rule 12):** after 4 hours of session time, take a break.
