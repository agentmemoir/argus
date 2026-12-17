# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The ready sweep reads no phase entries when no phases folder is configured.

An issues-only configuration has a pipeline but no `phases` object. The sweep
still has to reach the issue half, so the phase half must yield nothing rather
than fail on a folder that does not exist.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from argus import conventions
from argus.gitsync.receipts import _phase_run_entries


@pytest.fixture
def issues_only(tmp_path: Path) -> Iterator[Path]:
    root = tmp_path / "project"
    root.mkdir()
    previous = conventions.configure(
        {
            "repo-root": root,
            "pipeline": "pipeline.yaml",
            "driver.runs": Path("runs"),
            "machine.id": "machine-1",
        }
    )
    try:
        yield root
    finally:
        conventions.configure(previous)


def test_a_pipeline_without_a_phases_folder_has_no_phase_entries(
    issues_only: Path,
) -> None:
    assert list(_phase_run_entries(issues_only)) == []
