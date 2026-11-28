# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Run debris: what the reclaim removes and what it must keep."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from argus.reclaim import Tally, reclaim

SCRIPT = Path(__file__).resolve().parents[1] / "src/argus/reclaim.py"
DAY = 86400
OLD = time.time() - 10 * DAY
NEW = time.time() - DAY


def _file(path: Path, size: int, mtime: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (mtime, mtime))
    return path


def _run(runs: Path, name: str, state: str | None) -> Path:
    folder = runs / name
    folder.mkdir(parents=True)
    if state is not None:
        (folder / "run.json").write_text(json.dumps({"state": state}))
    return folder


def _reclaim(
    tmp_path: Path, keep: tuple[Path, ...] = (), hold_runs: bool = False
) -> Tally:
    return reclaim(
        tmp_path / "runs",
        tmp_path / "runs/.drv/stage-tmp",
        7,
        keep=keep,
        hold_runs=hold_runs,
    )


def test_an_old_capture_of_a_finished_run_is_removed(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    done = _run(runs, "issue-000001", "completed")
    lost = _run(runs, "issue-000002", "failed")
    old = _file(done / "a-task-r1.tui.log", 100, OLD)
    _file(lost / "b-task-r1.tui.log", 50, OLD)
    keep_log = _file(done / "a-task-r1.log", 10, OLD)

    tally = _reclaim(tmp_path)

    assert (tally.freed, tally.removed, tally.skipped) == (150, 2, 0)
    assert not old.exists()
    assert keep_log.exists()
    assert (done / "run.json").exists()


def test_what_a_run_may_still_need_is_kept(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    recent = _file(_run(runs, "issue-1", "completed") / "a.tui.log", 5, NEW)
    live = _file(_run(runs, "issue-2", "running") / "a.tui.log", 5, OLD)
    blocked = _file(_run(runs, "issue-3", "blocked") / "a.tui.log", 5, OLD)
    unmarked = _file(_run(runs, "issue-4", None) / "a.tui.log", 5, OLD)
    held = _file(_run(runs, "issue-5", "completed") / "a.tui.log", 5, OLD)
    archive = _file(_run(runs, "issue-6.prev-17", "completed") / "a.tui.log", 5, OLD)
    hidden = _file(_run(runs, ".drv", "completed") / "a.tui.log", 5, OLD)

    tally = _reclaim(tmp_path, keep=(runs / "issue-5",))

    assert (tally.freed, tally.removed, tally.skipped) == (0, 0, 4)
    for path in (recent, live, blocked, unmarked, held, archive, hidden):
        assert path.exists()


def test_every_run_is_kept_when_the_claimed_run_is_unknown(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    capture = _file(_run(runs, "issue-1", "completed") / "a.tui.log", 5, OLD)

    tally = _reclaim(tmp_path, hold_runs=True)

    assert capture.exists()
    assert (tally.removed, tally.skipped) == (0, 1)


def test_a_symlinked_capture_is_not_followed(tmp_path: Path) -> None:
    outside = _file(tmp_path / "outside.tui.log", 5, OLD)
    run = _run(tmp_path / "runs", "issue-1", "completed")
    link = run / "a.tui.log"
    link.symlink_to(outside)

    tally = _reclaim(tmp_path)

    assert outside.exists()
    assert link.is_symlink()
    assert tally.removed == 0


def test_old_stage_temp_entries_go_and_the_folder_stays(tmp_path: Path) -> None:
    stage = tmp_path / "runs/.drv/stage-tmp"
    _file(stage / "old-file", 7, OLD)
    old_dir = stage / "tmp.old"
    _file(old_dir / "sub/deep", 11, OLD)
    os.utime(old_dir, (OLD, OLD))
    locked = stage / "tmp.locked"
    _file(locked / "root/nested/f", 13, OLD)
    (locked / "root/nested").chmod(0o000)
    (locked / "root").chmod(0o400)
    os.utime(locked, (OLD, OLD))
    fresh = _file(stage / "fresh/f", 3, NEW)

    tally = _reclaim(tmp_path)

    assert stage.is_dir()
    assert sorted(p.name for p in stage.iterdir()) == ["fresh"]
    assert fresh.exists()
    assert (tally.freed, tally.removed, tally.failed) == (31, 3, 0)


def test_a_stage_temp_symlink_is_unlinked_not_followed(tmp_path: Path) -> None:
    stage = tmp_path / "runs/.drv/stage-tmp"
    target = _file(tmp_path / "elsewhere/keep", 5, OLD)
    stage.mkdir(parents=True)
    link = stage / "link"
    link.symlink_to(target.parent)
    os.utime(link, (OLD, OLD), follow_symlinks=False)

    _reclaim(tmp_path)

    assert not link.is_symlink()
    assert target.exists()


def test_a_stage_temp_folder_that_is_a_symlink_is_left_alone(tmp_path: Path) -> None:
    target = _file(tmp_path / "elsewhere/old", 5, OLD)
    (tmp_path / "runs/.drv").mkdir(parents=True)
    (tmp_path / "runs/.drv/stage-tmp").symlink_to(target.parent)

    tally = _reclaim(tmp_path)

    assert target.exists()
    assert tally.skipped == 1


def test_a_second_pass_frees_nothing(tmp_path: Path) -> None:
    _file(_run(tmp_path / "runs", "issue-1", "completed") / "a.tui.log", 9, OLD)
    _file(tmp_path / "runs/.drv/stage-tmp/old", 9, OLD)
    _reclaim(tmp_path)

    again = _reclaim(tmp_path)

    assert again.line() == "reclaim: freed 0 bytes in 0 entries; skipped 0; failed 0"


def test_the_script_prints_one_line_with_freed_and_skipped(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _file(_run(runs, "issue-1", "completed") / "a.tui.log", 9, OLD)
    _file(_run(runs, "issue-2", "running") / "a.tui.log", 9, OLD)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--runs",
            str(runs),
            "--stage-tmp",
            str(runs / ".drv/stage-tmp"),
            "--days",
            "7",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert result.stdout == "reclaim: freed 9 bytes in 1 entries; skipped 1; failed 0\n"


@pytest.mark.parametrize("days", ["0", "-3", "", "abc", "1.5"])
def test_a_days_value_below_one_removes_nothing(tmp_path: Path, days: str) -> None:
    runs = tmp_path / "runs"
    capture = _file(_run(runs, "issue-1", "completed") / "a.tui.log", 9, OLD)
    stale = _file(runs / ".drv/stage-tmp/old", 9, OLD)
    fresh = _file(runs / ".drv/stage-tmp/new", 9, NEW)
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--runs",
            str(runs),
            "--stage-tmp",
            str(runs / ".drv/stage-tmp"),
            "--days",
            days,
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert result.stdout == (
        "reclaim: nothing removed; keep-logs-days must be an integer of 1 or more\n"
    )
    assert capture.exists()
    assert stale.exists()
    assert fresh.exists()


def test_an_empty_folder_argument_is_refused() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--runs", "", "--stage-tmp", "x", "--days", "7"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 2
