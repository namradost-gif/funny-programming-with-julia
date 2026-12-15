---
name: code-review
description: Run a code review of the current branch's changes and mark it as completed so the Funny Programming plugin knows a review happened (rules 1, 2, 5). Use before opening a pull request.
---

# Code review checkpoint

1. Review the diff of the current branch (`git diff <base>...HEAD`) for correctness, security, tests and readability.
2. Report findings to the user, ordered by severity.
3. Finish with a one-line verdict. Completion of this skill is what the plugin counts as one **completed review cycle** for the current branch and commit.

Notes:
- The plugin only observes. It never creates PRs, commits or edits code because of a review.
- A review that was merely requested (e.g. a reviewer assigned on GitHub) is not a completed review.
- The plugin's humorous messages are static and belong to the plugin; never reproduce, rephrase or "improve" them.
