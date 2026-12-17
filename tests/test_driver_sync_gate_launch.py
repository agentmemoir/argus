# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A tick whose start sync failed or warned stops unless the warning is no-upstream."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

DRIVER = Path(__file__).resolve().parents[1] / "src" / "argus" / "driver"

PRELUDE = """\
set -uo pipefail
export DRY_RUN=0 REPO="$ROOT" RUN_DIR="$ROOT/runs" LOG="$ROOT/driver.log"
ARGUS="$ROOT/argus"
ARGUS_CONFIG_ARGS=(--config c.jsonc)
GITSYNC_KIND_ARGS=()
SYNC_BRANCH_ARGS=()
mkdir -p "$RUN_DIR"
. "$DRIVER/lib-driver-log.sh"
. "$DRIVER/lib-driver-select-real.sh"
# The stand-in python answers the sync with FAKE_OUT and exit FAKE_RC; the
# verdict helper's own python runs for real.
fake_python() {
  if [ "$1" = "-c" ]; then "$REAL_PYTHON" "$@"; return $?; fi
  printf '%s' "$FAKE_OUT"; return "$FAKE_RC"
}
coordination_select() { printf '%s' '{"state": "selected", "notices": []}'; }
selection_value() { cat >/dev/null; printf 'selected'; }
bind_selection_kind() { :; }
notify() { :; }
sync_branch_args() { :; }
PYTHON=fake_python
_DRIVE_RC=""
_drive_real_selection
printf 'DRIVE_RC=[%s]\n' "$_DRIVE_RC"
"""


@pytest.mark.parametrize(
    "exit_code, payload, drive_rc",
    [
        pytest.param(1, "{}", "1", id="sync-exits-nonzero"),
        pytest.param(
            0,
            '{"ok": true, "repos": [{"ok": true, "action": "continued", '
            '"warning": "git fetch origin failed; the next tick retries"}]}',
            "1",
            id="fetch-failed-warning-stops",
        ),
        pytest.param(
            0,
            '{"ok": true, "repos": [{"ok": true, "action": "no-upstream", '
            '"warning": "branch has no upstream; the next tick retries"}]}',
            "",
            id="no-upstream-launches",
        ),
    ],
)
def test_a_start_sync_that_may_leave_stale_work_stops_the_tick(
    tmp_path: Path, exit_code: int, payload: str, drive_rc: str
) -> None:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "DRIVER": str(DRIVER),
        "ROOT": str(tmp_path),
        "FAKE_OUT": payload,
        "FAKE_RC": str(exit_code),
        "REAL_PYTHON": sys.executable,
    }
    done = subprocess.run(
        ["bash", "-c", PRELUDE],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert f"DRIVE_RC=[{drive_rc}]" in done.stdout, (done.stdout, done.stderr)
