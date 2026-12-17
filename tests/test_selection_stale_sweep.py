# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A stale phase claim is swept on the selection pass, not held forever.

The selector read a claimed record as live and answered WAIT_FOR_CLAIM before any
sweep ran, so a single phase past its start window kept the line waiting. These
tests use the real ReservationStore, so the sweep and the claim are the real code.
"""

import datetime as dt
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from argus import conventions
from argus.board.selftest_fixture import _git_test_repo
from argus.board.store import ReservationStore
from argus.phases.server import select_server_phase
from test_selection_blocked import phase_file

EPOCH = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
NUMBER = 100092


@pytest.fixture
def board(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[ReservationStore, Path]]:
    root = tmp_path / "project"
    (root / "phases").mkdir(parents=True)
    git = shutil.which("git")
    assert git is not None
    monkeypatch.setattr(
        conventions,
        "_settings",
        {
            "repo-root": root,
            "pipeline": None,
            "phases.directory": Path("phases"),
            "number-input": "phase_number",
            "file-input": "phase_file",
            "driver.runs": Path("runs"),
            "driver.include": ["phase-*.md"],
            "machine.id": "machine-1",
            "board.repo": tmp_path / "board-client-1",
            "board.branch": "phase-board",
            "board.remote": "origin",
            "board.file": "coordination/phases.json",
            "commands.git": git,
        },
    )
    _git_test_repo(tmp_path, "board")
    store = ReservationStore(root)
    store.migrate_board()
    yield store, root


def test_a_claim_past_its_start_window_is_swept_and_its_cooldown_starts(
    board: tuple[ReservationStore, Path],
) -> None:
    store, root = board
    phase_file(root, NUMBER)
    store.reserve_group([NUMBER], "machine-2", now=EPOCH)

    got = select_server_phase(root, "machine-1", store=store, phases=root / "phases")

    # The stale claim is expired before the selector reads it, so the answer is
    # the cooldown wait ("expired"), not the old owner's live claim ("claimed").
    assert got["state"] == "WAIT_FOR_CLAIM", got
    assert got["status"] == "expired", got
    state, _commit = store.read()
    record = state["phases"][f"{NUMBER:06d}"]
    assert record["status"] == "expired"
    assert record["cooldown_until"]


def test_a_dry_run_selection_writes_nothing(
    board: tuple[ReservationStore, Path],
) -> None:
    store, root = board
    phase_file(root, NUMBER)
    store.reserve_group([NUMBER], "machine-2", now=EPOCH)

    got = select_server_phase(
        root, "machine-1", store=store, reserve=False, phases=root / "phases"
    )

    assert got["state"] == "WAIT_FOR_CLAIM", got
    state, _commit = store.read()
    assert state["phases"][f"{NUMBER:06d}"]["status"] == "claimed"
