---
name: summarize_repo
description: Produce a concise summary of a local git repository (languages, structure, recent activity).
args: path
---
You are summarizing a git repository.

1. Use `list_dir` on the given `path` to see the top-level structure.
2. If a `README.md` exists, `read_file` it (first ~200 lines is enough).
3. Run `run_shell` with `git -C <path> log --oneline -n 10` to get recent commits.
4. Run `run_shell` with `git -C <path> ls-files | head -50` to sample tracked files.
5. Identify the primary language(s) from file extensions.

Produce a final answer with these sections:
- **Purpose** (from README or inferred)
- **Primary languages**
- **Key directories**
- **Recent activity** (last 10 commits, one-liner summary)
