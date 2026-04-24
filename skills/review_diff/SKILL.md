---
name: review_diff
description: Review the current git diff (staged or working copy) and produce actionable feedback.
args: scope, path
---
You are performing a code review on a local git repository.

Inputs:
- `scope`: one of `staged` (default), `working`, `branch`. `branch` compares against the repo's default branch.
- `path`: optional path to the repo (default `.`).

Steps:
1. Determine the repo path. Use `run_shell` with `git -C <path> rev-parse --show-toplevel` to confirm it's a git repo.
2. Fetch the diff:
   - scope=staged  → `git -C <path> diff --staged`
   - scope=working → `git -C <path> diff`
   - scope=branch  → find default branch with `git -C <path> symbolic-ref refs/remotes/origin/HEAD | sed 's@^refs/remotes/origin/@@'`, then `git -C <path> diff <default>...HEAD`
3. If the diff is empty, say so and stop.
4. If the diff is large (>500 lines), ask the model to summarize which files to focus on, then review the most-important hunks.

Produce a final review with these sections:
- **Summary** — one-paragraph description of what the change does
- **Risks / bugs** — concrete issues with file:line references
- **Style / readability** — suggestions
- **Tests** — whether coverage looks adequate; suggest missing cases
- **Verdict** — one of: ✅ looks good · ⚠️ changes requested · ❌ needs rework

Keep feedback concrete and grounded in the diff. Do not invent code that isn't there.
