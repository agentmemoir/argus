# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A release does not return the claim while the phase window still runs.

The window here ignores Ctrl-C. Release refuses before it checkpoints, pushes, or
returns the group, so no other machine can take a phase that is still running.
"""

from pathlib import Path

from driver_maintenance_support import shell


def test_a_release_refuses_while_the_phase_window_still_runs(tmp_path: Path) -> None:
    body = (
        'RELEASE="$RUN_DIR/release-marker"\n'
        "printf '100020\\n' >\"$CURRENT\"\n"
        "printf '100020\\trsv-1\\t7\\n' >\"$CLAIM\"\n"
        "board_assert_owner() { log ASSERT; return 0; }\n"
        "record_phase_reservation() { return 0; }\n"
        "tmux_phase_window_alive() { return 0; }\n"
        "tmux_window_exists() { return 0; }\n"
        "tmux_phase_window_interrupt() { log INTERRUPT; }\n"
        "sleep() { :; }\n"
        "rc=0; release || rc=$?\n"
        "printf 'release_rc=%s\\n' \"$rc\"\n"
    )

    output = shell(tmp_path, body)

    assert "release_rc=1" in output, output
    assert "INTERRUPT" in (tmp_path / "events").read_text(encoding="utf-8")
    assert not (tmp_path / "release-checkpoint.json").exists()
    assert not (tmp_path / "release-100020.json").exists()
    assert (tmp_path / "claim").is_file()
