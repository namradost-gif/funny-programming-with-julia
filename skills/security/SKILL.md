---
name: security
description: Check changes for exposed credentials (API keys, tokens, passwords, private keys, DB URLs) before commit or PR, and explain how the plugin's security warning works (rule 4).
---

# Credential exposure check

1. Look at staged changes and the PR diff for secrets: `git diff --cached`, `git diff <base>...HEAD`.
2. Never print a secret value in your answer or logs - name the file and kind of secret only.
3. Recommend remediation to the user (remove from history, rotate the credential, use env vars or a secret manager). Do not rotate, delete or rewrite anything yourself without being asked.

The plugin's hooks emit a plain `SECURITY WARNING` whenever a likely secret is written, staged or part of a PR. That warning is never suppressed or replaced by a joke; the humorous message is an extra line.
