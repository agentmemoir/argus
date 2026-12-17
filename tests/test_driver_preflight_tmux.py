# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A missing tmux command stops preflight before the tick claims a phase.

Preflight checked the pipeline and glide but not tmux, so a tick claimed a phase and
then failed to open its window, leaving the claim on the board. This runs the real
work_preflight from the driver's configuration library.
"""

from pathlib import Path

from driver_maintenance_support import shell


def test_a_missing_tmux_is_refused_by_preflight(tmp_path: Path) -> None:
    body = (
        '. "$TEST_DRIVER/lib-driver-config.sh"\n'
        'PIPELINE="$TEST_ROOT/pipeline.yaml"; printf \'x\\n\' >"$PIPELINE"\n'
        'CMD_GLIDE=/bin/sh; CMD_TMUX="$TEST_ROOT/no-such-tmux"\n'
        'PHASES_DIRECTORY=""\n'
        "rc=0; work_preflight || rc=$?\n"
        'printf \'preflight_rc=%s reason=%s\\n\' "$rc" "$PREFLIGHT_REASON"\n'
    )

    output = shell(tmp_path, body)

    assert "preflight_rc=1" in output, output
    assert "tmux is missing" in output, output
