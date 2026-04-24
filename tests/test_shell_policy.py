"""Tests for the run_shell allow/deny/ask policy."""
from __future__ import annotations

import pytest

from tools import _shell_policy


@pytest.mark.parametrize("command", [
    "ls -la",
    "git status",
    "grep -r foo .",
    "cat README.md | head -5",
    "git log --oneline && git status",
])
def test_allowlisted_commands(command):
    assert _shell_policy({"command": command}) == "allow"


@pytest.mark.parametrize("command", [
    "rm -rf /",
    "sudo apt install evil",
    "chmod 777 ~/.ssh",
    "ls -la && rm file.txt",           # pipeline: second head is denied
    "git status; sudo reboot",
])
def test_denylisted_commands(command):
    assert _shell_policy({"command": command}) == "deny"


@pytest.mark.parametrize("command", [
    "my_custom_script.sh",
    "weird_binary --flag",
    "ls | my_pipe_tool",               # unknown head in pipeline
])
def test_unknown_commands_ask(command):
    assert _shell_policy({"command": command}) == "ask"


def test_empty_or_malformed_command_is_ask():
    assert _shell_policy({"command": ""}) == "ask"
    assert _shell_policy({"command": "'unterminated"}) == "ask"


def test_env_override_allowlist(monkeypatch):
    monkeypatch.setenv("SHELL_ALLOWLIST", "only_this_cmd")
    monkeypatch.setenv("SHELL_DENYLIST", "")
    assert _shell_policy({"command": "only_this_cmd arg"}) == "allow"
    assert _shell_policy({"command": "ls"}) == "ask"


def test_env_override_denylist(monkeypatch):
    monkeypatch.setenv("SHELL_DENYLIST", "ls")
    assert _shell_policy({"command": "ls"}) == "deny"
