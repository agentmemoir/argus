# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Render a claimed issue's task file again with the first-selection renderer."""

from pathlib import Path

from argus import conventions
from argus.issues.claims import frozen_task, refresh_digest
from argus.issues.client import IssueClient
from argus.issues.filter import label_names
from argus.issues.task import render, write
from argus.issues.transport import IssuesUnavailable
from argus.issues.trust import Trust


def rerender_task(repo: str | Path, number: int) -> Path:
    """Write the claim's frozen task file again, and return its path.

    The file goes back to the path its snapshot names, so the claim keeps the
    branch it was given at selection. The snapshot takes the new digest.
    """
    root = Path(repo).resolve()
    path = frozen_task(root, number)
    if path is None:
        raise IssuesUnavailable("snapshot", "the claim has no frozen task snapshot")
    client = IssueClient()
    detail = client.view(number)
    matched = label_names(detail).intersection(
        conventions.setting("issues.difficulty-order")
    )
    if len(matched) != 1:
        raise IssuesUnavailable(
            "configuration", "difficulty must match one ordering label"
        )
    detail["difficulty"] = next(iter(matched))
    write(
        path,
        render(
            detail,
            client,
            Trust(root, client),
            conventions.setting("issues.label-groups"),
            conventions.setting("issues.preference"),
        ),
    )
    refresh_digest(root, number, path)
    return path
