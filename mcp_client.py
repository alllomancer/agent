"""Model Context Protocol (MCP) client integration.

Reads `mcp.json` from the project root (or $AI_AGENT_MCP_CONFIG), spawns each
configured stdio server, lists its tools, and registers them into the
shared TOOLS registry as `mcp_<server>_<tool>`.

Config format:
{
  "servers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "~/Documents"],
      "env": {"OPTIONAL_VAR": "value"}
    }
  }
}

If the `mcp` package isn't installed or no config exists, this module is a no-op.
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
from pathlib import Path
from typing import Any


def _config_path() -> Path:
    override = os.getenv("AI_AGENT_MCP_CONFIG")
    if override:
        return Path(override).expanduser()
    return Path(__file__).parent / "mcp.json"


def _load_config() -> dict:
    path = _config_path()
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


class _MCPRuntime:
    """Owns a dedicated asyncio loop in a background thread."""

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.thread: threading.Thread | None = None
        self._sessions: dict[str, Any] = {}   # server_name -> ClientSession
        self._exit_stacks: list[Any] = []     # hold AsyncExitStacks alive

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self.loop.run_forever, name="mcp-loop", daemon=True,
        )
        self.thread.start()

    def submit(self, coro) -> Any:
        assert self.loop is not None
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result()


_runtime = _MCPRuntime()


def register_mcp_tools(tools: dict[str, dict]) -> list[str]:
    """Connect to each configured MCP server and register its tools.
    Returns the list of tool keys added. Safe no-op if unavailable."""
    cfg = _load_config()
    servers = cfg.get("servers") or {}
    if not servers:
        return []

    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from contextlib import AsyncExitStack
    except ImportError:
        return []

    _runtime.start()

    async def connect(server_name: str, spec: dict) -> list[str]:
        params = StdioServerParameters(
            command=spec["command"],
            args=spec.get("args", []),
            env={**os.environ, **(spec.get("env") or {})},
        )
        stack = AsyncExitStack()
        read, write = await stack.enter_async_context(stdio_client(params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        _runtime._sessions[server_name] = session
        _runtime._exit_stacks.append(stack)

        listed = await session.list_tools()
        added: list[str] = []
        for t in listed.tools:
            tool_key = f"mcp_{server_name}_{t.name}"
            tools[tool_key] = _build_mcp_tool(server_name, t.name, t.description or "", t.inputSchema or {})
            added.append(tool_key)
        return added

    all_added: list[str] = []
    for name, spec in servers.items():
        try:
            added = _runtime.submit(connect(name, spec))
            all_added.extend(added)
        except Exception as e:  # noqa: BLE001
            # Surface a stub tool that reports the error so the user sees it.
            tools[f"mcp_{name}__error"] = {
                "description": f"[mcp:{name}] FAILED to connect: {e}",
                "input_schema": {"type": "object", "properties": {}, "required": []},
                "fn": lambda _a, _err=str(e): f"ERROR: mcp server '{name}' unavailable: {_err}",
            }
    return all_added


def _build_mcp_tool(server_name: str, tool_name: str, description: str, input_schema: dict) -> dict:
    async def _call(args: dict) -> str:
        session = _runtime._sessions[server_name]
        result = await session.call_tool(tool_name, arguments=args)
        # result.content is a list of content blocks; stringify them.
        parts: list[str] = []
        for block in (result.content or []):
            text = getattr(block, "text", None)
            if text is not None:
                parts.append(text)
            else:
                parts.append(str(block))
        if result.isError:
            return "ERROR: " + ("\n".join(parts) or "(no message)")
        return "\n".join(parts) or "(empty result)"

    def fn(args: dict, _c=_call) -> str:
        try:
            return _runtime.submit(_c(args))
        except Exception as e:  # noqa: BLE001
            return f"ERROR: mcp call failed: {e}"

    return {
        "description": f"[mcp:{server_name}] {description}",
        "input_schema": input_schema or {"type": "object", "properties": {}, "required": []},
        "fn": fn,
    }
