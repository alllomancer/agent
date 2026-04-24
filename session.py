"""Persistent session storage.

Each session is a JSONL file at `~/.ai-agent/sessions/<id>.jsonl`.
Line 0 is a meta record:
    {"type": "meta", "id": ..., "provider": ..., "created": ...}
Subsequent lines are message records (provider-native message dicts):
    {"type": "message", "role": "user"|"assistant"|"tool", "content": ...}
And usage records after each turn:
    {"type": "usage", "input_tokens": N, "output_tokens": M, "cost_usd": X}

Messages stored here are already normalized to the provider's schema, so
resuming a session requires using the same provider it was created with.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


SESSIONS_DIR = Path(
    os.getenv("AI_AGENT_SESSIONS_DIR") or (Path.home() / ".ai-agent" / "sessions")
).expanduser()


def _ensure_dir() -> None:
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class Session:
    id: str
    provider: str
    created: float
    messages: list[dict] = field(default_factory=list)
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cost_usd: float = 0.0

    @property
    def path(self) -> Path:
        return SESSIONS_DIR / f"{self.id}.jsonl"

    def append_message(self, message: dict) -> None:
        self.messages.append(message)
        self._write_record({"type": "message", "data": message})

    def append_usage(self, input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_cost_usd += cost_usd
        self._write_record({
            "type": "usage",
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": cost_usd,
            "time": time.time(),
        })

    def _write_record(self, record: dict) -> None:
        _ensure_dir()
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def new_session(provider: str) -> Session:
    sid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    s = Session(id=sid, provider=provider, created=time.time())
    _ensure_dir()
    s._write_record({
        "type": "meta",
        "id": s.id,
        "provider": provider,
        "created": s.created,
    })
    return s


def load_session(session_id: str) -> Session:
    path = SESSIONS_DIR / f"{session_id}.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"session not found: {session_id}")
    meta: dict[str, Any] = {}
    messages: list[dict] = []
    tot_in = tot_out = 0
    tot_cost = 0.0
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("type") == "meta":
                meta = rec
            elif rec.get("type") == "message":
                messages.append(rec["data"])
            elif rec.get("type") == "usage":
                tot_in += rec.get("input_tokens", 0)
                tot_out += rec.get("output_tokens", 0)
                tot_cost += rec.get("cost_usd", 0.0)
    return Session(
        id=meta.get("id", session_id),
        provider=meta.get("provider", "unknown"),
        created=meta.get("created", 0.0),
        messages=messages,
        total_input_tokens=tot_in,
        total_output_tokens=tot_out,
        total_cost_usd=tot_cost,
    )


def list_sessions(limit: int = 20) -> list[Session]:
    if not SESSIONS_DIR.is_dir():
        return []
    files = sorted(SESSIONS_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: list[Session] = []
    for p in files[:limit]:
        try:
            out.append(load_session(p.stem))
        except Exception:
            continue
    return out


def latest_session(provider: str | None = None) -> Session | None:
    for s in list_sessions(limit=50):
        if provider is None or s.provider == provider:
            return s
    return None


# ---------- Pricing (per 1M tokens, USD) ----------
# These are rough defaults; override via env vars if needed.
_PRICING = {
    "gemini-2.5-pro":      (1.25, 10.00),
    "gemini-2.5-flash":    (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.0-flash":    (0.10, 0.40),
    "gemini-1.5-pro":      (1.25, 5.00),
    "gemini-1.5-flash":    (0.075, 0.30),
    "gpt-4o":              (2.50, 10.00),
    "gpt-4o-mini":         (0.15, 0.60),
    "gpt-4-turbo":         (10.00, 30.00),
    "o1":                  (15.00, 60.00),
    "o1-mini":             (3.00, 12.00),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    # exact match first, then prefix
    in_price, out_price = _PRICING.get(model, (None, None))
    if in_price is None:
        for key, prices in _PRICING.items():
            if model.startswith(key):
                in_price, out_price = prices
                break
    if in_price is None:
        return 0.0
    return (input_tokens * in_price + output_tokens * out_price) / 1_000_000
