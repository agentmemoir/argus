# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The source command refuses a python3 older than 3.11 with a named line."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "bin/argus"


def _run_as(
    version: tuple[int, int, int], args: list[str]
) -> subprocess.CompletedProcess[str]:
    # bin/argus reads sys.version_info when it runs. The test sets it in a child
    # process only, so the interpreter running the suite is never changed.
    script = (
        "import runpy, sys\n"
        f"sys.version_info = {version!r} + ('final', 0)\n"
        f"sys.argv = [{str(ENTRY)!r}, *{args!r}]\n"
        f"runpy.run_path({str(ENTRY)!r}, run_name='__main__')\n"
    )
    return subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_python_3_9_is_refused_before_the_driver_starts() -> None:
    done = _run_as((3, 9, 6), ["--help"])
    assert done.returncode == 1
    assert "needs Python 3.11 or newer" in done.stderr
    assert "3.9.6" in done.stderr
    assert "Traceback" not in done.stderr
    assert "usage: argus" not in done.stdout


def test_python_3_11_starts_the_driver() -> None:
    done = _run_as((3, 11, 0), ["--help"])
    assert done.returncode == 0
    assert "usage: argus" in done.stdout
