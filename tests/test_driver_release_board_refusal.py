# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A release whose board return fails keeps its claim and reports the failure.

The failed release-group write was logged, then the run state was removed and
release returned 0, so the claim stayed on the board while the operator was told
the group was back. A failed return now keeps what a retry needs and exits non-zero.
"""

from pathlib import Path

from driver_maintenance_support import shell


def test_a_failed_group_return_keeps_the_claim_and_exits_non_zero(
    tmp_path: Path,
) -> None:
    body = (
        'RELEASE="$RUN_DIR/release-marker"\n'
        "printf '100020\\n' >\"$CURRENT\"\n"
        "printf '100020\\trsv-1\\t7\\n' >\"$CLAIM\"\n"
        "printf 'group\\n' >\"$GROUPFILE\"\n"
        "printf 'branch\\n' >\"$GROUPBRANCH\"\n"
        "board_assert_owner() { log ASSERT; return 0; }\n"
        "record_phase_reservation() { return 0; }\n"
        "tmux_phase_window_alive() { return 1; }\n"
        "gitsync_clean() { log CLEAN; }\n"
        "sleep() { :; }\n"
        "python_transport() {\n"
        '  case "$1" in\n'
        "    */board/reservations.py) log RELEASE_GROUP; return 3 ;;\n"
        '    */gitsync/main.py) printf \'{"state":"BLOCKED"}\' ;;\n'
        "  esac\n"
        "}\n"
        "rc=0; release || rc=$?\n"
        "printf 'release_rc=%s\\n' \"$rc\"\n"
    )

    output = shell(tmp_path, body)

    assert "release_rc=3" in output, output
    events = (tmp_path / "events").read_text(encoding="utf-8")
    assert "RELEASE_GROUP" in events
    assert "could not return the group" in events
    assert (tmp_path / "claim").is_file()
    assert (tmp_path / "current").is_file()
    assert (tmp_path / "group").is_file()
    assert (tmp_path / "group-branch").is_file()
