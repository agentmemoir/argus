# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The driver log never names the board machine."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "src/argus/driver"
MACHINE = "argus-test-machine-7f3a"

# The real logger and the real selection flow run; only the selector's answer is
# stubbed, so no board is read.
SCRIPT = r"""
source "$DRIVER/lib-driver-log.sh"
source "$DRIVER/lib-driver-select.sh"
source "$DRIVER/lib-driver-select-stub.sh"
source "$DRIVER/lib-driver-select-flow.sh"
phases_dir() { printf '%s\n' "$REPO/phases"; }
group_take_selection() { :; }
group_active() { return 1; }
source "$STUB_FILE"
item_key=phase
_drive_choose_selection || true
"""

RESERVED = (
    "_drive_stub_selection() {\n"
    '  selection=\'{"state":"RESERVED","phase":"100010",'
    '"path":"phases/phase-100010.md","reservation_id":"rsv-1",'
    '"generation":"1"}\'\n'
    "  selection_state=RESERVED\n"
    "}\n"
)


def _run_tick(tmp_path: Path, stub: str, coordination: str) -> str:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    stub_file = tmp_path / "stub.sh"
    stub_file.write_text(stub, encoding="utf-8")
    log = run_dir / "driver.log"
    done = subprocess.run(
        ["bash", "-c", SCRIPT, "bash"],
        env={
            "DRIVER": str(DRIVER),
            "STUB_FILE": str(stub_file),
            "REPO": str(tmp_path),
            "RUN_DIR": str(run_dir),
            "LOG": str(log),
            "DRY_RUN": "0",
            "PHASE_MACHINE_ID": MACHINE,
            "RECOVER_OWN_CLAIM": "1",
            "DRIVER_STUB_COORDINATION": coordination,
            "PYTHON": sys.executable,
            "ARGUS": str(ROOT / "bin/argus"),
            "ARGUS_CONFIG_ARGS": "",
            "BOARD_KIND_ARGS": "",
            "work_kind": "phase",
            "PATH": "/usr/bin:/bin",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    assert done.returncode in (0, 1), done.stdout + done.stderr
    return log.read_text(encoding="utf-8") if log.exists() else ""


def test_a_recovered_claim_is_logged_without_the_machine_id(tmp_path: Path) -> None:
    text = _run_tick(tmp_path, "", "nofence")
    assert "recovering own claim on phase 100010" in text, text
    assert MACHINE not in text, text


def test_a_reserved_phase_is_logged_without_the_machine_id(tmp_path: Path) -> None:
    text = _run_tick(tmp_path, RESERVED, "nofence")
    assert "reserved phase 100010" in text, text
    assert MACHINE not in text, text


def test_no_driver_log_line_interpolates_the_machine_id() -> None:
    pattern = re.compile(r"^\s*(log|say|log_changed)\b.*\$\{?PHASE_MACHINE_ID")
    hits = [
        f"{path.relative_to(ROOT)}:{number}"
        for path in sorted(DRIVER.glob("*.sh"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert hits == [], hits
