# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""An issue takeover moves the frozen task snapshot to the new reservation."""

import pytest

from argus import conventions
from argus.board.cli import main
from argus.board.files import load_reservation_file, reservation_file
from argus.issues.claims import snapshot
from test_issue_publication_fixture import Publication
from test_issue_publication_fixture import (
    publication_fixture as publication_fixture,  # noqa: F401
)

NUMBER = 100002


def _no_config_file(*_args: object, **_kwargs: object) -> None:
    return None


def test_takeover_moves_the_snapshot_to_the_new_reservation(
    publication: Publication, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The fixture's settings stand in for a config file, as in the scan tests.
    monkeypatch.setattr(conventions, "configure_from_file", _no_config_file)
    old, task = publication.claim(NUMBER)

    code = main(
        [
            "takeover",
            "--issues",
            "--phase",
            str(NUMBER),
            "--machine-id",
            "worker-two",
            "--expected-reservation-id",
            old["reservation_id"],
            "--expected-generation",
            str(old["generation"]),
            "--confirm",
        ]
    )

    assert code == 0
    new = load_reservation_file(
        reservation_file(publication.root, NUMBER, kind="issue")
    )
    assert new is not None
    assert new["reservation_id"] != old["reservation_id"]
    assert snapshot(publication.root, NUMBER, new) == task.resolve()
