# ai-agent (oh-my-zsh plugin)

Shell integration for the `ai-agent-cli` Gemini/ChatGPT agent.

## Install

```bash
ln -s ~/CascadeProjects/ai-agent-cli/ohmyzsh/ai-agent \
      ${ZSH_CUSTOM:-$HOME/.oh-my-zsh/custom}/plugins/ai-agent
```

Then enable it in `~/.zshrc`:

```zsh
plugins=(git ... ai-agent)
```

Optional overrides (set **before** the `plugins=` line):

```zsh
export AI_AGENT_HOME="$HOME/CascadeProjects/ai-agent-cli"
export AI_AGENT_PYTHON="$AI_AGENT_HOME/.venv/bin/python"
```

Reload: `source ~/.zshrc` (or open a new terminal).

## Commands

- `ai "<prompt>"` — run the agent (auto-detects provider)
- `ai-gemini "<prompt>"` — force Gemini
- `ai-gpt "<prompt>"` — force ChatGPT
- `ai-cmd "<goal>"` — ask agent to propose a zsh command
- `ai-explain-last` — explain the previous command in your history
- `ai-skills` — list the agent's dynamic skills
- `ai-skill-new <name> [description]` — scaffold a new skill directory
- **Ctrl-X then A** — send the current command-line buffer to the agent

Tab completion works on all three `ai*` commands (completes `--provider`, `--yes`).

## Examples

```zsh
ai "list files in ~/Downloads larger than 100MB and write a summary to notes.md"
ai-gemini --yes "curl httpbin.org/get and tell me the origin IP"
ai-cmd "rename all .jpeg files in current dir to .jpg"
```

Type a half-formed thought at the prompt, hit **Ctrl-X A**, and the agent takes it from there.
