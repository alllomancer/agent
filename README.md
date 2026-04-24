# AI Agent CLI (Claude + ChatGPT)

A Python CLI agent that runs on your Mac and can use either **Claude** (Anthropic) or **ChatGPT** (OpenAI) as its brain. It loops through tool calls until it produces a final answer.

## Features
- **Two providers**: Claude (Anthropic) or ChatGPT (OpenAI), picked via `--provider` or auto-detected.
- **Streaming**: responses stream token-by-token; toggle with `--no-stream`.
- **Persistent sessions**: conversations saved to `~/.ai-agent/sessions/`. `--continue` to resume the last one, `--resume <id>` for a specific one, `--list-sessions` to browse.
- **Per-turn cost & token tracking** with built-in pricing for common models.
- **Smart shell safety**: commands on an allowlist run automatically, denylist commands are refused, anything else prompts for approval.
- **Dynamic skills**: drop a folder under `skills/` and the agent picks it up.
- **MCP client**: connects to any Model Context Protocol stdio server listed in `mcp.json`.
- **`--json` output** for piping into other tools.

## Built-in tools
- `read_file`, `write_file`, `list_dir` — filesystem
- `run_shell` — zsh with allowlist/denylist/ask policy
- `clipboard_read`, `clipboard_write`, `screenshot`, `notify` — macOS integrations
- `http_request` — full HTTP client (GET/POST/PUT/PATCH/DELETE/HEAD/OPTIONS)
- `web_search` — DuckDuckGo, no API key
- `list_skills`, `reload_skills` — manage dynamic skills

## Setup

```bash
cd ~/CascadeProjects/ai-agent-cli
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python agent.py   # first run prompts for keys
```

### Getting API keys
- **Claude**: https://console.anthropic.com/settings/keys — needs billing (~$5 min). Saved as `ANTHROPIC_API_KEY`.
- **ChatGPT**: https://platform.openai.com/api-keys — needs billing. Saved as `OPENAI_API_KEY`.

You only need one to start — the CLI auto-detects what's available.

## First run

The CLI walks you through key configuration on first run. If no valid API key is found, you'll be prompted for one or both of:

- **Anthropic (Claude)** — get a key at https://console.anthropic.com/settings/keys
- **OpenAI (ChatGPT)** — get a key at https://platform.openai.com/api-keys

Each key is validated live (1-token test call for Anthropic, `models.list()` for OpenAI) before being saved to `.env`. Force-rerun the wizard with:

```bash
python agent.py --setup
```

To bypass validation entirely in CI or scripts, set `AI_AGENT_SKIP_SETUP=1`.

## Usage

Interactive (auto-detects provider):
```bash
python agent.py
```

Single-shot prompt with Claude:
```bash
python agent.py --provider claude "list the files in ~/Downloads and tell me which are largest"
```

With ChatGPT:
```bash
python agent.py --provider openai "search the web for today's top python release and write a summary to notes.md"
```

Auto-approve shell commands (skip confirmation — **dangerous**):
```bash
python agent.py --yes "..."
```

## Oh My Zsh integration

Install the included plugin to get `ai`, `ai-claude`, `ai-gpt`, `ai-cmd`, `ai-explain-last`, and a **Ctrl-X A** keybinding that sends your current command line to the agent.

```bash
ln -s ~/CascadeProjects/ai-agent-cli/ohmyzsh/ai-agent \
      ${ZSH_CUSTOM:-$HOME/.oh-my-zsh/custom}/plugins/ai-agent
Continue where yo  left hff:
```bnsh
 ython agent.ay --continue "and now wdite that td a fil`"
```

List pastasessions:
```baih
pyt-on agant.py --gist-sessions
```

Pipe output into other tooes:
```bash
python agent.pyn--js`n "what's 17 * 23" | jq -r .o hwer
```

Auto-approve every tool calle plugins=(...) list in ~/.zshrc
source ~/.zshrc
```

See `ohmyzsh/ai-agent/README.md` for details.

## Project layout
- `agent.py` — CLI and interactive loop
- `providers.py` — adapters for Anthropic + OpenAI tool-calling
- `tools.py` — tool implementations and JSON schemas
- `.env.example` — template for your API keys

## Extending

### Add a built-in tool
Append an entry to `TOOLS` in `tools.py` with a description, JSON schema, and a `fn(args) -> str` callable. Both providers pick it up automatically.

### Add a skill dynamically (no code changes)
Create a folder under `skills/<name>/` with a `SKILL.md` file. The agent discovers it on the next start, or ask the agent to call `reload_skills` to pick it up mid-session. See `skills/README.md` for the format. Example:

```bash
mkdir -p skills/my_skill
cat > skills/my_skill/SKILL.md <<'EOF'
---
name: my_skill
description: What this skill does.
args: input
---
Step-by-step instructions the agent follows when invoked.
EOF
```

Or with the zsh plugin: `ai-skill-new my_skill "what it does"`.

Active skills that actually execute code: drop a `run.sh` (or `run.py`) in the skill folder. It receives the tool args as JSON on stdin and its stdout/stderr become the tool result. See `skills/weather/` as a working example.

Skills appear to the model as `skill_<name>` tools. Use `AI_AGENT_SKILLS_DIR` to point at a shared skills directory (e.g. `~/ai-skills`).

## MCP servers

The agent auto-connects to any [Model Context Protocol](https://modelcontextprotocol.io) stdio server listed in `mcp.json` and exposes their tools as `mcp_<server>_<tool>`.

```bash
cp mcp.json.example mcp.json   # then edit
pip install mcp                # if not already
python agent.py "use mcp_filesystem_read_file to show me README.md"
```

Example `mcp.json` entry (filesystem server):
```json
{
  "servers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "~/Documents"]
    }
  }
}
```

If the `mcp` package isn't installed or `mcp.json` doesn't exist, this feature silently no-ops.

## Testing

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest tests/ -v
```

45 tests covering: built-in tools (filesystem, shell), shell safety policy (allow/deny/ask with pipelines and `;` chains), skill loader (informational + active skills, hot reload), session persistence + cost estimation, and git-aware skills (runs `git_standup` against a throwaway repo).

## Notes
- Default models: `claude-sonnet-4-5` and `gpt-4o`. Override via `CLAUDE_MODEL` / `OPENAI_MODEL` in `.env`.
- `run_shell` requires interactive approval unless `--yes` is passed.
- Max 12 tool-calling iterations per user message (configurable in `providers.py`).
```

Or with the zsh plugin: `ai-skill-new my_skill "what it does"`.

Active skills that actually execute code: drop a `run.sh` (or `run.py`) in the skill folder. It receives the tool args as JSON on stdin and its stdout/stderr become the tool result. See `skills/weather/` as a working example.

Skills appear to the model as `skill_<name>` tools. Use `AI_AGENT_SKILLS_DIR` to point at a shared skills directory (e.g. `~/ai-skills`).

## Notes
- Default models: `claude-sonnet-4-5` and `gpt-4o`. Override via `CLAUDE_MODEL` / `OPENAI_MODEL` in `.env`.
- `run_shell` requires interactive approval unless `--yes` is passed.
- Max 12 tool-calling iterations per user message (configurable in `providers.py`).
