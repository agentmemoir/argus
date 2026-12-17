# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The separation proof refuses a public checkout that shares a destination with
a private one, and allows the two private checkouts to share one."""

import subprocess
from pathlib import Path

import pytest

from argus import conventions
from argus.board.core import CoordinationUnavailable
from argus.board.git import assert_public_separate


def _repo(path: Path, remote: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(
        ["git", "-C", str(path), "remote", "add", "origin", str(remote)], check=True
    )
    return path


def _configured() -> dict[str, object]:
    return conventions.configure({"commands.git": "git"})


def test_public_differs_from_two_distinct_privates(tmp_path: Path) -> None:
    previous = _configured()
    try:
        public = _repo(tmp_path / "public", tmp_path / "remotes" / "public.git")
        board = _repo(tmp_path / "board", tmp_path / "remotes" / "board.git")
        phases = _repo(tmp_path / "phases", tmp_path / "remotes" / "phases.git")
        assert_public_separate(public, {"board": board, "phases": phases})
    finally:
        conventions.configure(previous)


def test_public_sharing_the_phases_destination_is_refused(tmp_path: Path) -> None:
    previous = _configured()
    try:
        shared = tmp_path / "remotes" / "shared.git"
        public = _repo(tmp_path / "public", shared)
        board = _repo(tmp_path / "board", tmp_path / "remotes" / "board.git")
        phases = _repo(tmp_path / "phases", shared)
        with pytest.raises(CoordinationUnavailable):
            assert_public_separate(public, {"board": board, "phases": phases})
    finally:
        conventions.configure(previous)


def test_public_sharing_the_board_destination_is_refused(tmp_path: Path) -> None:
    previous = _configured()
    try:
        shared = tmp_path / "remotes" / "shared.git"
        public = _repo(tmp_path / "public", shared)
        board = _repo(tmp_path / "board", shared)
        phases = _repo(tmp_path / "phases", tmp_path / "remotes" / "phases.git")
        with pytest.raises(CoordinationUnavailable):
            assert_public_separate(public, {"board": board, "phases": phases})
    finally:
        conventions.configure(previous)


def test_board_and_phases_may_share_a_destination(tmp_path: Path) -> None:
    previous = _configured()
    try:
        shared = tmp_path / "remotes" / "shared.git"
        public = _repo(tmp_path / "public", tmp_path / "remotes" / "public.git")
        board = _repo(tmp_path / "board", shared)
        phases = _repo(tmp_path / "phases", shared)
        assert_public_separate(public, {"board": board, "phases": phases})
    finally:
        conventions.configure(previous)


def test_missing_remote_destinations_fail_closed(tmp_path: Path) -> None:
    previous = _configured()
    try:
        public = _repo(tmp_path / "public", tmp_path / "remotes" / "public.git")
        bare = tmp_path / "board"
        bare.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(bare)], check=True)
        with pytest.raises(CoordinationUnavailable):
            assert_public_separate(public, {"board": bare})
    finally:
        conventions.configure(previous)


def _remote_repo(path: Path, url: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "remote", "add", "origin", url], check=True)
    return path


@pytest.mark.parametrize(
    ("public_url", "board_url"),
    [
        ("https://github.com/acme/app.git", "git@github.com:acme/app.git"),
        ("https://github.com/acme/app", "https://github.com/acme/app.git"),
        ("https://GitHub.com/Acme/App", "ssh://git@github.com/acme/app"),
    ],
)
def test_one_repository_in_two_notations_is_refused(
    tmp_path: Path, public_url: str, board_url: str
) -> None:
    previous = _configured()
    try:
        public = _remote_repo(tmp_path / "public", public_url)
        board = _remote_repo(tmp_path / "board", board_url)
        with pytest.raises(CoordinationUnavailable):
            assert_public_separate(public, {"board": board})
    finally:
        conventions.configure(previous)


def test_different_repositories_in_two_notations_stay_separate(tmp_path: Path) -> None:
    previous = _configured()
    try:
        public = _remote_repo(tmp_path / "public", "https://github.com/acme/app.git")
        board = _remote_repo(tmp_path / "board", "git@github.com:acme/other.git")
        assert_public_separate(public, {"board": board})
    finally:
        conventions.configure(previous)
