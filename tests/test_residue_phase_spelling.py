# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A residue names its phase by number, not by the spelling the writer used.

The tick writes the six-digit key (`000100`) into `failed.json`, and `argus
abandon` writes the number as the operator typed it. Both readers compare the
phase number, so a failed or abandoned phase is parked whichever way it was
written.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from argus import conventions
from argus.phases import runstate
from argus.phases.evidence import needs_decision


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[Path]:
    root = tmp_path / "project"
    (root / "phases").mkdir(parents=True)
    previous = conventions.configure(
        {
            "repo-root": root,
            "pipeline": None,
            "phases.directory": Path("phases"),
            "number-input": "phase_number",
            "file-input": "phase_file",
            "driver.runs": Path("runs"),
            "driver.include": ["phase-*.md"],
            "machine.id": "machine-1",
        }
    )
    try:
        yield root
    finally:
        conventions.configure(previous)


def write_residue(repo: Path, number: int, name: str, phase: str) -> None:
    folder = repo / "runs" / f"phase-{number:06d}"
    folder.mkdir(parents=True, exist_ok=True)
    residue = {"version": 1, "phase": phase}
    (folder / name).write_text(json.dumps(residue), encoding="utf-8")


@pytest.mark.parametrize("spelling", ["100", "000100"])
def test_a_failed_residue_parks_its_phase_whatever_the_spelling(
    repo: Path, spelling: str
) -> None:
    write_residue(repo, 100, "failed.json", spelling)
    assert runstate.run_failed(repo, 100) is True
    assert needs_decision(repo, 100) == "failed"


@pytest.mark.parametrize("spelling", ["100", "000100"])
def test_an_abandoned_residue_parks_its_phase_whatever_the_spelling(
    repo: Path, spelling: str
) -> None:
    write_residue(repo, 100, "abandoned.json", spelling)
    assert runstate.run_abandoned(repo, 100) is True
    assert needs_decision(repo, 100) == "abandoned"


def test_a_residue_naming_another_phase_does_not_park_this_one(repo: Path) -> None:
    write_residue(repo, 100, "failed.json", "000101")
    write_residue(repo, 100, "abandoned.json", "not-a-number")
    assert runstate.run_failed(repo, 100) is False
    assert runstate.run_abandoned(repo, 100) is False
