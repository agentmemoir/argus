# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The board scan reads issue run folders, so abandon can park an issue with no live claim."""

from argus import conventions
from argus.board.scan import scan_claims
from test_issue_publication_fixture import Publication
from test_issue_publication_fixture import (
    publication_fixture as publication_fixture,  # noqa: F401
)


def test_scan_reports_an_issue_run_folder_with_no_claim(
    publication: Publication,
) -> None:
    run = conventions.runs_dir(publication.root) / "issue-000295"
    run.mkdir(parents=True)
    (run / "run.json").write_text('{"state": "running"}\n', encoding="utf-8")

    result = scan_claims(
        publication.root, publication.store, phase=295, machine_id="worker-one"
    )

    assert result["phases"] == [
        {"phase": "000295", "machine_id": None, "status": None, "reason": "no_claim"}
    ]


def test_scan_skips_a_completed_issue_run_folder(publication: Publication) -> None:
    run = conventions.runs_dir(publication.root) / "issue-000296"
    run.mkdir(parents=True)
    (run / "run.json").write_text('{"state": "completed"}\n', encoding="utf-8")

    result = scan_claims(publication.root, publication.store, phase=296)

    assert result["phases"] == []
