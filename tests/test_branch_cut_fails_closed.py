# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A phase branch cut that does not land is a refusal, never a continued step (issue #382).

A degraded cut reported as ok lets the driver launch the phase on the checkout's
current branch, which is the integration branch in the reproduction below.
"""

import subprocess
from pathlib import Path

from argus import conventions
from argus.gitsync.branch import ensure_phase_branch
from argus.gitsync.git import current_branch


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", "main")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "test")
    (path / "README.md").write_text("base\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "init")
    return path


def test_a_cut_with_no_base_branch_is_refused_not_continued(
    tmp_path: Path, monkeypatch: object
) -> None:
    monkeypatch.setattr(conventions, "_settings", {"commands.git": "git"})  # type: ignore[attr-defined]
    repo = _repo(tmp_path / "repo")
    result = ensure_phase_branch(repo, "feat/phase-1", base="master")
    assert result["ok"] is False, result
    assert result["action"] == "blocked", result
    assert current_branch(repo) == "main"
