"""Provider adapters for Anthropic (Claude) and OpenAI (ChatGPT).

Each `run_*(user_message, on_tool_call, session, *, stream=False)` runs a
tool-using loop until the model returns a final text answer. State lives
in the `Session` object: messages are appended as they're produced, and
usage is recorded after the final turn.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Callable

from session import Session, estimate_cost
from tools import TOOLS


SYSTEM_PROMPT = (
    "You are a helpful multi-step agent running on a user's macOS machine. "
    "You can call tools to read/write files, list directories, run shell commands, "
    "make HTTP requests, read/write the clipboard, take screenshots, send "
    "notifications, search the web, and invoke dynamic skills. Prefer small, "
    "verifiable steps. When finished, produce a concise final answer."
)

ToolHandler = Callable[[str, dict], str]


@dataclass
class RunResult:
    answer: str
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""

    @property
    def cost_usd(self) -> float:
        return estimate_cost(self.model, self.input_tokens, self.output_tokens)


# ======================================================================
# Anthropic (Claude)
# ======================================================================

def _anthropic_tools_schema() -> list[dict]:
    return [
        {"name": n, "description": s["description"], "input_schema": s["input_schema"]}
        for n, s in TOOLS.items()
    ]


def run_claude(
    user_message: str,
    on_tool_call: ToolHandler,
    session: Session,
    *,
    stream: bool = False,
    max_steps: int = 12,
) -> RunResult:
    import anthropic

    client = anthropic.Anthropic()
    model = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-5")
    tools = _anthropic_tools_schema()

    # Seed new user turn.
    session.append_message({"role": "user", "content": user_message})

    total_in = total_out = 0
    final_text = ""

    for _ in range(max_steps):
        kwargs = dict(
            model=model, max_tokens=4096, system=SYSTEM_PROMPT,
            tools=tools, messages=session.messages,
        )
        content_blocks: list[Any] = []
        stop_reason = None

        if stream:
            with client.messages.stream(**kwargs) as s:
                for text in s.text_stream:
                    sys.stdout.write(text)
                    sys.stdout.flush()
                sys.stdout.write("\n")
                final = s.get_final_message()
            content_blocks = list(final.content)
            stop_reason = final.stop_reason
            total_in += final.usage.input_tokens
            total_out += final.usage.output_tokens
        else:
            resp = client.messages.create(**kwargs)
            content_blocks = list(resp.content)
            stop_reason = resp.stop_reason
            total_in += resp.usage.input_tokens
            total_out += resp.usage.output_tokens

        # Store assistant turn (convert Block objects -> dicts for persistence).
        assistant_content = [_block_to_dict(b) for b in content_blocks]
        session.append_message({"role": "assistant", "content": assistant_content})

        if stop_reason != "tool_use":
            final_text = "\n".join(
                b["text"] for b in assistant_content if b.get("type") == "text"
            ).strip()
            break

        # Execute each tool_use block.
        tool_results = []
        for b in assistant_content:
            if b.get("type") != "tool_use":
                continue
            result = on_tool_call(b["name"], b.get("input") or {})
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": b["id"],
                "content": result,
            })
        session.append_message({"role": "user", "content": tool_results})
    else:
        final_text = "[agent] max steps reached without final answer"

    result = RunResult(final_text, total_in, total_out, model)
    session.append_usage(total_in, total_out, result.cost_usd)
    return result


def _block_to_dict(block: Any) -> dict:
    if hasattr(block, "model_dump"):
        return block.model_dump(exclude_none=True)
    return dict(block)  # fallback


# ======================================================================
# OpenAI (ChatGPT)
# ======================================================================

def _openai_tools_schema() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": n,
                "description": s["description"],
                "parameters": s["input_schema"],
            },
        }
        for n, s in TOOLS.items()
    ]


def run_openai(
    user_message: str,
    on_tool_call: ToolHandler,
    session: Session,
    *,
    stream: bool = False,
    max_steps: int = 12,
) -> RunResult:
    from openai import OpenAI

    client = OpenAI()
    model = os.getenv("OPENAI_MODEL", "gpt-4o")
    tools = _openai_tools_schema()

    # First message: prepend system prompt if session is fresh.
    if not session.messages:
        session.append_message({"role": "system", "content": SYSTEM_PROMPT})
    session.append_message({"role": "user", "content": user_message})

    total_in = total_out = 0
    final_text = ""

    for _ in range(max_steps):
        if stream:
            msg, usage = _openai_stream_turn(client, model, session.messages, tools)
        else:
            resp = client.chat.completions.create(
                model=model, messages=session.messages, tools=tools,
            )
            msg = resp.choices[0].message.model_dump(exclude_none=True)
            usage = resp.usage

        total_in += getattr(usage, "prompt_tokens", 0) or 0
        total_out += getattr(usage, "completion_tokens", 0) or 0
        session.append_message(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            final_text = (msg.get("content") or "").strip()
            break

        for call in tool_calls:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            result = on_tool_call(name, args)
            session.append_message({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": result,
            })
    else:
        final_text = "[agent] max steps reached without final answer"

    result = RunResult(final_text, total_in, total_out, model)
    session.append_usage(total_in, total_out, result.cost_usd)
    return result


def _openai_stream_turn(client, model: str, messages: list[dict], tools: list[dict]):
    """Run one streaming turn; returns (assistant_message_dict, usage_obj)."""
    stream = client.chat.completions.create(
        model=model, messages=messages, tools=tools,
        stream=True, stream_options={"include_usage": True},
    )
    content_parts: list[str] = []
    tool_calls_acc: dict[int, dict] = {}
    usage = None

    for event in stream:
        if event.usage is not None:
            usage = event.usage
        if not event.choices:
            continue
        delta = event.choices[0].delta
        if delta.content:
            sys.stdout.write(delta.content)
            sys.stdout.flush()
            content_parts.append(delta.content)
        if delta.tool_calls:
            for tc in delta.tool_calls:
                idx = tc.index
                acc = tool_calls_acc.setdefault(idx, {
                    "id": None, "type": "function",
                    "function": {"name": "", "arguments": ""},
                })
                if tc.id:
                    acc["id"] = tc.id
                if tc.function and tc.function.name:
                    acc["function"]["name"] = tc.function.name
                if tc.function and tc.function.arguments:
                    acc["function"]["arguments"] += tc.function.arguments

    if content_parts:
        sys.stdout.write("\n")

    msg: dict[str, Any] = {"role": "assistant", "content": "".join(content_parts) or None}
    if tool_calls_acc:
        msg["tool_calls"] = [tool_calls_acc[i] for i in sorted(tool_calls_acc)]
    return msg, usage


PROVIDERS: dict[str, Callable[..., RunResult]] = {
    "claude": run_claude,
    "openai": run_openai,
}
