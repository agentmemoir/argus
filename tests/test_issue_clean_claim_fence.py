# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Run-state cleanup proves the issue claim before it commits or pushes."""

from argus.board.files import reservation_file
from argus.gitsync.git import git
from argus.gitsync.issue_runstate import mode_issue_clean
from test_issue_publication_fixture import Publication
from test_issue_publication_fixture import (
    publication_fixture as publication_fixture,  # noqa: F401
)

NUMBER = 1234567


def test_cleanup_refuses_a_run_whose_claim_is_gone(publication: Publication) -> None:
    token, _task = publication.claim(NUMBER)
    run = reservation_file(publication.root, NUMBER, kind="issue").parent
    leftover = run / "leftover.json"
    leftover.write_text('{"rc": 2}\n', encoding="utf-8")
    publication.store.release_group(token)
    rel = leftover.relative_to(publication.private).as_posix()

    result = mode_issue_clean(publication.root, NUMBER)

    assert not result["ok"], result
    assert git(publication.private, "ls-files", "--", rel)[1] == ""
    assert git(publication.remote, "rev-parse", "HEAD")[0] == 0
    assert leftover.read_text(encoding="utf-8") == '{"rc": 2}\n'
