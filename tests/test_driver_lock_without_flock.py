# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Without flock, the driver lock is the portable lock a tick takes.

A tick takes the portable lock `driver.lock.pid` when `flock` is absent. The
commands that take the driver lock (`abandon`, `--resume`, `stop`,
`release`) must take the same file, or they can run beside a live tick.
The test hides `flock` from the shell and then asks for the lock.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DRIVE_LIB = ROOT / "src/argus/driver/lib-driver-drive.sh"

SCRIPT = r"""
set -u
source "$1"
RUN_DIR="$2"
log() { printf '%s\n' "$*" >&2; }
command() {
  if [ "$1" = -v ] && [ "$2" = flock ]; then return 1; fi
  builtin command "$@"
}
echo "self=$BASHPID"
rc=0; driver_lock_take || rc=$?
echo "take=$rc"
"""


def _dead_pid() -> int:
    proc = subprocess.Popen(["true"])
    proc.wait()
    return proc.pid


@pytest.mark.parametrize(
    ("holder", "expected"),
    [
        ("LIVE", "1"),
        ("DEAD", "0"),
        (None, "0"),
    ],
)
def test_driver_lock_take_refuses_a_live_tick_without_flock(
    tmp_path: Path, holder: str | None, expected: str
) -> None:
    lock = tmp_path / "driver.lock.pid"
    if holder == "LIVE":
        lock.write_text(f"{os.getpid()}\n", encoding="utf-8")
    elif holder == "DEAD":
        lock.write_text(f"{_dead_pid()}\n", encoding="utf-8")
    done = subprocess.run(
        ["bash", "-c", SCRIPT, "bash", str(DRIVE_LIB), str(tmp_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"take={expected}" in done.stdout, done.stdout + done.stderr
    self_pid = done.stdout.split("self=")[1].split()[0]
    if expected == "0":
        assert lock.read_text(encoding="utf-8").strip() == self_pid
    else:
        assert lock.read_text(encoding="utf-8").strip() == str(os.getpid())
