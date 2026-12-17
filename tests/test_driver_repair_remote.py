# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""The repair round finds, fetches and pushes its branch through the checkout's own remote."""

import subprocess
from pathlib import Path

from driver_maintenance_support import shell


def _git(*args: str, cwd: Path | None = None) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def test_repair_reads_fetches_and_pushes_through_a_remote_not_named_origin(
    tmp_path: Path,
) -> None:
    origin, seed, repo = tmp_path / "origin.git", tmp_path / "seed", tmp_path / "repo"
    _git("init", "-q", "--bare", "-b", "main", str(origin))
    _git("init", "-q", "-b", "main", str(seed))
    _git("config", "user.name", "argus-test", cwd=seed)
    _git("config", "user.email", "argus-test@example.com", cwd=seed)
    (seed / "app.txt").write_text("one\n")
    (seed / ".gitignore").write_text("/state\n")
    _git("add", "app.txt", ".gitignore", cwd=seed)
    _git("commit", "-q", "-m", "init", cwd=seed)
    _git("push", "-q", str(origin), "main", "HEAD:refs/heads/feature/fixture", cwd=seed)
    _git("clone", "-q", "-o", "upstream", str(origin), str(repo))
    (repo / "state/runs/.driver").mkdir(parents=True)
    head = _git("rev-parse", "HEAD", cwd=seed)
    out = shell(
        tmp_path,
        f"""
REPO="$TEST_ROOT/repo"; WF="$REPO/state/runs"; RUN_DIR="$WF/.driver"; CMD_GIT=git
notify() {{ log "NOTIFY $*"; }}
echo "REMOTE_HEAD=$(repair_remote_head feature/fixture)"
repair_pushed "$REPO" "{head}" && echo PUSHED
repair_worktree_add 7 feature/fixture && echo ADDED
repair_worktree_prune
""",
    )
    assert f"REMOTE_HEAD={head}" in out.splitlines(), out
    assert "PUSHED" in out.splitlines(), out
    assert "ADDED" in out.splitlines(), out
