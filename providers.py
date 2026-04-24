"""Provider adapters for Google Gemini and OpenAI (ChatGPT).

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
# Google Gemini
# ======================================================================

# Gemini's tool schema is OpenAPI-subset JSON Schema. A few fields the
# other providers accept (like `additionalProperties`) aren't allowed,
# so we sanitize per-tool.
_GEMINI_SCHEMA_DROP = {"additionalProperties", "default"}


def _sanitize_schema(schema: dict) -> dict:
    if not isinstance(schema, dict):
        return schema
    out: dict = {}
    for k, v in schema.items():
        if k in _GEMINI_SCHEMA_DROP:
            continue
        if isinstance(v, dict):
            out[k] = _sanitize_schema(v)
        elif isinstance(v, list):
            out[k] = [_sanitize_schema(x) if isinstance(x, dict) else x for x in v]
        else:
            out[k] = v
    # Gemini requires object schemas to have at least one property; fake one if empty.
    if out.get("type") == "object" and not out.get("properties"):
        out["properties"] = {"_unused": {"type": "string"}}
    return out


def _gemini_function_declarations() -> list[dict]:
    return [
        {
            "name": n,
            "description": s["description"],
            "parameters": _sanitize_schema(s["input_schema"]),
        }
        for n, s in TOOLS.items()
    ]


def run_gemini(
    user_message: str,
    on_tool_call: ToolHandler,
    session: Session,
    *,
    stream: bool = False,
    max_steps: int = 12,
) -> RunResult:
    from google import genai
    from google.genai import types

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    client = genai.Client(api_key=api_key)
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    tools_cfg = [types.Tool(function_declarations=_gemini_function_declarations())]
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=tools_cfg,
    )

    # Seed new user turn.
    session.append_message({"role": "user", "parts": [{"text": user_message}]})

    total_in = total_out = 0
    final_text = ""

    for _ in range(max_steps):
        if stream:
            assembled_parts: list[dict] = []
            usage = None
            stream_iter = client.models.generate_content_stream(
                model=model, contents=session.messages, config=config,
            )
            for chunk in stream_iter:
                if chunk.usage_metadata is not None:
                    usage = chunk.usage_metadata
                for cand in (chunk.candidates or []):
                    for part in (cand.content.parts or []):
                        if getattr(part, "text", None):
                            sys.stdout.write(part.text)
                            sys.stdout.flush()
                            assembled_parts.append({"text": part.text})
                        elif getattr(part, "function_call", None):
                            fc = part.function_call
                            assembled_parts.append({
                                "function_call": {
                                    "name": fc.name,
                                    "args": dict(fc.args or {}),
                                }
                            })
            if any("text" in p for p in assembled_parts):
                sys.stdout.write("\n")
            parts_out = assembled_parts
        else:
            resp = client.models.generate_content(
                model=model, contents=session.messages, config=config,
            )
            usage = resp.usage_metadata
            parts_out = []
            for cand in (resp.candidates or []):
                for part in (cand.content.parts or []):
                    if getattr(part, "text", None):
                        parts_out.append({"text": part.text})
                    elif getattr(part, "function_call", None):
                        fc = part.function_call
                        parts_out.append({
                            "function_call": {
                                "name": fc.name,
                                "args": dict(fc.args or {}),
                            }
                        })

        if usage is not None:
            total_in += getattr(usage, "prompt_token_count", 0) or 0
            total_out += getattr(usage, "candidates_token_count", 0) or 0

        session.append_message({"role": "model", "parts": parts_out})

        tool_calls = [p["function_call"] for p in parts_out if "function_call" in p]
        if not tool_calls:
            final_text = "".join(p["text"] for p in parts_out if "text" in p).strip()
            break

        # Dispatch each function call and send results back.
        response_parts = []
        for call in tool_calls:
            result = on_tool_call(call["name"], call.get("args") or {})
            response_parts.append({
                "function_response": {
                    "name": call["name"],
                    "response": {"content": result},
                }
            })
        session.append_message({"role": "user", "parts": response_parts})
    else:
        final_text = "[agent] max steps reached without final answer"

    result = RunResult(final_text, total_in, total_out, model)
    session.append_usage(total_in, total_out, result.cost_usd)
    return result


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
    "gemini": run_gemini,
    "openai": run_openai,
}
