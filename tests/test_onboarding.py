"""Tests for the first-run onboarding / key validation flow."""
from __future__ import annotations

from pathlib import Path

import pytest

import onboarding


# ---------- Structural validators ----------

def test_anthropic_rejects_wrong_prefix():
    ok, msg = onboarding.validate_anthropic_key("sk-wrong-prefix")
    assert ok is False
    assert "sk-ant-" in msg


def test_anthropic_rejects_empty():
    ok, _ = onboarding.validate_anthropic_key("")
    assert ok is False


def test_openai_rejects_wrong_prefix():
    ok, msg = onboarding.validate_openai_key("wrong-123")
    assert ok is False
    assert "sk-" in msg


def test_openai_rejects_empty():
    ok, _ = onboarding.validate_openai_key("")
    assert ok is False


# ---------- _write_env_var updates .env correctly ----------

@pytest.fixture
def temp_env(tmp_path: Path, monkeypatch):
    env = tmp_path / ".env"
    example = tmp_path / ".env.example"
    example.write_text("ANTHROPIC_API_KEY=\nOPENAI_API_KEY=\n", encoding="utf-8")
    monkeypatch.setattr(onboarding, "ENV_PATH", env)
    monkeypatch.setattr(onboarding, "ENV_EXAMPLE_PATH", example)
    return env


def test_write_env_var_creates_from_example(temp_env: Path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    onboarding._write_env_var("ANTHROPIC_API_KEY", "sk-ant-test123")
    content = temp_env.read_text(encoding="utf-8")
    assert "ANTHROPIC_API_KEY=sk-ant-test123" in content
    import os
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-test123"


def test_write_env_var_replaces_existing_value(temp_env: Path):
    temp_env.write_text("ANTHROPIC_API_KEY=old\nOTHER=x\n", encoding="utf-8")
    onboarding._write_env_var("ANTHROPIC_API_KEY", "new")
    content = temp_env.read_text(encoding="utf-8")
    assert "ANTHROPIC_API_KEY=new" in content
    assert "ANTHROPIC_API_KEY=old" not in content
    assert "OTHER=x" in content


def test_write_env_var_appends_when_absent(temp_env: Path):
    temp_env.write_text("OTHER=x\n", encoding="utf-8")
    onboarding._write_env_var("OPENAI_API_KEY", "sk-new")
    content = temp_env.read_text(encoding="utf-8")
    assert "OTHER=x" in content
    assert "OPENAI_API_KEY=sk-new" in content


# ---------- ensure_configured ----------

def test_skip_setup_env_var_bypasses(monkeypatch):
    monkeypatch.setenv("AI_AGENT_SKIP_SETUP", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-whatever")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    usable = onboarding.ensure_configured(interactive=False)
    assert usable == {"claude"}


def test_non_interactive_with_no_keys_exits(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AI_AGENT_SKIP_SETUP", raising=False)
    with pytest.raises(SystemExit):
        onboarding.ensure_configured(interactive=False)


def test_valid_key_is_accepted(monkeypatch):
    """When a validator returns (True, ...), the provider is marked usable."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AI_AGENT_SKIP_SETUP", raising=False)
    monkeypatch.setitem(
        onboarding.VALIDATORS, "claude",
        ("ANTHROPIC_API_KEY", lambda _k: (True, "stubbed"),
         "Anthropic", "https://example"),
    )
    usable = onboarding.ensure_configured(interactive=False)
    assert usable == {"claude"}


def test_invalid_key_is_rejected_then_exits(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AI_AGENT_SKIP_SETUP", raising=False)
    monkeypatch.setitem(
        onboarding.VALIDATORS, "claude",
        ("ANTHROPIC_API_KEY", lambda _k: (False, "nope"),
         "Anthropic", "https://example"),
    )
    with pytest.raises(SystemExit):
        onboarding.ensure_configured(interactive=False)
