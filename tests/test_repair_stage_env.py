# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A repair round's Glide run takes its temporary folder from the run state."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPAIR_LIB = ROOT / "src/argus/driver/lib-driver-repair.sh"

# The repair library is sourced, its git, base-sync, and worktree steps are stubs,
# and the glide command is a shell function, so the test runs no temporary program.
SCRIPT = r"""
set -u
source "$1"
repair_worktree() { printf '%s\n' "$STAGE_ROOT/wt"; }
base_sync_repair() { BASE_SYNC_STATE=clean BASE_SYNC_NOTE=""; }
terminal_state_of_file() { :; }
repair_snapshot() { :; }
repair_proven_refusal() { return 1; }
repair_pushed() { return 1; }
repair_worktree_remove() { :; }
repair_refuse() { printf 'refused: %s\n' "$3"; }
tmux_set_title() { :; }
log() { printf 'log: %s\n' "$*"; }
fake_git() { printf 'abc1234\n'; }
fake_glide() { printf 'glide: TMPDIR=%s BUN_TMPDIR=%s\n' "${TMPDIR-}" "${BUN_TMPDIR-}"; }
CMD_GIT=fake_git
CMD_GLIDE=fake_glide
REPO="$STAGE_ROOT/repo"
RUN_DIR="$STAGE_ROOT/run"
REPAIR_PIPELINE="$STAGE_ROOT/repair.yaml"
ARGUS_CONFIG_FILE=config.json
PIDFILE="$STAGE_ROOT/pid"
mkdir -p "$STAGE_ROOT/wt" "$RUN_DIR" "$REPO"
run_repair_session 7 "fix the checks" feature/x
"""


def test_repair_glide_gets_the_stage_folder_as_tmpdir(tmp_path: Path) -> None:
    stage = tmp_path / "state" / "run" / "stage-tmp"
    done = subprocess.run(
        ["bash", "-c", SCRIPT, "bash", str(REPAIR_LIB)],
        env={
            **os.environ,
            "STAGE_ROOT": str(tmp_path / "state"),
            "TMPDIR": str(tmp_path / "caller"),
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert f"glide: TMPDIR={stage} BUN_TMPDIR={stage}" in done.stdout, (
        done.stdout + done.stderr
    )
    assert stage.is_dir()
