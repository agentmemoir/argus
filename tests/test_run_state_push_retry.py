# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A run-state commit whose push failed is pushed by the next clean, not left local."""

import subprocess
from pathlib import Path

import pytest

from argus import conventions
from argus.gitsync import runstate
from argus.gitsync.git import git


def _repo(tmp_path: Path) -> Path:
    conventions.configure({"commands.git": "git"})

    def run(cwd: Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    remote = tmp_path / "remote.git"
    repo = tmp_path / "repo"
    run(tmp_path, "init", "-q", "--bare", str(remote))
    run(tmp_path, "init", "-q", "-b", "main", str(repo))
    run(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "init",
    )
    run(repo, "remote", "add", "origin", str(remote))
    run(repo, "push", "-q", "-u", "origin", "main")
    ledger = repo / "runs" / "phase-000001" / "ledger"
    ledger.parent.mkdir(parents=True)
    ledger.write_text("row\n", encoding="utf-8")
    return repo


def test_an_unpushed_run_state_commit_is_pushed_by_the_next_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A CI runner has no git identity, and the run-state commit needs one.
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@example.com")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@example.com")
    repo = _repo(tmp_path)
    remote = tmp_path / "remote.git"
    assert (
        git(repo, "remote", "set-url", "origin", str(tmp_path / "missing.git"))[0] == 0
    )

    first = runstate._commit_and_push_run_state(
        repo, "closing run state", pathspec="runs/phase-000001"
    )
    assert first["ok"] and first["action"] == "continued", first
    assert git(repo, "rev-parse", "HEAD")[1] != git(remote, "rev-parse", "main")[1]

    assert git(repo, "remote", "set-url", "origin", str(remote))[0] == 0
    second = runstate._commit_and_push_run_state(
        repo, "closing run state", pathspec="runs/phase-000001"
    )

    assert second["ok"] and second["action"] != "clean", second
    assert git(repo, "rev-parse", "HEAD")[1] == git(remote, "rev-parse", "main")[1]
