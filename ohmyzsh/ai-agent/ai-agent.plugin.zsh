# ai-agent oh-my-zsh plugin
#
# Exposes the Gemini/ChatGPT tool-using agent as a shell function, with
# aliases, tab completion, and a ctrl-x-a keybinding to run the current
# command line through the agent.
#
# Configure (set before `plugins=(... ai-agent)` in ~/.zshrc):
#   AI_AGENT_HOME   Path to the ai-agent-cli project
#                   (default: $HOME/CascadeProjects/ai-agent-cli)
#   AI_AGENT_PYTHON Python executable
#                   (default: $AI_AGENT_HOME/.venv/bin/python if it exists,
#                   else python3)

: ${AI_AGENT_HOME:="$HOME/CascadeProjects/ai-agent-cli"}

if [[ -z "$AI_AGENT_PYTHON" ]]; then
  if [[ -x "$AI_AGENT_HOME/.venv/bin/python" ]]; then
    AI_AGENT_PYTHON="$AI_AGENT_HOME/.venv/bin/python"
  else
    AI_AGENT_PYTHON="python3"
  fi
fi

# Core launcher: run the agent with any args.
ai() {
  if [[ ! -d "$AI_AGENT_HOME" ]]; then
    print -u2 "ai-agent: AI_AGENT_HOME not found: $AI_AGENT_HOME"
    return 1
  fi
  ( cd "$AI_AGENT_HOME" && "$AI_AGENT_PYTHON" agent.py "$@" )
}

# Provider shortcuts.
ai-gemini() { ai --provider gemini "$@" }
ai-gpt()    { ai --provider openai "$@" }

# Ask the agent about the *last* shell command + its exit status.
# Great for "why did this fail?".
ai-explain-last() {
  local last_cmd="$(fc -ln -1 | sed 's/^[[:space:]]*//')"
  ai "Explain this zsh command and what it does. If relevant, suggest fixes. Command: ${last_cmd}"
}

# Ask the agent to propose a shell command for a natural-language goal.
# Usage: ai-cmd "find all PDFs modified this week"
ai-cmd() {
  if (( $# == 0 )); then
    print -u2 "usage: ai-cmd <description>"
    return 1
  fi
  ai "Propose a single zsh command for macOS that accomplishes: $*. Reply with the command in a fenced code block and a one-line explanation."
}

# List available skills.
ai-skills() { ai "Call the list_skills tool and show me its output verbatim." }

# Scaffold a new skill directory. Usage: ai-skill-new <name> [description]
ai-skill-new() {
  if (( $# == 0 )); then
    print -u2 "usage: ai-skill-new <name> [description]"
    return 1
  fi
  local name="$1"; shift
  local desc="${*:-TODO: describe this skill}"
  local dir="${AI_AGENT_SKILLS_DIR:-$AI_AGENT_HOME/skills}/$name"
  if [[ -e "$dir" ]]; then
    print -u2 "skill already exists: $dir"
    return 1
  fi
  mkdir -p "$dir"
  cat > "$dir/SKILL.md" <<EOF
---
name: $name
description: $desc
---
Write the step-by-step instructions the agent should follow here.
EOF
  print "created $dir/SKILL.md"
  print "tip: add a run.sh for an active skill, then run \`ai \"reload skills\"\`"
}

# ZLE widget: send current command line buffer to the agent as a prompt.
# Bound to Ctrl-X, then A.
_ai_agent_run_buffer() {
  if [[ -z "$BUFFER" ]]; then
    zle -M "ai-agent: buffer is empty"
    return
  fi
  zle -I
  ai "$BUFFER"
}
zle -N _ai_agent_run_buffer
bindkey '^Xa' _ai_agent_run_buffer

# --- completion ---

_ai() {
  local -a opts
  opts=(
    '--provider[which LLM provider to use]:provider:(gemini openai)'
    '--yes[auto-approve shell commands]'
    '(-h --help)'{-h,--help}'[show help]'
    '*::prompt:'
  )
  _arguments -s $opts
}
compdef _ai ai
compdef _ai ai-gemini
compdef _ai ai-gpt
