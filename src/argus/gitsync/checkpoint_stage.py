# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Stage a checkout's tracked modifications for a checkpoint, and name what it holds back."""

from pathlib import Path

from argus.gitsync.git import git


def _names(out: str) -> list[str]:
    return [name for name in out.split("\0") if name]


def stage_tracked_changes(root: Path) -> tuple[int, list[str]]:
    """Stage the unstaged edits of tracked files; return git's exit code and the held paths.

    Decision (2026-12-17), PHILOSOPHY.md hard line 4: a checkpoint hands off tracked
    modifications only. Held back and named: untracked files git does not ignore, and
    tracked files deleted in the checkout without a staged deletion, since a deletion
    handed off without its replacement would remove a file from the branch. Changes
    the caller already staged stay staged, so they go with the commit.
    """
    rc, modified, _ = git(root, "diff", "--name-only", "--diff-filter=M", "-z")
    if rc:
        return rc, []
    edited = _names(modified)
    if edited:
        rc, _, _ = git(root, "add", "--", *(f":(literal){name}" for name in edited))
        if rc:
            return rc, []
    rc, deleted, _ = git(root, "diff", "--name-only", "--diff-filter=D", "-z")
    if rc:
        return rc, []
    rc, untracked, _ = git(root, "ls-files", "-z", "--others", "--exclude-standard")
    if rc:
        return rc, []
    return 0, sorted(set(_names(deleted)) | set(_names(untracked)))
