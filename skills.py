"""Dynamic skill loader.

A "skill" is a directory under `skills/` containing:

  SKILL.md  (required)   frontmatter + instructions
  run.sh    (optional)   executable; receives JSON args on stdin, prints result
  run.py    (optional)   same contract as run.sh
  ...       (any other files the skill needs)

SKILL.md format:
  ---
  name: my_skill              # unique, snake_case; exposed as tool `skill_my_skill`
  description: One-liner shown to the model.
  args: key1, key2            # optional: comma-separated arg names
  ---
  <markdown body = the instructions the agent must follow when this skill is invoked>

If a `run.sh` / `run.py` exists the skill is *active*: invoking it runs the
script with JSON args on stdin and returns stdout/stderr. Otherwise the skill
is *informational*: invoking it returns the markdown body so the agent follows
the instructions itself.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any


def _skills_dir() -> Path:
    override = os.getenv("AI_AGENT_SKILLS_DIR")
    if override:
        return Path(override).expanduser()
    return Path(__file__).parent / "skills"


_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.DOTALL)


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Tiny 'key: value' frontmatter parser — avoids a PyYAML dependency."""
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    meta: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    return meta, m.group(2)


def _run_script(script: Path, args: dict, cwd: Path) -> str:
    try:
        result = subprocess.run(
            [str(script)] if os.access(script, os.X_OK) else ["bash", str(script)]
            if script.suffix == ".sh"
            else ["python3", str(script)],
            input=json.dumps(args),
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(cwd),
        )
    except subprocess.TimeoutExpired:
        return "ERROR: skill script timed out after 120s"
    except Exception as e:  # noqa: BLE001
        return f"ERROR: failed to run skill: {e}"

    parts = [f"exit_code: {result.returncode}"]
    if result.stdout.strip():
        parts.append(f"stdout:\n{result.stdout.strip()}")
    if result.stderr.strip():
        parts.append(f"stderr:\n{result.stderr.strip()}")
    return "\n".join(parts)


def _build_skill_tool(skill: dict) -> dict:
    name = skill["name"]
    description = skill["description"]
    body = skill["body"]
    skill_dir: Path = skill["dir"]
    arg_names: list[str] = skill.get("arg_names", [])

    run_sh = skill_dir / "run.sh"
    run_py = skill_dir / "run.py"
    script = run_sh if run_sh.exists() else (run_py if run_py.exists() else None)

    # Build input schema from declared arg names; default to a freeform "args" string.
    if arg_names:
        properties = {n: {"type": "string"} for n in arg_names}
        input_schema = {"type": "object", "properties": properties, "required": []}
    else:
        input_schema = {
            "type": "object",
            "properties": {"args": {"type": "string", "description": "Freeform args"}},
            "required": [],
        }

    if script is not None:
        def fn(args: dict, _script=script, _dir=skill_dir) -> str:
            return _run_script(_script, args, _dir)
        full_desc = f"[skill:{name}] {description} (executes {script.name})"
    else:
        def fn(_args: dict, _body=body, _name=name) -> str:
            return (
                f"# Skill: {_name}\n"
                f"Follow these instructions to complete the task:\n\n{_body.strip()}"
            )
        full_desc = f"[skill:{name}] {description} (returns instructions to follow)"

    return {
        "description": full_desc,
        "input_schema": input_schema,
        "fn": fn,
    }


def load_skills() -> dict[str, dict]:
    """Return {skill_name: parsed_skill}. Safe to call repeatedly."""
    result: dict[str, dict] = {}
    root = _skills_dir()
    if not root.is_dir():
        return result
    for skill_md in sorted(root.glob("*/SKILL.md")):
        try:
            text = skill_md.read_text(encoding="utf-8")
        except OSError:
            continue
        meta, body = _parse_frontmatter(text)
        name = meta.get("name") or skill_md.parent.name
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", name):
            continue
        arg_names = [a.strip() for a in meta.get("args", "").split(",") if a.strip()]
        result[name] = {
            "name": name,
            "description": meta.get("description", "(no description)"),
            "body": body,
            "dir": skill_md.parent,
            "arg_names": arg_names,
        }
    return result


def register_skills(tools: dict[str, dict]) -> list[str]:
    """Add every discovered skill to `tools` as `skill_<name>`. Returns names added."""
    # Clear any previously-registered skill tools so reloads don't leak.
    for key in [k for k in tools if k.startswith("skill_")]:
        tools.pop(key)

    added: list[str] = []
    for name, skill in load_skills().items():
        tool_name = f"skill_{name}"
        tools[tool_name] = _build_skill_tool(skill)
        added.append(tool_name)
    return added
