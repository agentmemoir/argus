# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A receipt whose commit did not land reports why, not an empty field."""

from pathlib import Path
from typing import Any

import pytest

from argus.gitsync import publish
from argus.gitsync.git import degraded

WARNING = "commit of run state failed (git exit 128); the next tick retries"


def test_a_failed_receipt_commit_reports_its_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_dir = tmp_path / "runs" / "phase-000001"
    run_dir.mkdir(parents=True)
    receipt: dict[str, Any] = {
        "state": "awaiting_review",
        "public_head": "a" * 40,
        "private_head": "b" * 40,
        "pull_request": "https://github.com/example/project/pull/41",
        "branch": "phase/1",
    }

    def fake_receipt(_root: Path, _phase: int) -> dict[str, Any]:
        return dict(receipt)

    def fake_run_dir(_root: Path, _phase: int) -> Path:
        return run_dir

    def fake_integration(
        _root: Path, _phase: int, _rec: dict[str, Any]
    ) -> dict[str, Any]:
        return {
            "on_integration": True,
            "confirmed_by": "github",
            "reason": "",
            "github": {},
        }

    def fake_commit(root: Path, _phase: int) -> dict[str, Any]:
        return degraded({"repo": str(root)}, WARNING)

    monkeypatch.setattr(publish, "phase_receipt", fake_receipt)
    monkeypatch.setattr(publish, "phase_run_dir", fake_run_dir)
    monkeypatch.setattr(publish, "phase_work_on_integration", fake_integration)
    monkeypatch.setattr(publish, "_commit_phase_receipt", fake_commit)

    result = publish.mark_phase_published(tmp_path, 1)

    assert result["action"] == "marked-published", result
    assert result["receipt_commit"] == WARNING, result
