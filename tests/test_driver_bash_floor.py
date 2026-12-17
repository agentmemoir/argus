# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The driver refuses bash older than 4.4 before any other line runs."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "src/argus/driver/lib-driver-bash.sh"
DRIVER = ROOT / "src/argus/driver/phase-driver.sh"


def _require(major: str, minor: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "bash",
            "-c",
            '. "$1"; require_bash_4_4 "$2" "$3"',
            "x",
            str(LIB),
            major,
            minor,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_bash_3_2_is_refused_with_a_named_line() -> None:
    done = _require("3", "2")
    assert done.returncode == 1
    assert "needs bash 4.4 or newer" in done.stderr
    assert "this bash is 3.2" in done.stderr


def test_bash_4_3_is_refused() -> None:
    assert _require("4", "3").returncode == 1


@pytest.mark.parametrize(("major", "minor"), [("4", "4"), ("4", "5"), ("5", "0")])
def test_bash_4_4_and_later_pass(major: str, minor: str) -> None:
    done = _require(major, minor)
    assert done.returncode == 0
    assert done.stderr == ""


def test_the_driver_checks_bash_before_it_sets_anything() -> None:
    lines = DRIVER.read_text(encoding="utf-8").splitlines()
    call = next(i for i, text in enumerate(lines) if "require_bash_4_4 " in text)
    strict = next(i for i, text in enumerate(lines) if text.startswith("set -euo"))
    sourced = next(i for i, text in enumerate(lines) if "lib-driver-bash.sh" in text)
    assert sourced < call < strict
    assert lines[call].rstrip().endswith("|| exit 1")
