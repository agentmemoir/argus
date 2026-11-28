#!/usr/bin/env python3
# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Run debris: old console captures and old stage temp entries.

Glide writes a `<step>-task-r<N>.tui.log` console capture into every run folder.
The run's stages write into the stage temp folder under the driver state folder.
Neither is read after the run ends, and both grow without bound. The driver runs
this file once per tick, as `reclaim.py --runs <dir> --stage-tmp <dir> --days N`,
and it prints one line that says what it freed and what it kept.

It removes only these two kinds of entry, and only when they are older than
`--days`:

- a `*.tui.log` file directly inside a run folder whose `run.json` says
  `completed` or `failed`, and
- an entry directly inside the stage temp folder.

It never follows a symlink and never leaves the two folders it was given: every
path comes from listing one of them, and a folder on another device is left
alone. A run folder named by `--keep-run`, a run folder when `--hold-runs` is
set, a folder whose name starts with a dot, and an archive (`<name>.prev-<N>`)
are never touched. The stage temp folder itself is never removed.

`--days` must be an integer of 1 or more. A missing, non-integer, or smaller
value removes nothing and prints one line that says why.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import cast

CAPTURE_SUFFIX = ".tui.log"
FINISHED_STATES = frozenset({"completed", "failed"})
_DAY_SECONDS = 86400
BAD_DAYS_LINE = (
    "reclaim: nothing removed; keep-logs-days must be an integer of 1 or more"
)


@dataclass
class Tally:
    """What one pass freed and what it kept."""

    freed: int = 0
    removed: int = 0
    skipped: int = 0
    failed: int = 0

    def line(self) -> str:
        """Return the one log line for the tick."""
        return (
            f"reclaim: freed {self.freed} bytes in {self.removed} entries; "
            f"skipped {self.skipped}; failed {self.failed}"
        )


def _run_state(run: Path) -> str:
    """Return the run's recorded state, or an empty string when unreadable."""
    try:
        data = json.loads((run / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    state = cast("dict[str, object]", data).get("state")
    return state if isinstance(state, str) else ""


def _old_captures(run: Path, cutoff: float) -> list[os.DirEntry[str]]:
    """List the regular capture files in a run folder older than the cutoff."""
    with os.scandir(run) as entries:
        return [
            entry
            for entry in entries
            if entry.name.endswith(CAPTURE_SUFFIX)
            and entry.is_file(follow_symlinks=False)
            and entry.stat(follow_symlinks=False).st_mtime < cutoff
        ]


def _reclaim_captures(
    runs: Path, cutoff: float, keep: set[Path], hold_all: bool, tally: Tally
) -> None:
    """Remove old captures from the runs that have finished."""
    with os.scandir(runs) as listing:
        folders = sorted(
            (e for e in listing if e.is_dir(follow_symlinks=False)),
            key=lambda e: e.name,
        )
    for folder in folders:
        if folder.name.startswith(".") or ".prev-" in folder.name:
            continue
        run = Path(folder.path)
        try:
            old = _old_captures(run, cutoff)
            if not old:
                continue
            held = hold_all or run.resolve() in keep
            if held or _run_state(run) not in FINISHED_STATES:
                tally.skipped += len(old)
                continue
            for entry in old:
                _unlink(entry, tally)
        except OSError:
            tally.failed += 1


def _unlink(entry: os.DirEntry[str], tally: Tally) -> None:
    """Remove one file and count it."""
    try:
        size = entry.stat(follow_symlinks=False).st_size
        Path(entry.path).unlink()
    except OSError:
        tally.failed += 1
        return
    tally.freed += size
    tally.removed += 1


def _remove_tree(path: str, device: int) -> int:
    """Remove a folder tree and return the bytes freed.

    Each folder is made owner-readable and writable first, because a stage can
    leave folders at mode 000 or 500. Symlinks are removed as links.

    Raises:
        OSError: A folder is on another device, or a removal is refused.
    """
    folder = Path(path)
    if folder.lstat().st_dev != device:
        raise OSError(f"{path} is on another device")
    folder.chmod(0o700)
    freed = 0
    with os.scandir(path) as listing:
        entries = list(listing)
    for entry in entries:
        if entry.is_dir(follow_symlinks=False):
            freed += _remove_tree(entry.path, device)
        else:
            freed += entry.stat(follow_symlinks=False).st_size
            Path(entry.path).unlink()
    folder.rmdir()
    return freed


def _reclaim_stage_tmp(stage_tmp: Path, cutoff: float, tally: Tally) -> None:
    """Remove the old top-level entries of the stage temp folder."""
    try:
        root = stage_tmp.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(root.st_mode):
        tally.skipped += 1
        return
    with os.scandir(stage_tmp) as listing:
        entries = list(listing)
    for entry in entries:
        try:
            info = entry.stat(follow_symlinks=False)
            if info.st_mtime >= cutoff:
                continue
            if entry.is_dir(follow_symlinks=False):
                size = _remove_tree(entry.path, root.st_dev)
            else:
                size = info.st_size
                Path(entry.path).unlink()
        except (OSError, RecursionError):
            tally.failed += 1
            continue
        tally.freed += size
        tally.removed += 1


def reclaim(
    runs: Path,
    stage_tmp: Path,
    days: int,
    *,
    keep: tuple[Path, ...] = (),
    hold_runs: bool = False,
) -> Tally:
    """Remove the debris older than `days` days and return the tally."""
    cutoff = time.time() - days * _DAY_SECONDS
    tally = Tally()
    kept = {path.resolve() for path in keep}
    try:
        _reclaim_captures(runs, cutoff, kept, hold_runs, tally)
    except OSError:
        tally.failed += 1
    try:
        _reclaim_stage_tmp(stage_tmp, cutoff, tally)
    except OSError:
        tally.failed += 1
    return tally


def _days(text: str) -> int | None:
    """Parse `--days`; return None unless it is an integer of 1 or more."""
    try:
        days = int(text)
    except ValueError:
        return None
    return days if days >= 1 else None


def _folder(text: str) -> Path:
    """Parse a folder argument; an empty one would mean the current folder."""
    if not text:
        raise argparse.ArgumentTypeError("the folder is empty")
    return Path(text)


def main(argv: list[str]) -> int:
    """Run one pass and print its line."""
    parser = argparse.ArgumentParser(description="Reclaim old run debris.")
    parser.add_argument("--runs", type=_folder, required=True)
    parser.add_argument("--stage-tmp", type=_folder, required=True)
    parser.add_argument("--days", default="")
    parser.add_argument("--keep-run", type=_folder, action="append", default=[])
    parser.add_argument("--hold-runs", action="store_true")
    args = parser.parse_args(argv)
    days = _days(args.days)
    if days is None:
        print(BAD_DAYS_LINE)
        return 0
    tally = reclaim(
        args.runs,
        args.stage_tmp,
        days,
        keep=tuple(args.keep_run),
        hold_runs=args.hold_runs,
    )
    print(tally.line())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
