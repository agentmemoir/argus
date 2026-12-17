# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A tick whose start sync failed or warned must not cut a branch or launch."""

import json
import os
import subprocess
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
coordination_select() { printf '%s' '{"state": "selected", "notices": []}'; }
selection_value() { cat >/dev/null; printf 'selected'; }
bind_selection_kind() { :; }
notify() { :; }
sync_branch_args() { :; }
PYTHON="$ROOT/fake-python"
_DRIVE_RC=""
_drive_real_selection
printf 'DRIVE_RC=[%s]\n' "$_DRIVE_RC"
"""


@pytest.mark.parametrize(
    "exit_code, payload",
    [
        (1, "{}"),
        (0, json.dumps({"ok": True, "action": "continued", "warning": "fetch failed"})),
    ],
    ids=["sync-exits-nonzero", "sync-degraded-with-warning"],
)
def test_a_failed_start_sync_stops_the_tick_before_any_launch(
    tmp_path: Path, exit_code: int, payload: str
) -> None:
    fake = tmp_path / "fake-python"
    fake.write_text(
        "#!/bin/sh\nprintf '%s' '" + payload + "'\nexit " + str(exit_code) + "\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "DRIVER": str(DRIVER),
        "ROOT": str(tmp_path),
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
    assert "DRIVE_RC=[1]" in done.stdout, (done.stdout, done.stderr)
