# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Tidy's preservation commit stages only the public checkout's own paths."""

import subprocess
from pathlib import Path

import pytest

from argus import conventions
from argus.gitsync.git import current_branch
from argus.gitsync.tidy import return_to_integration


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def _repo(path: Path, branch: str) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q", "-b", branch)
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "test")
    (path / "README.md").write_text("base\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "init")
    return path


@pytest.fixture
def checkouts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A public checkout on a phase branch, with a nested board checkout inside it."""
    public = _repo(tmp_path / "public", "main")
    _git(public, "checkout", "-q", "-b", "feat/phase-1")
    (public / "note.txt").write_text("phase work\n")
    nested = _repo(public / "private-board", "main")
    (nested / "run-state.txt").write_text("private run state\n")
    monkeypatch.setattr(
        conventions,
        "_settings",
        {"commands.git": "git", "board.repo": str(nested)},
    )
    return public, nested


def test_an_ignored_board_checkout_does_not_block_the_preservation(
    checkouts: tuple[Path, Path],
) -> None:
    public, _nested = checkouts
    (public / ".gitignore").write_text("private-board/\n")
    result = return_to_integration(public, base="main")
    assert result["ok"], result
    assert current_branch(public) == "main"
    phase_tree = _git(public, "ls-tree", "-r", "--name-only", "feat/phase-1")
    assert "note.txt" in phase_tree.splitlines(), phase_tree
    assert "private-board" not in phase_tree.splitlines(), phase_tree


def test_the_preservation_commit_leaves_the_board_checkout_out(
    checkouts: tuple[Path, Path],
) -> None:
    public, _nested = checkouts
    result = return_to_integration(public, base="main")
    assert result["ok"], result
    assert current_branch(public) == "main"
    phase_tree = _git(public, "ls-tree", "-r", "--name-only", "feat/phase-1")
    assert "private-board" not in phase_tree.splitlines(), phase_tree
    assert "note.txt" in phase_tree.splitlines(), phase_tree


def test_a_board_file_staged_before_the_preservation_stays_out_of_the_commit(
    checkouts: tuple[Path, Path],
) -> None:
    public, nested = checkouts
    blob = _git(public, "hash-object", "-w", str(nested / "run-state.txt"))
    _git(
        public,
        "update-index",
        "--add",
        "--cacheinfo",
        f"100644,{blob},private-board/run-state.txt",
    )
    result = return_to_integration(public, base="main")
    assert result["ok"], result
    phase_tree = _git(public, "ls-tree", "-r", "--name-only", "feat/phase-1")
    assert "note.txt" in phase_tree.splitlines(), phase_tree
    assert "private-board/run-state.txt" not in phase_tree.splitlines(), phase_tree
    assert "private-board/run-state.txt" not in _git(public, "ls-files").splitlines()
