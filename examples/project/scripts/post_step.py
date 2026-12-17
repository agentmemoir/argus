# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Example post_step hook for an issue pipeline.

glide runs this from the repository root after each step, with GLIDE_RUN_DIR
set. It runs the checkpoint mode, then merges the base into the checked-out
issue branch with base-sync, then runs the open-pr mode with the run's pull
request body. It exits 1 when a mode refuses or degrades, or when base-sync
leaves a text conflict or fails, so glide, which gates post_step, does not
record the step as complete.

When the run folder holds no-change.txt, the step passes only when the branch has
no commit past the base and the tree is clean. It then opens no pull request.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

GITSYNC = [sys.executable, "-m", "argus.gitsync.main", "--kind", "issue"]
BASE_SYNC = [sys.executable, "-m", "argus.gitsync.base_sync_cli"]


def config_args() -> list[str]:
    """The configuration file the driver loaded, so every mode reads the same one."""
    config = os.environ.get("ARGUS_CONFIG_FILE", "")
    return ["--config", config] if config else []


def run_mode(args: list[str]) -> bool:
    """Run one gitsync mode; True only when it passed with no warning."""
    proc = subprocess.run(
        [*GITSYNC, *config_args(), *args], capture_output=True, text=True, check=False
    )
    print(proc.stdout.strip() or proc.stderr.strip())
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return False
    return proc.returncode == 0 and result.get("ok") is True and "warning" not in result


def run_base_sync() -> bool:
    """Merge the base into the checked-out branch; True only when it is clean.

    Exit 0 means no conflict or a clean merge that was pushed. Exit 3 means a
    text conflict is left in progress, and that is not a pass.
    """
    rc, branch = git_out("symbolic-ref", "--short", "HEAD")
    if rc != 0 or not branch:
        print("base-sync: no branch is checked out, so nothing was merged")
        return False
    proc = subprocess.run(
        [*BASE_SYNC, *config_args(), "--repo", ".", "--pr-branch", branch],
        capture_output=True,
        text=True,
        check=False,
    )
    print(proc.stdout.strip() or proc.stderr.strip())
    return proc.returncode == 0


NO_CHANGE_FILE = "no-change.txt"


def git_binary() -> str:
    """The git command the driver's configuration names, passed as ARGUS_GIT."""
    return os.environ.get("ARGUS_GIT", "git")


def git_out(*args: str) -> tuple[int, str]:
    """Run one git command; return its exit code and its trimmed stdout.

    A git that cannot run exits 1 with no output, so the check refuses.
    """
    try:
        proc = subprocess.run(
            [git_binary(), *args], capture_output=True, text=True, check=False
        )
    except OSError:
        return 1, ""
    return proc.returncode, proc.stdout.strip()


def default_remote() -> str | None:
    """The remote this checkout fetches from by default, chosen as argus chooses it.

    The checked-out branch's upstream remote comes first, then origin, then the
    only remote. Several remotes with none of those give no answer.
    """
    rc, up = git_out(
        "rev-parse", "-q", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"
    )
    if rc == 0 and up:
        return up.split("/", 1)[0]
    rc, out = git_out("remote")
    names = out.split() if rc == 0 else []
    if "origin" in names:
        return "origin"
    return names[0] if len(names) == 1 else None


def default_remote_head() -> tuple[int, str]:
    """The default remote's HEAD branch, as "<remote>/<branch>"."""
    remote = default_remote()
    if remote is None:
        return 1, ""
    return git_out("symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD")


def no_change_verified() -> bool:
    """True only when the branch has no commit past the base and the tree is clean.

    The agent's claim is not trusted. This reads the commit count and the tree.
    """
    rc, base = default_remote_head()
    if rc != 0 or not base:
        print("no-change: the base branch is unknown, so the ending is refused")
        return False
    rc, ahead = git_out("rev-list", "--count", f"{base}..HEAD")
    if rc != 0 or ahead != "0":
        print(
            f"no-change: the branch has commits past {base}, so the ending is refused"
        )
        return False
    rc, dirty = git_out("status", "--porcelain")
    if rc != 0 or dirty:
        print("no-change: the tree is not clean, so the ending is refused")
        return False
    print(
        "no-change: no commit past the base and a clean tree; no pull request is opened"
    )
    return True


def main() -> int:
    run_dir = os.environ["GLIDE_RUN_DIR"]
    # A no-change ending is checked first: checkpoint would commit leftovers, and
    # base-sync would merge the base into the branch.
    if Path(run_dir, NO_CHANGE_FILE).exists():
        return 0 if no_change_verified() else 1
    # The base is merged before the pull request is opened (belief 10).
    ok = (
        run_mode(["--mode", "checkpoint"])
        and run_base_sync()
        and run_mode(["--mode", "open-pr", "--body-file", f"{run_dir}/pr-body.md"])
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
