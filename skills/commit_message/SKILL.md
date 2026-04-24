---
name: commit_message
description: Write a Conventional Commits message for the currently staged changes.
args: path, scope_hint
---
You generate git commit messages following the Conventional Commits spec.

Inputs:
- `path`: repo path (default `.`)
- `scope_hint`: optional scope to prefer (e.g. `auth`, `cli`)

Steps:
1. `run_shell` → `git -C <path> diff --staged --stat` to get a file summary.
2. `run_shell` → `git -C <path> diff --staged` for the full diff. If it's empty, tell the user nothing is staged and stop.
3. Infer:
   - **type**: `feat` / `fix` / `refactor` / `docs` / `test` / `chore` / `perf` / `build` / `ci` / `style`
   - **scope**: use `scope_hint` if provided; otherwise derive from the most-changed top-level directory or the single file changed
   - **breaking change**: look for removed public APIs or signature changes; if present, add `!` after the scope and a `BREAKING CHANGE:` footer

Produce output in exactly this format (inside a fenced block so the user can copy it):

```
<type>(<scope>): <short imperative subject, ≤72 chars>

<optional body: motivation and context, wrapped at 72 chars>

<optional footer(s): BREAKING CHANGE: ... / Refs: #123>
```

Do not include any prose outside the fenced block except a one-line suggested `git commit` command.
