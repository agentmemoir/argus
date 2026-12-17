# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A merged pull request proves a phase only when it is that phase's own pull request."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

import argus.gitsync.review as review
from argus import conventions
from argus.gitsync.gh import gh_pull_request_state
from argus.gitsync.review import phase_work_on_integration

HEAD = "a" * 40
MERGE = "c" * 40


def _gh(
    exec_dir: Path, monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any]
) -> None:
    binary = exec_dir / "fake-gh"
    binary.write_text(
        f"#!/bin/sh\ncat <<'JSON'\n{json.dumps(answer)}\nJSON\n", encoding="utf-8"
    )
    binary.chmod(0o755)
    monkeypatch.setattr(conventions, "_settings", {})
    conventions.configure({"commands.gh": str(binary), "commands.git": "git"})


def _checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, url: str) -> Path:
    monkeypatch.setattr(conventions, "_settings", {})
    conventions.configure({"commands.git": "git"})
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "remote", "add", "origin", url], check=True
    )
    return tmp_path


def _receipt(**fields: Any) -> dict[str, Any]:
    receipt: dict[str, Any] = {
        "state": "awaiting_review",
        "branch": "feature/x",
        "integration_branch": "master",
        "public_head": HEAD,
        "pull_request": "https://github.com/example/repo/pull/7",
    }
    receipt.update(fields)
    return receipt


def _pr(branch: str, head: str) -> dict[str, Any]:
    return {
        "state": "MERGED",
        "headRefName": branch,
        "headRefOid": head,
        "mergeCommit": {"oid": MERGE},
    }


def test_a_merged_pull_request_from_another_branch_is_refused(
    exec_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(exec_dir, monkeypatch, _pr("someone-else", HEAD))
    state, _detail = gh_pull_request_state(
        7, "example", "repo", head_branch="feature/x", head_sha=HEAD
    )
    assert state == "unknown"


def test_a_merged_pull_request_with_another_head_commit_is_refused(
    exec_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(exec_dir, monkeypatch, _pr("feature/x", "b" * 40))
    state, _detail = gh_pull_request_state(
        7, "example", "repo", head_branch="feature/x", head_sha=HEAD
    )
    assert state == "unknown"


def test_the_phase_own_merged_pull_request_is_accepted(
    exec_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _gh(exec_dir, monkeypatch, _pr("feature/x", HEAD))
    assert gh_pull_request_state(
        7, "example", "repo", head_branch="feature/x", head_sha=HEAD
    ) == ("merged", MERGE)


def test_a_pull_request_in_another_repository_is_never_asked(
    tmp_path: Path, exec_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _checkout(tmp_path, monkeypatch, "https://github.com/example/repo.git")
    _gh(exec_dir, monkeypatch, _pr("feature/x", HEAD))
    asked: list[tuple[Any, ...]] = []

    def gh_says(*args: Any, **_kwargs: Any) -> tuple[str, str]:
        asked.append(args)
        return "merged", MERGE

    monkeypatch.setattr(review, "gh_pull_request_state", gh_says)
    info = phase_work_on_integration(
        root, 1, _receipt(pull_request="https://github.com/other/repo/pull/7")
    )

    assert info["on_integration"] is False
    assert info["github"]["state"] == "unknown"
    assert asked == []


def test_the_checkout_repository_merge_is_confirmed_with_the_phase_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _checkout(tmp_path, monkeypatch, "https://github.com/example/repo.git")
    calls: list[dict[str, Any]] = []

    def gh_says(*_args: Any, **kwargs: Any) -> tuple[str, str]:
        calls.append(kwargs)
        return "merged", MERGE

    monkeypatch.setattr(review, "gh_pull_request_state", gh_says)
    info = phase_work_on_integration(root, 1, _receipt())

    assert info["confirmed_by"] == "github"
    assert calls == [{"head_branch": "feature/x", "head_sha": HEAD}]
