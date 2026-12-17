# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Two phases or two groups that would publish from one branch are refused.

The branch name carries the behaviour only, so a shared name would make the
second phase resume the first one's commits. The mode must stop before any
checkout is touched.
"""

from pathlib import Path

import pytest

import argus.gitsync.mode_branch as mode_branch_module
from argus import conventions
from argus.gitsync.paths import (
    assert_group_branch_unique,
    assert_phase_branch_unique,
    group_branch,
)
from argus.gitsync.selftest_fixture import _write_group_phases


@pytest.fixture(autouse=True)
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        conventions,
        "_settings",
        {
            "repo-root": tmp_path,
            "phases.directory": tmp_path / "phases",
            "driver.include": ["phase-*.md"],
            "driver.exclude": [],
            "commands.git": "git",
        },
    )


def test_two_phases_with_one_behaviour_are_refused(tmp_path: Path) -> None:
    phases = tmp_path / "phases"
    phases.mkdir()
    (phases / "phase-100100-build-api.md").write_text("x\n")
    (phases / "phase-100101-build-api.md").write_text("x\n")

    result = assert_phase_branch_unique(
        tmp_path, 100101, "phase-100101-build-api.md", phases
    )

    assert result["ok"] is False, result
    assert result["action"] == "blocked", result
    assert "phase-100100-build-api.md" in " ".join(result["blockers"]), result


def test_two_groups_with_one_branch_are_refused(tmp_path: Path) -> None:
    phases = tmp_path / "phases"
    phases.mkdir()
    _write_group_phases(phases, (100020, 100021), "cache-warm")
    _write_group_phases(phases, (100040, 100041), "cache-warm")
    branch = group_branch(tmp_path, ["100020", "100021"], phases)

    result = assert_group_branch_unique(tmp_path, branch, ["100040", "100041"], phases)

    assert result["ok"] is False, result
    assert "also the branch for group" in " ".join(result["blockers"]), result


def test_mode_branch_stops_before_touching_a_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    phases = tmp_path / "phases"
    phases.mkdir()
    (phases / "phase-100100-build-api.md").write_text("x\n")
    (phases / "phase-100101-build-api.md").write_text("x\n")

    def no_fence(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(mode_branch_module, "phase_fence", no_fence)

    def no_checkout(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a checkout was touched after a branch collision")

    monkeypatch.setattr(mode_branch_module, "branch_phase_checkouts", no_checkout)

    result = mode_branch_module.mode_branch(
        tmp_path, 100101, "phase-100101-build-api.md", phases
    )

    assert result["ok"] is False, result
