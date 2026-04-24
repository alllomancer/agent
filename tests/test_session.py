"""Tests for session persistence."""
from __future__ import annotations

from pathlib import Path

import pytest

import session as session_module


@pytest.fixture
def temp_sessions(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(session_module, "SESSIONS_DIR", tmp_path)
    return tmp_path


def test_new_and_load_roundtrip(temp_sessions: Path):
    s = session_module.new_session("gemini")
    s.append_message({"role": "user", "content": "hi"})
    s.append_message({"role": "assistant", "content": "hello!"})
    s.append_usage(100, 50, 0.01)

    reloaded = session_module.load_session(s.id)
    assert reloaded.provider == "gemini"
    assert len(reloaded.messages) == 2
    assert reloaded.messages[0]["content"] == "hi"
    assert reloaded.total_input_tokens == 100
    assert reloaded.total_output_tokens == 50
    assert reloaded.total_cost_usd == pytest.approx(0.01)


def test_load_missing_raises(temp_sessions: Path):
    with pytest.raises(FileNotFoundError):
        session_module.load_session("does-not-exist")


def test_list_sessions_orders_by_mtime(temp_sessions: Path):
    s1 = session_module.new_session("gemini")
    s2 = session_module.new_session("openai")
    listed = session_module.list_sessions()
    ids = [s.id for s in listed]
    # s2 was created after s1, so it should come first.
    assert ids.index(s2.id) < ids.index(s1.id)


def test_latest_session_filters_provider(temp_sessions: Path):
    session_module.new_session("gemini")
    s2 = session_module.new_session("openai")
    session_module.new_session("gemini")
    latest_openai = session_module.latest_session(provider="openai")
    assert latest_openai is not None
    assert latest_openai.id == s2.id


def test_estimate_cost_known_model():
    cost = session_module.estimate_cost("gpt-4o-mini", 1_000_000, 1_000_000)
    # $0.15 in + $0.60 out per 1M
    assert cost == pytest.approx(0.75)


def test_estimate_cost_unknown_model_returns_zero():
    assert session_module.estimate_cost("fake-model-9000", 100, 100) == 0.0


def test_estimate_cost_prefix_match():
    cost = session_module.estimate_cost("gemini-2.5-flash-preview-0825", 1_000_000, 0)
    # gemini-2.5-flash pricing: $0.30/M input
    assert cost == pytest.approx(0.30)
