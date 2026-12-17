# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Reading a remote-tracking branch through the checkout's default remote."""

from pathlib import Path

from argus.gitsync.git import default_remote, git


def remote_tip(repo: str | Path, branch: str) -> tuple[int, str, str]:
    """rev-parse of refs/remotes/<default remote>/<branch>, as git reports it.

    A checkout with no default remote cannot read the ref, so the read fails.
    """
    remote = default_remote(repo)
    if remote is None:
        return 1, "", "the checkout has no default remote"
    return git(repo, "rev-parse", "--verify", f"refs/remotes/{remote}/{branch}")
