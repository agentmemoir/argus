# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The author guard compares one author across the search and view spellings.

`gh search issues` spells a GitHub App `NAME[bot]`; `gh issue view` spells the
same App `app/NAME`. The guard must see one author there and still refuse a
real author change.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from argus import conventions
from argus.issues.client import IssueClient
from argus.issues.transport import IssuesUnavailable
from issues_fixture import fake_gh, fixture_update, issue, settings

NUMBER = 100001


@pytest.fixture
def repo(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[Path]:
    binary = fake_gh(tmp_path, [issue(NUMBER)], add_cleanup=request.addfinalizer)
    previous = conventions.override(settings(tmp_path, binary))
    yield tmp_path
    conventions.configure(previous)


def snapshot(repo: Path, search_login: str, view_login: str, *, bot: bool) -> Any:
    """Return the view of one issue whose two reads name the given logins."""
    searched = issue(NUMBER, author={"login": search_login, "is_bot": False})
    viewed = issue(NUMBER, author={"login": view_login, "is_bot": bot})
    fixture_update(repo, rows=[searched], views={str(NUMBER): viewed})
    client = IssueClient()
    return client.view(NUMBER, client.search("newest")[0])


def test_one_app_in_both_spellings_is_one_author(repo: Path) -> None:
    merged = snapshot(repo, "github-actions[bot]", "app/github-actions", bot=True)
    assert merged["author"]["login"] == "app/github-actions"


@pytest.mark.parametrize(
    ("search_login", "view_login", "bot"),
    [
        ("github-actions[bot]", "app/dependabot", True),
        ("github-actions[bot]", "app/github-actions-extra", True),
        ("github-actions[bot]", "github-actions", False),
        ("github-actions", "app/github-actions", True),
        ("maintainer", "someone-else", False),
    ],
)
def test_a_different_author_is_still_refused(
    repo: Path, search_login: str, view_login: str, bot: bool
) -> None:
    with pytest.raises(IssuesUnavailable) as raised:
        snapshot(repo, search_login, view_login, bot=bot)
    assert raised.value.reason == "changed_author"
