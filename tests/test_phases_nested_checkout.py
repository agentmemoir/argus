# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A phases folder nested in another checkout is refused: the index is written to the checkout root."""

import subprocess
from pathlib import Path

import pytest

from argus.config.errors import ConfigError
from argus.config.phases_validation import validate_phases


def _values(repo: Path) -> dict[str, object]:
    return {
        "phases.repo": repo,
        "phases.directory": "plans",
        "commands.git": "git",
    }


def test_a_folder_inside_another_checkout_is_refused(tmp_path: Path) -> None:
    outer = tmp_path / "project"
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    nested = outer / "sub"
    nested.mkdir()
    with pytest.raises(ConfigError, match="phases.repo"):
        validate_phases(_values(nested))


def test_a_checkout_root_is_accepted(tmp_path: Path) -> None:
    repo = tmp_path / "phases"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    validate_phases(_values(repo))
