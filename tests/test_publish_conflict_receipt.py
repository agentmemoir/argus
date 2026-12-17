# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A merge that leaves a conflict in a checkout is not pushed or receipted."""

import subprocess
from pathlib import Path

import pytest

from argus import conventions
from argus.gitsync.git import git
from argus.gitsync.publish_phase import publish_phase
from argus.gitsync.selftest_publish import _publish_fixture


@pytest.fixture(autouse=True)
def git_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        conventions, "_settings", {"commands.git": "git", "commands.gh": "gh"}
    )


def _conflicting_histories(pub: Path, base: Path) -> Path:
    """Local and remote each change the same line of shared.txt after a base."""
    remote = base / "pub-remote.git"
    (pub / "shared.txt").write_text("base\n")
    git(pub, "add", "shared.txt")
    git(pub, "commit", "-q", "-m", "base")
    git(pub, "push", "-q", "-u", "origin", "HEAD")
    (pub / "shared.txt").write_text("phase edit\n")
    git(pub, "commit", "-q", "-am", "phase edit")

    other = base / "other"
    subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
    git(other, "config", "user.email", "other@example.com")
    git(other, "config", "user.name", "other")
    (other / "shared.txt").write_text("remote edit\n")
    git(other, "commit", "-q", "-am", "remote edit")
    git(other, "push", "-q", "origin", "HEAD")
    return remote


def test_a_conflict_left_by_the_merge_gets_no_push_and_no_receipt(
    tmp_path: Path,
) -> None:
    pub, _nested, run_dir = _publish_fixture(tmp_path, "conflict", 100457)
    remote = _conflicting_histories(pub, tmp_path / "conflict")
    before = git(remote, "for-each-ref", "--format=%(refname) %(objectname)")[1]

    result = publish_phase(pub, 100457, pull_request="https://example.test/pr/1")

    assert result["ok"] is False, result
    assert result["state"] == "RETRY", result
    assert [c["conflicted"] for c in result["conflicted"]] == [["shared.txt"]], result
    assert not (run_dir / "publication.json").exists()
    after = git(remote, "for-each-ref", "--format=%(refname) %(objectname)")[1]
    assert after == before, "a checkout mid-merge was pushed"
