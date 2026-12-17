# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""An escalation record lands in the phase's configured run folder."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN_LIB = ROOT / "src/argus/driver/lib-driver-run.sh"

# The run library is sourced. Its neighbours are shell stubs, and the Python the
# escalation runs is a recorder that writes its arguments to a file.
SCRIPT = r"""
set -u
source "$1"
phase_run_dir() { printf '%s\n' "$CONFIGURED_RUN_DIR"; }
run_dir_of() { printf '%s\n' "$CONFIGURED_RUN_DIR"; }
gitsync_clean() { :; }
release_failed_issue() { :; }
tmux_set_title() { :; }
notify_phase() { :; }
log() { printf 'log: %s\n' "$*"; }
work_kind=phase
ARGUS_CONFIG_ARGS=(--config config.json)
REPO="$STAGE_ROOT/repo"
WF="$STAGE_ROOT/wf"
RUN_DIR="$STAGE_ROOT/run"
PYTHON="$RECORDER"
ARGUS="$STAGE_ROOT/argus"
mkdir -p "$RUN_DIR"
handle_escalation 1 phase-000001.md
"""


def test_escalation_record_goes_to_the_configured_run_folder(
    tmp_path: Path, exec_dir: Path
) -> None:
    configured = tmp_path / "history" / "phase-000001"
    recorder = exec_dir / "recorder.sh"
    argv_out = tmp_path / "argv.txt"
    recorder.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" >"{argv_out}"\n', encoding="utf-8"
    )
    recorder.chmod(0o755)
    done = subprocess.run(
        ["bash", "-c", SCRIPT, "bash", str(RUN_LIB)],
        env={
            **os.environ,
            "STAGE_ROOT": str(tmp_path / "state"),
            "CONFIGURED_RUN_DIR": str(configured),
            "RECORDER": str(recorder),
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    argv = argv_out.read_text(encoding="utf-8").splitlines()
    assert argv[argv.index("--run-dir") + 1] == str(configured), argv
