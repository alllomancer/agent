# Skills

Drop-in directory of dynamic skills the agent can invoke. Each subdirectory is one skill and **must** contain a `SKILL.md`.

## Skill anatomy

```
skills/
  my_skill/
    SKILL.md       # required
    run.sh         # optional — makes the skill "active" (executes)
    run.py         # optional — alternative to run.sh
    ...            # any supporting files
```

### `SKILL.md` format

```markdown
---
name: my_skill
description: One-liner shown to the model so it knows when to use this skill.
args: query, max_results
---
Instructions the agent follows when this skill is invoked. Write these like you'd write a short runbook: what to check, what tools to call, what the final output should look like.
```

Frontmatter fields:
- **name** (required) — snake_case. Exposed to the model as `skill_<name>`.
- **description** (required) — shown in the tool list so the model picks it.
- **args** (optional) — comma-separated arg names. They become string parameters in the tool's JSON schema. Omit for freeform.

### Informational vs. active skills

- **Informational** (no `run.*`): invoking returns the markdown body; the agent reads the instructions and executes them using its other tools.
- **Active** (`run.sh` or `run.py` present): invoking runs the script with the tool args as JSON on stdin, and returns stdout/stderr.

Example `run.sh`:
```bash
#!/usr/bin/env bash
set -euo pipefail
args="$(cat)"                       # JSON from agent
query="$(echo "$args" | jq -r .query)"
echo "Searching for: $query"
# ... do stuff ...
```
Remember to `chmod +x run.sh`.

## Managing skills

- **Add**: drop a folder in here. Either restart the agent or call the `reload_skills` tool mid-session (e.g. say "reload skills" to the agent).
- **List**: ask the agent to call `list_skills`, or run `python agent.py "list your skills"`.
- **Override location**: set `AI_AGENT_SKILLS_DIR` to a different path (e.g. `~/ai-skills`) to share skills across projects.
