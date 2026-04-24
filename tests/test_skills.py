"""Tests for the dynamic skills loader."""
from __future__ import annotations

import stat
from pathlib import Path

import pytest

import skills as skills_module


@pytest.fixture
def temp_skills_dir(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AI_AGENT_SKILLS_DIR", str(tmp_path))
    return tmp_path


def _write_skill(root: Path, name: str, frontmatter: str, body: str = "instructions body") -> Path:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\n{frontmatter}\n---\n{body}\n", encoding="utf-8")
    return d


def test_loads_informational_skill(temp_skills_dir: Path):
    _write_skill(temp_skills_dir, "greet", "name: greet\ndescription: Say hello.")
    loaded = skills_module.load_skills()
    assert "greet" in loaded
    assert loaded["greet"]["description"] == "Say hello."


def test_rejects_invalid_name(temp_skills_dir: Path):
    _write_skill(temp_skills_dir, "bad name", "name: 123-bad\ndescription: x")
    loaded = skills_module.load_skills()
    assert "123-bad" not in loaded


def test_register_adds_skill_tool(temp_skills_dir: Path):
    _write_skill(temp_skills_dir, "greet", "name: greet\ndescription: Say hello.")
    registry: dict = {}
    added = skills_module.register_skills(registry)
    assert added == ["skill_greet"]
    assert "skill_greet" in registry
    # Informational skill: invoking returns the body.
    result = registry["skill_greet"]["fn"]({})
    assert "instructions body" in result


def test_register_handles_active_skill(temp_skills_dir: Path):
    d = _write_skill(temp_skills_dir, "echo_skill", "name: echo_skill\ndescription: Echoes.")
    run = d / "run.sh"
    run.write_text('#!/usr/bin/env bash\nread input\necho "GOT:$input"\n')
    run.chmod(run.stat().st_mode | stat.S_IXUSR)

    registry: dict = {}
    skills_module.register_skills(registry)
    result = registry["skill_echo_skill"]["fn"]({"foo": "bar"})
    assert "exit_code: 0" in result
    assert '"foo"' in result and '"bar"' in result


def test_reload_clears_removed_skills(temp_skills_dir: Path):
    _write_skill(temp_skills_dir, "temp", "name: temp\ndescription: x")
    registry: dict = {}
    skills_module.register_skills(registry)
    assert "skill_temp" in registry

    # Remove the skill file and reload.
    (temp_skills_dir / "temp" / "SKILL.md").unlink()
    skills_module.register_skills(registry)
    assert "skill_temp" not in registry


def test_arg_names_become_schema_properties(temp_skills_dir: Path):
    _write_skill(temp_skills_dir, "with_args", "name: with_args\ndescription: x\nargs: foo, bar")
    registry: dict = {}
    skills_module.register_skills(registry)
    schema = registry["skill_with_args"]["input_schema"]
    assert set(schema["properties"].keys()) == {"foo", "bar"}
