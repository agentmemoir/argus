# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The portable driver lock is taken from a tick that was killed outright."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DRIVE_LIB = ROOT / "src/argus/driver/lib-driver-drive.sh"

# The drive library is sourced and the lock helper is called directly. The script
# prints the pid of the process that took the lock, so a test can compare it.
SCRIPT = r"""
set -u
source "$1"
if portable_lock_take "$LOCK_FILE"; then echo "result: taken"; else echo "result: held"; fi
echo "self: $BASHPID"
"""


def _dead_pid() -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (None, "taken"),
        ("garbage\n", "taken"),
        ("LIVE", "held"),
        ("DEAD", "taken"),
    ],
)
def test_portable_lock_is_held_only_by_a_live_tick(
    tmp_path: Path, content: str | None, expected: str
) -> None:
    lock = tmp_path / "driver.lock.pid"
    if content == "LIVE":
        content = f"{os.getpid()}\n"
    elif content == "DEAD":
        content = f"{_dead_pid()}\n"
    if content is not None:
        lock.write_text(content, encoding="utf-8")
    done = subprocess.run(
        ["bash", "-c", SCRIPT, "bash", str(DRIVE_LIB)],
        env={**os.environ, "LOCK_FILE": str(lock)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"result: {expected}" in done.stdout, done.stdout
    self_pid = done.stdout.split("self: ")[1].split()[0]
    if expected == "taken":
        assert lock.read_text(encoding="utf-8").strip() == self_pid
    else:
        assert lock.read_text(encoding="utf-8").strip() == str(os.getpid())
