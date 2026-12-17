# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A receipt needs every pushed head and a pull request before it is published."""

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

import argus.gitsync.review as review
from argus import conventions
from argus.gitsync.git import ConfigError
from argus.gitsync.group_publication import _write_publication_receipt
from argus.gitsync.publish import mark_phase_published


def _github_says(state: str) -> Callable[..., tuple[str, str]]:
    def answer(*_args: object, **_kwargs: object) -> tuple[str, str]:
        return state, f"state {state.upper()}"

    return answer


def _receipt(tmp_path: Path, **fields: object) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "remote",
            "add",
            "origin",
            "https://github.com/example/repo.git",
        ],
        check=True,
    )
    runs = tmp_path / "runs"
    run = runs / "phase-000001"
    run.mkdir(parents=True)
    receipt: dict[str, object] = {
        "version": 1,
        "phase": "000001",
        "state": "awaiting_review",
        "branch": "feature/x",
        "private_branch": "master",
        "public_head": "a" * 40,
        "private_head": "b" * 40,
        "pull_request": "https://github.com/example/repo/pull/1",
    }
    receipt.update(fields)
    path = run / "publication.json"
    path.write_text(json.dumps(receipt) + "\n")
    return path


@pytest.fixture(autouse=True)
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        conventions,
        "_settings",
        {
            "repo-root": tmp_path,
            "driver.runs": tmp_path / "runs",
            "pipeline": None,
            "commands.git": "git",
            "commands.gh": "gh",
        },
    )


def test_a_missing_pushed_head_is_not_published(tmp_path: Path) -> None:
    path = _receipt(tmp_path, public_head=None, missing_heads=["public"])
    result = mark_phase_published(tmp_path, 1)
    assert result["ok"]
    assert result["action"] == "no-publish-evidence", result
    assert json.loads(path.read_text())["state"] == "awaiting_review"


def test_a_receipt_without_a_pull_request_is_not_published(tmp_path: Path) -> None:
    path = _receipt(tmp_path, pull_request=None)
    result = mark_phase_published(tmp_path, 1)
    assert result["ok"]
    assert result["action"] == "no-publish-evidence", result
    assert json.loads(path.read_text())["state"] == "awaiting_review"


def _reservation() -> dict[str, object]:
    return {"machine_id": "m", "reservation_id": "r", "generation": 1}


def _stub_writer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, head: str | None
) -> None:
    module = "argus.gitsync.group_publication"

    def runstate(*_args: object, **_kwargs: object) -> Path:
        return tmp_path

    def run_dir(*_args: object, **_kwargs: object) -> Path:
        return tmp_path

    def no_group(*_args: object, **_kwargs: object) -> None:
        return None

    def published(*_args: object, **_kwargs: object) -> str | None:
        return head

    def branch(*_args: object, **_kwargs: object) -> str:
        return "main"

    monkeypatch.setattr(f"{module}.runstate_repo", runstate)
    monkeypatch.setattr(f"{module}.phase_run_dir", run_dir)
    monkeypatch.setattr(f"{module}._declared_group", no_group)
    monkeypatch.setattr(f"{module}._published_head", published)
    monkeypatch.setattr(f"{module}.current_branch", branch)
    monkeypatch.setattr(f"{module}.integration_branch", branch)


def test_the_receipt_writer_refuses_a_missing_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_writer(monkeypatch, tmp_path, None)
    with pytest.raises(ConfigError):
        _write_publication_receipt(
            tmp_path,
            1,
            _reservation(),
            [],
            pull_request="https://example.test/pr/1",
        )


def test_the_receipt_writer_refuses_no_pull_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _stub_writer(monkeypatch, tmp_path, "a" * 40)
    results = [
        {"repo": str(tmp_path), "ok": True, "action": "pushed", "after": "a" * 40},
    ]
    with pytest.raises(ConfigError):
        _write_publication_receipt(tmp_path, 1, _reservation(), results)


def test_an_open_pull_request_is_not_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pull request GitHub reports open is not a merge (issue #383)."""
    path = _receipt(tmp_path)
    monkeypatch.setattr(review, "gh_pull_request_state", _github_says("open"))
    result = mark_phase_published(tmp_path, 1)
    assert result["ok"], result
    assert result["action"] == "not-merged", result
    assert json.loads(path.read_text())["state"] == "awaiting_review"


def test_a_merged_pull_request_is_published_with_its_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _receipt(tmp_path)
    monkeypatch.setattr(review, "gh_pull_request_state", _github_says("merged"))
    result = mark_phase_published(tmp_path, 1)
    assert result["action"] == "marked-published", result
    data = json.loads(path.read_text())
    assert data["state"] == "published"
    assert data["merge_confirmed_by"] == {"public": "github"}
