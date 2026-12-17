# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The installed console script names itself for the readiness report."""

import os
import sys
from pathlib import Path

import pytest

from argus import cli


def test_the_installed_command_exports_its_own_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "argus"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    runs: list[list[str]] = []
    monkeypatch.setattr(sys, "argv", [str(script), "--check"])

    def _record(_file: str, argv: list[str]) -> None:
        runs.append(list(argv))

    monkeypatch.setattr(os, "execvp", _record)
    monkeypatch.delenv("ARGUS_ENTRY", raising=False)
    try:
        cli.main()
        assert os.environ.get("ARGUS_ENTRY") == str(script.resolve())
        assert runs and runs[0][0] == "bash"
        assert runs[0][-1] == "--check"
    finally:
        os.environ.pop("ARGUS_ENTRY", None)
