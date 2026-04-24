"""Smoke tests for the git-aware skills.

These verify the skills load and, for active skills, execute end-to-end
against a throwaway git repo. LLM-dependent tests aren't included —
the informational skills only get checked for correct metadata.
"""
from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

import skills as skills_module


@pytest.fixture(autouse=True)
def use_project_skills(monkeypatch):
    """Point the loader at the real project skills dir."""
    project_skills = Path(__file__).resolve().parent.parent / "skills"
    monkeypatch.setenv("AI_AGENT_SKILLS_DIR", str(project_skills))


def test_git_skills_are_registered():
    loaded = skills_module.load_skills()
    assert "review_diff" in loaded
    assert "commit_message" in loaded
    assert "git_standup" in loaded


def test_review_diff_is_informational():
    loaded = skills_module.load_skills()
    d = loaded["review_diff"]["dir"]
    assert not (d / "run.sh").exists()
    assert not (d / "run.py").exists()


def test_git_standup_is_active_and_executable():
    loaded = skills_module.load_skills()
    run = loaded["git_standup"]["dir"] / "run.sh"
    assert run.exists()
    assert os.access(run, os.X_OK), "run.sh should be executable"


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "tester", "GIT_AUTHOR_EMAIL": "t@e.st",
           "GIT_COMMITTER_NAME": "tester", "GIT_COMMITTER_EMAIL": "t@e.st"}
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    subprocess.run(["git", "config", "user.email", "t@e.st"], cwd=repo, env=env, check=True)
    subprocess.run(["git", "config", "user.name", "tester"], cwd=repo, env=env, check=True)
    (repo / "a.txt").write_text("hello\n")
    subprocess.run(["git", "add", "."], cwd=repo, env=env, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, env=env, check=True)
    return repo


def test_git_standup_runs_against_real_repo(tmp_path: Path):
    repo = _make_repo(tmp_path)
    registry: dict = {}
    skills_module.register_skills(registry)

    result = registry["skill_git_standup"]["fn"]({"since": "1 year ago", "path": str(repo)})
    assert "exit_code: 0" in result
    assert "commits by t@e.st" in result
    assert "init" in result  # our commit message


def test_git_standup_rejects_non_repo(tmp_path: Path):
    registry: dict = {}
    skills_module.register_skills(registry)
    result = registry["skill_git_standup"]["fn"]({"since": "yesterday", "path": str(tmp_path)})
    assert "not a git repository" in result or "exit_code:" in result and "not a git" in result
