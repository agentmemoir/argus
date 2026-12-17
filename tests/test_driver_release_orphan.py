# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A release refuses while a phase process outlives its window.

The window check alone let a release checkpoint, push, and return the group while
the process that was running the phase could still edit the checkout. A release
does not halt the line; it refuses and keeps the claim.
"""

from pathlib import Path

from driver_maintenance_support import shell


def test_a_release_refuses_while_a_phase_process_runs_without_a_window(
    tmp_path: Path,
) -> None:
    body = (
        'RELEASE="$RUN_DIR/release-marker"\n'
        "printf '100020\\n' >\"$CURRENT\"\n"
        "printf '100020\\trsv-1\\t7\\n' >\"$CLAIM\"\n"
        # The harness's own shell is a live process; the window is gone.
        'printf \'%s\\n\' "$$" >"$PIDFILE"\n'
        "board_assert_owner() { log ASSERT; return 0; }\n"
        "record_phase_reservation() { return 0; }\n"
        "tmux_phase_window_alive() { return 1; }\n"
        "gitsync_clean() { log CLEAN; }\n"
        "sleep() { :; }\n"
        "rc=0; release || rc=$?\n"
        "printf 'release_rc=%s\\n' \"$rc\"\n"
    )

    output = shell(tmp_path, body)

    assert "release_rc=1" in output, output
    assert (tmp_path / "claim").is_file()
    assert (tmp_path / "pid").is_file()
    assert not (tmp_path / "release-checkpoint.json").exists()
    assert not (tmp_path / "release-100020.json").exists()
    assert "CLEAN" not in (tmp_path / "events").read_text(encoding="utf-8")
