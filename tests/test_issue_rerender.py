# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A claimed issue whose task file is gone is rendered again at its frozen path."""

import pytest

from argus import conventions
from argus.issues.claims import snapshot
from argus.issues.rerender import rerender_task
from argus.issues.transport import IssuesUnavailable
from issues_fixture import GROUPS
from test_issue_publication_fixture import Publication
from test_issue_publication_fixture import (
    publication_fixture as publication_fixture,  # noqa: F401
)

NUMBER = 100001
BRANCH = "issue/100001-fix-input"


def test_rerender_writes_the_frozen_task_file_and_keeps_its_snapshot(
    publication: Publication,
) -> None:
    publication.github_state(NUMBER, BRANCH, "a" * 40)
    conventions.override(
        {
            "issues.difficulty-order": ["difficulty:easy", "difficulty:hard"],
            "issues.label-groups": GROUPS,
            "issues.preference": "newest",
        }
    )
    token, task = publication.claim(NUMBER)
    task.unlink()

    path = rerender_task(publication.root, NUMBER)

    assert path.resolve() == task.resolve()
    assert "# Issue 100001" in path.read_text(encoding="utf-8")
    assert snapshot(publication.root, NUMBER, token) == task.resolve()


def test_rerender_refuses_a_claim_with_no_snapshot(publication: Publication) -> None:
    publication.github_state(NUMBER, BRANCH, "a" * 40)
    conventions.override(
        {
            "issues.difficulty-order": ["difficulty:easy", "difficulty:hard"],
            "issues.label-groups": GROUPS,
            "issues.preference": "newest",
        }
    )
    with pytest.raises(IssuesUnavailable):
        rerender_task(publication.root, NUMBER)
