# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A heartbeat URL can carry a token, so no report or log line prints it.

--check reported the full heartbeat value, and a failed ping wrote the full URL
to the driver log. SECURITY.md rule 4 forbids logging or printing a token.
"""

import json
import os
import subprocess
from pathlib import Path

from driver_maintenance_support import shell
from test_check_pre_run import ROOT, build

PING_ID = "hc-token-7f3a9c2e41"
URL = f"https://hc-ping.example.test/{PING_ID}"


def test_a_failed_ping_logs_that_it_failed_without_the_url(tmp_path: Path) -> None:
    body = (
        f"HEARTBEAT_URL='{URL}'\n"
        '. "$TEST_DRIVER/lib-driver-run-session.sh"\n'
        "curl() { return 22; }\n"
        "heartbeat\n"
        "printf 'heartbeat_rc=%s\\n' \"$?\"\n"
    )

    output = shell(tmp_path, body)

    events = (tmp_path / "events").read_text(encoding="utf-8")
    assert "heartbeat ping failed" in events, events
    assert PING_ID not in events
    assert PING_ID not in output


def test_check_reports_the_heartbeat_without_its_url(
    tmp_path: Path, exec_dir: Path
) -> None:
    stub = exec_dir / "glide"
    stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    stub.chmod(0o755)
    config, root = build(tmp_path, stub, None)
    document = json.loads(config.read_text(encoding="utf-8"))
    document.setdefault("notify", {}).update(
        {
            "profile": "example-profile",
            "channel": "discord:000000000000000000",
            "disabled": False,
            "heartbeat": URL,
        }
    )
    config.write_text(json.dumps(document), encoding="utf-8")
    done = subprocess.run(
        [str(ROOT / "bin/argus"), "--config", str(config), "--check"],
        cwd=root,
        env={**os.environ, "DISABLE_NOTIFY": "1"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=900,
        check=False,
    )

    report = f"rc={done.returncode}\n{done.stdout}\n{done.stderr}"
    assert PING_ID not in report, report
    assert "heartbeat: configured" in report, report
