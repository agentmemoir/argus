# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The driver's prune reclaims run debris, and a waiting tick still prunes."""

import os
import time
from pathlib import Path

from driver_maintenance_support import shell

OLD = time.time() - 10 * 86400
SETUP = """
. "$TEST_DRIVER/lib-driver-run-session.sh"
WF="$TEST_ROOT/runs"; RUN_DIR="$WF/.drv"; LOG="$RUN_DIR/log"; LOG_KEEP_DAYS=7
CLAIM="$RUN_DIR/claim"
mkdir -p "$RUN_DIR"
run_dir_of() { printf '%s/issue-%s' "$WF" "$1"; }
log() { printf '%s\\n' "$*" >>"$RUN_DIR/events"; }
"""


def _old(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x" * 20)
    os.utime(path, (OLD, OLD))
    return path


def _run(tmp_path: Path, number: int, state: str) -> Path:
    folder = tmp_path / f"runs/issue-{number}"
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(f'{{"state": "{state}"}}')
    return folder


def _events(tmp_path: Path) -> list[str]:
    return (tmp_path / "runs/.drv/events").read_text().splitlines()


def test_prune_reclaims_old_debris_and_reports_it(tmp_path: Path) -> None:
    capture = _old(_run(tmp_path, 1, "completed") / "a.tui.log")
    live = _old(_run(tmp_path, 2, "running") / "a.tui.log")
    stage = _old(tmp_path / "runs/.drv/stage-tmp/tmp.old/f")
    os.utime(stage.parent, (OLD, OLD))
    claim = tmp_path / "runs/.drv/claim"
    claim.write_text("5\trid\t1\n")
    held = _old(_run(tmp_path, 5, "completed") / "a.tui.log")
    shell(tmp_path, SETUP + "prune\n")

    assert not capture.exists()
    assert not stage.parent.exists()
    assert live.exists()
    assert held.exists()
    assert claim.exists()
    assert _events(tmp_path) == [
        "reclaim: freed 40 bytes in 2 entries; skipped 2; failed 0"
    ]


def test_prune_keeps_every_run_when_the_claimed_run_is_unknown(tmp_path: Path) -> None:
    capture = _old(_run(tmp_path, 1, "completed") / "a.tui.log")
    (tmp_path / "runs/.drv").mkdir(parents=True)
    (tmp_path / "runs/.drv/claim").write_text("1\trid\t1\n")
    shell(tmp_path, SETUP + "run_dir_of() { return 0; }\nprune\n")

    assert capture.exists()
    assert _events(tmp_path) == [
        "reclaim: freed 0 bytes in 0 entries; skipped 1; failed 0"
    ]


def test_a_non_positive_keep_days_deletes_nothing(tmp_path: Path) -> None:
    capture = _old(_run(tmp_path, 1, "completed") / "a.tui.log")
    stage = _old(tmp_path / "runs/.drv/stage-tmp/tmp.old/f")
    shell(tmp_path, SETUP + "LOG_KEEP_DAYS=0\nprune\n")

    assert capture.exists()
    assert stage.exists()
    assert _events(tmp_path) == [
        "reclaim: nothing removed; keep-logs-days must be an integer of 1 or more"
    ]


def test_a_dry_run_deletes_nothing(tmp_path: Path) -> None:
    capture = _old(_run(tmp_path, 1, "completed") / "a.tui.log")
    shell(tmp_path, SETUP + "DRY_RUN=1\nprune\n")

    assert capture.exists()


def test_a_tick_that_waits_for_a_pull_request_still_prunes(tmp_path: Path) -> None:
    out = shell(
        tmp_path,
        """
WORK_SOURCE=issues
reconcile_pending_reviews() {
  PENDING_PUBLISHED=0; REPAIR_STOP=0; READY_MARKED=0
  WAITING_PR=9; WAITING_STATE=pending
}
prune() { log PRUNE; }
_drive
""",
    )
    assert out == ""
    events = (tmp_path / "events").read_text().splitlines()
    assert events.index("PRUNE") < events.index(
        "waiting: PR #9 pending; no new work this tick"
    )
