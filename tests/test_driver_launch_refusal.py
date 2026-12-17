# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A phase whose window never opens gives its new claim back.

A launch that failed after the claim was taken returned without releasing it, so
the machine's own claim held the line until an operator ran --release.
"""

from pathlib import Path

import pytest

from driver_maintenance_support import shell


@pytest.mark.parametrize("failing", ["tmux_session_ensure", "tmux_phase_window_open"])
def test_a_failed_launch_returns_the_claim_it_took(
    tmp_path: Path, failing: str
) -> None:
    body = (
        '. "$TEST_DRIVER/lib-driver-launch.sh"\n'
        "_drive_choose_selection() {\n"
        "  number=100020; rel=phases/phase-100020.md; reservation_id=rsv-1\n"
        "  reservation_generation=7; _DRIVE_RC=\n"
        "}\n"
        "pending_review_snapshot() { printf '{\"awaiting_review\":[]}'; }\n"
        "record_claim_fence() { return 0; }\n"
        'release_refused_claim() { log "REFUSED $*"; }\n'
        "SELF=/bin/true\n"
        "tmux_session_ensure() { return 0; }\n"
        "tmux_phase_window_open() { return 0; }\n"
        f"{failing}() {{ return 1; }}\n"
        "rc=0; _drive || rc=$?; printf 'drive_rc=%s\\n' \"$rc\"\n"
    )

    output = shell(tmp_path, body)

    assert "drive_rc=1" in output, output
    events = (tmp_path / "events").read_text(encoding="utf-8")
    assert "REFUSED 100020 rsv-1 7" in events, events
