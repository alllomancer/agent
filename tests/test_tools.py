"""Tests for filesystem and shell tools."""
from __future__ import annotations

from pathlib import Path

import pytest

from tools import TOOLS, get_policy, get_tool


def test_registry_has_expected_builtins():
    for name in [
        "read_file", "write_file", "list_dir", "run_shell",
        "clipboard_read", "clipboard_write", "screenshot", "notify",
        "http_request", "web_search",
        "list_skills", "reload_skills",
    ]:
        assert name in TOOLS, f"missing tool: {name}"


def test_read_file_roundtrip(tmp_path: Path):
    f = tmp_path / "hello.txt"
    f.write_text("hi there")
    fn = get_tool("read_file")
    assert fn is not None
    assert fn({"path": str(f)}) == "hi there"


def test_read_file_missing(tmp_path: Path):
    result = get_tool("read_file")({"path": str(tmp_path / "nope.txt")})
    assert result.startswith("ERROR")


def test_write_file_creates_parents(tmp_path: Path):
    target = tmp_path / "a" / "b" / "c.txt"
    result = get_tool("write_file")({"path": str(target), "content": "hello"})
    assert target.read_text() == "hello"
    assert "wrote 5 chars" in result


def test_list_dir_basic(tmp_path: Path):
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "sub").mkdir()
    out = get_tool("list_dir")({"path": str(tmp_path)})
    assert "f a.txt" in out
    assert "d sub" in out


def test_list_dir_not_a_dir(tmp_path: Path):
    f = tmp_path / "x"
    f.write_text("")
    out = get_tool("list_dir")({"path": str(f)})
    assert out.startswith("ERROR")


def test_run_shell_executes_allowed_command():
    # Policy is checked at the CLI layer, so calling the fn directly just runs the command.
    out = get_tool("run_shell")({"command": "echo hello-from-test"})
    assert "exit_code: 0" in out
    assert "hello-from-test" in out


def test_run_shell_captures_nonzero_exit():
    out = get_tool("run_shell")({"command": "false"})
    assert "exit_code: 1" in out


def test_run_shell_has_policy():
    policy = get_policy("run_shell")
    assert policy is not None
    assert policy({"command": "ls"}) == "allow"


def test_notify_returns_error_on_missing_title():
    # Missing title would crash a lambda; ensure schema marks it required.
    schema = TOOLS["notify"]["input_schema"]
    assert "title" in schema["required"]


def test_unknown_tool_returns_none():
    assert get_tool("does_not_exist") is None
    assert get_policy("does_not_exist") is None
