---
name: task-management
description: Decompose a large or long-running task into milestones with visible progress (helps avoid the "task too big / no progress for 30 minutes" notification, rule 8).
---

# Task decomposition

1. Split the work into small subtasks, each with a verifiable outcome (a test passing, a commit, a documented milestone).
2. Track them with the task list; mark each completed as soon as it is done.
3. Commit or run tests after each stage.

The plugin counts these as meaningful progress: completed tasks, green test runs, commits, finished subagents. A task is only flagged when 30 minutes (configurable) pass with none of them.
