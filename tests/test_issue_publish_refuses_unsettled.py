# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""An issue publication that left a merge or a run-state commit unsettled must retry."""

import pytest

from argus.gitsync import publish_issue as publish_issue_module
from argus.gitsync.git import degraded, git
from argus.gitsync.issue_modes import mode_issue_branch
from argus.gitsync.publish_issue import publish_issue
from test_issue_publication_fixture import Publication
from test_issue_publication_fixture import (
    publication_fixture as publication_fixture,  # noqa: F401
)


def test_issue_publish_retries_when_the_remote_merge_conflicts(
    publication: Publication,
) -> None:
    _token, task = publication.claim(1234567)
    branch = mode_issue_branch(publication.root, 1234567, task)["branch"]
    publication.commit_code()
    assert git(publication.root, "push", "-q", "origin", branch)[0] == 0
    other = publication.root.parent / "other"
    assert (
        git(
            publication.root.parent,
            "clone",
            "-q",
            "-b",
            branch,
            str(publication.remote),
            str(other),
        )[0]
        == 0
    )
    git(other, "config", "user.name", "t")
    git(other, "config", "user.email", "t@example.com")
    assert git(other, "reset", "-q", "--hard", "HEAD~1")[0] == 0
    (other / "code.txt").write_text("remote change\n", encoding="utf-8")
    assert git(other, "add", "code.txt")[0] == 0
    assert git(other, "commit", "-qm", "remote fix")[0] == 0
    remote_head = git(other, "rev-parse", "HEAD")[1]
    assert git(other, "push", "-q", "--force", "origin", branch)[0] == 0

    result = publish_issue(publication.root, 1234567)

    assert not result["ok"], result
    assert result["state"] == "RETRY", result
    assert (
        git(publication.remote, "rev-parse", f"refs/heads/{branch}")[1] == remote_head
    )
    assert result["conflicted"] == [str(publication.root)] or any(
        "code.txt" in str(entry) for entry in result["conflicted"]
    ), result


def test_issue_publish_retries_when_issue_state_commit_fails(
    publication: Publication, monkeypatch: pytest.MonkeyPatch
) -> None:
    _token, task = publication.claim(1234567)
    mode_issue_branch(publication.root, 1234567, task)
    publication.commit_code()

    def issue_state_not_landed(
        _root: object, _number: object, **_kwargs: object
    ) -> dict[str, object]:
        return degraded(
            {"repo": str(publication.private), "issue": 1234567},
            "could not commit issue state: identity unknown",
        )

    monkeypatch.setattr(
        publish_issue_module, "commit_issue_state", issue_state_not_landed
    )
    result = publish_issue(publication.root, 1234567)

    assert not result["ok"], result
    assert result["state"] == "RETRY", result
