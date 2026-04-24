"""Tool implementations exposed to the agent.

Each tool has:
  - a JSON schema describing inputs
  - a Python callable `fn(args) -> str`
  - optionally a `policy(args) -> 'allow'|'deny'|'ask'` function
"""
from __future__ import annotations

import base64
import os
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

import requests


# ======================================================================
# Shell safety policy
# ======================================================================

def _split_env_list(name: str) -> list[str]:
    raw = os.getenv(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


DEFAULT_ALLOWLIST = [
    "ls", "pwd", "echo", "cat", "head", "tail", "wc", "grep", "rg", "find",
    "file", "stat", "du", "df", "date", "whoami", "uname", "which", "type",
    "git", "curl", "awk", "sed", "cut", "sort", "uniq", "jq", "tr",
    "python3", "node", "npm", "yarn", "pnpm", "brew",
]
DEFAULT_DENYLIST = [
    "rm", "sudo", "chmod", "chown", "mv", "dd", "mkfs", "shutdown", "reboot", "kill",
]


import re as _re

_SHELL_SEP_RE = _re.compile(r"\|\||&&|;|\||&")


def _shell_policy(args: dict) -> str:
    """Return 'allow', 'deny', or 'ask' for a proposed run_shell call.

    Splits on shell separators (||, &&, ;, |, &) and checks the head of
    each segment against the allow/deny lists.
    """
    command = args.get("command", "")
    allow = _split_env_list("SHELL_ALLOWLIST") or DEFAULT_ALLOWLIST
    deny = _split_env_list("SHELL_DENYLIST") or DEFAULT_DENYLIST

    if not command.strip():
        return "ask"

    segments = [s.strip() for s in _SHELL_SEP_RE.split(command) if s and s.strip()]
    heads: list[str] = []
    for seg in segments:
        try:
            tokens = shlex.split(seg)
        except ValueError:
            return "ask"
        if not tokens:
            continue
        heads.append(Path(tokens[0]).name)

    if not heads:
        return "ask"
    for head in heads:
        if head in deny:
            return "deny"
    if all(head in allow for head in heads):
        return "allow"
    return "ask"


# ======================================================================
# Implementations
# ======================================================================

def _read_file(path: str, max_bytes: int = 100_000) -> str:
    p = Path(path).expanduser()
    if not p.is_file():
        return f"ERROR: not a file: {p}"
    data = p.read_bytes()[:max_bytes]
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def _write_file(path: str, content: str) -> str:
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"wrote {len(content)} chars to {p}"


def _list_dir(path: str = ".") -> str:
    p = Path(path).expanduser()
    if not p.is_dir():
        return f"ERROR: not a directory: {p}"
    entries = []
    for child in sorted(p.iterdir()):
        kind = "d" if child.is_dir() else "f"
        entries.append(f"{kind} {child.name}")
    return "\n".join(entries) or "(empty)"


def _run_shell(command: str) -> str:
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return "ERROR: command timed out after 60s"
    out = result.stdout.strip()
    err = result.stderr.strip()
    parts = [f"exit_code: {result.returncode}"]
    if out:
        parts.append(f"stdout:\n{out}")
    if err:
        parts.append(f"stderr:\n{err}")
    return "\n".join(parts)


def _clipboard_read(_args: dict | None = None) -> str:
    try:
        r = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=5)
        return r.stdout
    except Exception as e:  # noqa: BLE001
        return f"ERROR: pbpaste failed: {e}"


def _clipboard_write(text: str) -> str:
    try:
        subprocess.run(["pbcopy"], input=text, text=True, timeout=5, check=True)
        return f"copied {len(text)} chars to clipboard"
    except Exception as e:  # noqa: BLE001
        return f"ERROR: pbcopy failed: {e}"


def _screenshot(region: str = "full", save_path: str | None = None) -> str:
    if save_path:
        out = Path(save_path).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
    else:
        out = Path(tempfile.gettempdir()) / f"ai-agent-shot-{os.getpid()}.png"

    args = ["screencapture", "-x"]
    if region == "interactive":
        args.append("-i")
    args.append(str(out))
    try:
        subprocess.run(args, check=True, timeout=60)
    except Exception as e:  # noqa: BLE001
        return f"ERROR: screencapture failed: {e}"

    size = out.stat().st_size if out.exists() else 0
    result = f"saved: {out}\nsize: {size} bytes"
    if size and size < 500_000:
        b64 = base64.b64encode(out.read_bytes()).decode("ascii")
        result += f"\nbase64_png: {b64[:120]}... (truncated)"
    return result


def _notify(title: str, message: str = "") -> str:
    script = f"display notification {message!r} with title {title!r}"
    try:
        subprocess.run(["osascript", "-e", script], check=True, timeout=5)
        return "notification sent"
    except Exception as e:  # noqa: BLE001
        return f"ERROR: osascript failed: {e}"


def _web_search(query: str, max_results: int = 5) -> str:
    try:
        r = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_redirect": 1, "no_html": 1},
            timeout=15,
        )
        data = r.json()
    except Exception as e:  # noqa: BLE001
        return f"ERROR: search failed: {e}"

    lines = []
    if data.get("AbstractText"):
        lines.append(f"Summary: {data['AbstractText']}")
        if data.get("AbstractURL"):
            lines.append(f"Source: {data['AbstractURL']}")
    for topic in (data.get("RelatedTopics") or [])[:max_results]:
        if isinstance(topic, dict) and topic.get("Text"):
            lines.append(f"- {topic['Text']} ({topic.get('FirstURL', '')})")
    return "\n".join(lines) or "No results."


def _http_request(
    url: str,
    method: str = "GET",
    headers: dict | None = None,
    body: str | None = None,
    params: dict | None = None,
    max_body_chars: int = 8000,
) -> str:
    method = (method or "GET").upper()
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
        return f"ERROR: unsupported HTTP method: {method}"
    try:
        resp = requests.request(
            method=method, url=url,
            headers=headers or None, data=body, params=params or None,
            timeout=30, allow_redirects=True,
        )
    except Exception as e:  # noqa: BLE001
        return f"ERROR: request failed: {e}"

    text = resp.text or ""
    if len(text) > max_body_chars:
        extra = len(text) - max_body_chars
        text = text[:max_body_chars] + f"\n... [truncated {extra} chars]"
    header_lines = "\n".join(f"{k}: {v}" for k, v in resp.headers.items())
    return (
        f"status: {resp.status_code} {resp.reason}\n"
        f"url: {resp.url}\n"
        f"headers:\n{header_lines}\n"
        f"body:\n{text}"
    )


# ======================================================================
# Registry
# ======================================================================

TOOLS: dict[str, dict[str, Any]] = {
    "read_file": {
        "description": "Read a text file from disk.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "fn": lambda a: _read_file(a["path"]),
    },
    "write_file": {
        "description": "Write text to a file (overwrites). Creates parent dirs.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
        "fn": lambda a: _write_file(a["path"], a["content"]),
    },
    "list_dir": {
        "description": "List entries in a directory.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "default": "."}},
            "required": [],
        },
        "fn": lambda a: _list_dir(a.get("path", ".")),
    },
    "run_shell": {
        "description": (
            "Run a zsh command on macOS. Commands on the allowlist run immediately; "
            "unknown commands prompt the user; denylisted commands are refused."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
        },
        "fn": lambda a: _run_shell(a["command"]),
        "policy": _shell_policy,
    },
    "clipboard_read": {
        "description": "Read the current macOS clipboard contents.",
        "input_schema": {"type": "object", "properties": {}, "required": []},
        "fn": _clipboard_read,
    },
    "clipboard_write": {
        "description": "Write text to the macOS clipboard.",
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        "fn": lambda a: _clipboard_write(a["text"]),
    },
    "screenshot": {
        "description": (
            "Capture a macOS screenshot. region='full' (default) or 'interactive'. "
            "Optional save_path."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "region": {"type": "string", "enum": ["full", "interactive"], "default": "full"},
                "save_path": {"type": "string"},
            },
            "required": [],
        },
        "fn": lambda a: _screenshot(a.get("region", "full"), a.get("save_path")),
    },
    "notify": {
        "description": "Send a macOS desktop notification. Use to ping the user when a long task finishes.",
        "input_schema": {
            "type": "object",
            "properties": {"title": {"type": "string"}, "message": {"type": "string"}},
            "required": ["title"],
        },
        "fn": lambda a: _notify(a["title"], a.get("message", "")),
    },
    "http_request": {
        "description": (
            "HTTP client. Supports GET/POST/PUT/PATCH/DELETE/HEAD/OPTIONS with headers, "
            "query params, and body. Returns status, headers, and body."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "method": {
                    "type": "string",
                    "enum": ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
                    "default": "GET",
                },
                "headers": {"type": "object", "additionalProperties": {"type": "string"}},
                "params": {"type": "object", "additionalProperties": {"type": "string"}},
                "body": {"type": "string"},
            },
            "required": ["url"],
        },
        "fn": lambda a: _http_request(
            url=a["url"], method=a.get("method", "GET"),
            headers=a.get("headers"), body=a.get("body"), params=a.get("params"),
        ),
    },
    "web_search": {
        "description": "Search the web via DuckDuckGo.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
        "fn": lambda a: _web_search(a["query"]),
    },
}


# ======================================================================
# Skills (dynamic tools)
# ======================================================================

from skills import load_skills, register_skills  # noqa: E402


def _list_skills(_args: dict) -> str:
    skills = load_skills()
    if not skills:
        return "No skills found. Add one under skills/<name>/SKILL.md"
    lines = []
    for name, s in skills.items():
        active = (s["dir"] / "run.sh").exists() or (s["dir"] / "run.py").exists()
        kind = "active" if active else "info"
        lines.append(f"- skill_{name} [{kind}]: {s['description']}")
    return "\n".join(lines)


def _reload_skills(_args: dict) -> str:
    added = register_skills(TOOLS)
    return f"Reloaded {len(added)} skills: {', '.join(added) or '(none)'}"


TOOLS["list_skills"] = {
    "description": "List all dynamically-loaded skills available to you.",
    "input_schema": {"type": "object", "properties": {}, "required": []},
    "fn": _list_skills,
}

TOOLS["reload_skills"] = {
    "description": "Re-scan the skills directory and refresh skill_* tools.",
    "input_schema": {"type": "object", "properties": {}, "required": []},
    "fn": _reload_skills,
}

register_skills(TOOLS)


def get_tool(name: str) -> Callable[[dict], str] | None:
    t = TOOLS.get(name)
    return t["fn"] if t else None


def get_policy(name: str) -> Callable[[dict], str] | None:
    t = TOOLS.get(name)
    return t.get("policy") if t else None
