# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A phase branch whose first push failed is published by a later tick, not run local-only."""

import subprocess
from pathlib import Path

import pytest

from argus import conventions
from argus.gitsync.branch import ensure_phase_branch
from argus.gitsync.git import resolve_upstream


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture(autouse=True)
def git_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(conventions, "_settings", {"commands.git": "git"})  # type: ignore[attr-defined]


def _repo_with_remote(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "test")
    (repo / "README.md").write_text("base\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "-u", "origin", "main")
    return repo, remote


def test_a_new_branch_whose_first_push_failed_is_published_by_the_next_tick(
    tmp_path: Path,
) -> None:
    repo, remote = _repo_with_remote(tmp_path)
    _git(repo, "remote", "set-url", "origin", str(tmp_path / "missing.git"))
    first = ensure_phase_branch(repo, "feat/phase-1", base="main")
    assert first["ok"] is False, first
    _git(repo, "remote", "set-url", "origin", str(remote))
    second = ensure_phase_branch(repo, "feat/phase-1", base="main")
    assert second["ok"] is True, second
    _, _, _, why = resolve_upstream(repo)
    assert why is None, why
    _git(remote, "rev-parse", "--verify", "refs/heads/feat/phase-1")


def test_a_reused_phase_branch_without_an_upstream_is_published(
    tmp_path: Path,
) -> None:
    repo, remote = _repo_with_remote(tmp_path)
    _git(repo, "branch", "feat/phase-2", "main")
    result = ensure_phase_branch(repo, "feat/phase-2", base="main")
    assert result["ok"] is True, result
    assert result["action"] == "reused-phase-branch", result
    _, _, _, why = resolve_upstream(repo)
    assert why is None, why
    _git(remote, "rev-parse", "--verify", "refs/heads/feat/phase-2")
