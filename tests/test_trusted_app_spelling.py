# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A trusted App matches in either login spelling, and nothing else matches.

`gh search issues` spells a GitHub App `NAME[bot]`; `gh issue view` spells it
`app/NAME`. A host may write either spelling in `issues.trusted-apps`, and a
read in either spelling must meet the same trust decision.
"""

from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from argus import conventions
from argus.issues.client import IssueClient
from argus.issues.filter import eligible
from argus.issues.trust import Trust
from issues_fixture import GROUPS, fake_gh, issue, settings

APP_SPELLINGS = ["github-actions[bot]", "app/github-actions"]


@pytest.fixture
def repo(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[Path]:
    binary = fake_gh(tmp_path, [issue()], add_cleanup=request.addfinalizer)
    previous = conventions.override(settings(tmp_path, binary))
    yield tmp_path
    conventions.configure(previous)


def bot_issue(login: str) -> dict[str, Any]:
    return issue(authorAssociation="NONE", author={"login": login, "is_bot": True})


def trusting(repo: Path, apps: list[str]) -> Trust:
    conventions.override({"issues.trusted-apps": apps})
    return Trust(repo, IssueClient())


@pytest.mark.parametrize("configured", APP_SPELLINGS)
@pytest.mark.parametrize("login", APP_SPELLINGS)
def test_either_spelling_matches_either_configured_spelling(
    repo: Path, configured: str, login: str
) -> None:
    assert trusting(repo, [configured]).allows(bot_issue(login))


def test_a_configured_app_admits_a_viewed_issue_through_eligibility(
    repo: Path,
) -> None:
    trust = trusting(repo, ["github-actions[bot]"])
    skipped: Counter[str] = Counter()
    row = bot_issue("app/github-actions")
    row["isPullRequest"] = False
    assert eligible(row, trust, GROUPS, ["difficulty:easy"], skipped)
    assert skipped["untrusted_author"] == 0


@pytest.mark.parametrize("configured", APP_SPELLINGS)
@pytest.mark.parametrize(
    "login",
    [
        "github-actions",
        "app/dependabot",
        "dependabot[bot]",
        "app/github-actions-extra",
        "app/github-actions[bot]",
        "xapp/github-actions",
        "app/app/github-actions",
        "APP/github-actions",
        "github-actions[bot]x",
        "xgithub-actions[bot]",
        "[bot]",
        "app/",
    ],
)
def test_nothing_else_matches_a_configured_app(
    repo: Path, configured: str, login: str
) -> None:
    assert not trusting(repo, [configured]).allows(bot_issue(login))


def test_a_person_with_the_app_name_is_not_trusted_as_the_app(repo: Path) -> None:
    person = issue(
        authorAssociation="NONE", author={"login": "github-actions", "is_bot": False}
    )
    assert not trusting(repo, ["github-actions[bot]"]).allows(person)
    assert not trusting(repo, ["app/github-actions"]).allows(person)


def test_an_unlisted_app_stays_untrusted_in_both_spellings(repo: Path) -> None:
    trust = trusting(repo, [])
    assert not any(trust.allows(bot_issue(name)) for name in APP_SPELLINGS)


@pytest.mark.parametrize("configured", APP_SPELLINGS)
def test_comment_trust_apps_take_either_spelling(repo: Path, configured: str) -> None:
    conventions.override(
        {"issues.trusted-apps": [], "issues.comment-trust": {"apps": [configured]}}
    )
    trust = Trust(repo, IssueClient())
    assert all(trust.allows(bot_issue(n), comment=True) for n in APP_SPELLINGS)
    assert not trust.allows(bot_issue("app/dependabot"), comment=True)
    assert not trust.allows(bot_issue("app/github-actions"))
