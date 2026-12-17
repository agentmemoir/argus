# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A checkout whose remote is not named origin is read and written through its own remote,
and every git call runs through the configured commands.git."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

from argus import conventions
from argus.gitsync import base_sync as bs
from argus.gitsync.git import default_remote, integration_branch
from argus.gitsync.issue_paths import issue_branch
from argus.gitsync.open_pr_ready import unpushed_refusal
from argus.issues.completed_run import checked_no_change_reason

TASK = "issue-248-remote-name.md"
BRANCH = "feature/remote-name"
POST_STEP = (
    Path(__file__).resolve().parents[1] / "examples/project/scripts/post_step.py"
)


def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _identity(repo: Path) -> None:
    _git(repo, "config", "user.name", "argus-test")
    _git(repo, "config", "user.email", "argus-test@example.com")


def _commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text)
    _git(repo, "add", name)
    _git(repo, "commit", "--quiet", "-m", f"change {name}")


@pytest.fixture
def clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """A checkout whose only remote is named upstream, not origin."""
    origin = tmp_path / "origin.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True
    )
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    _identity(seed)
    _commit(seed, "app.txt", "one\n")
    _git(seed, "push", "-q", str(origin), "main")
    work = tmp_path / "work"
    subprocess.run(
        ["git", "clone", "-q", "-o", "upstream", str(origin), str(work)], check=True
    )
    _identity(work)
    monkeypatch.setattr(
        conventions, "_settings", {"commands.git": "git", "commands.gh": "gh"}
    )
    return {"origin": origin, "seed": seed, "work": work, "root": tmp_path}


def test_the_default_remote_is_the_only_remote_whatever_it_is_named(
    clone: dict[str, Path],
) -> None:
    assert default_remote(clone["work"]) == "upstream"


def test_the_default_remote_is_none_when_it_cannot_be_told(
    clone: dict[str, Path],
) -> None:
    work = clone["work"]
    _git(work, "remote", "add", "mirror", str(clone["origin"]))
    _git(work, "checkout", "-q", "--detach")
    assert default_remote(work) is None


def test_the_integration_branch_is_read_from_the_remote_head(
    clone: dict[str, Path],
) -> None:
    assert integration_branch(clone["work"]) == "main"


def test_base_sync_merges_and_pushes_through_the_upstream_remote(
    clone: dict[str, Path],
) -> None:
    work = clone["work"]
    _git(work, "checkout", "-q", "-b", BRANCH)
    _commit(work, "feature.txt", "feature\n")
    _git(work, "push", "-q", "-u", "upstream", BRANCH)
    _commit(clone["seed"], "base.txt", "base moved\n")
    _git(clone["seed"], "push", "-q", str(clone["origin"]), "main")
    result = bs.base_sync(work, BRANCH)
    assert result["state"] == bs.MERGED, result
    assert bs.report_lines(result)[0].startswith("base-sync: merged upstream/main "), (
        result
    )
    assert _git(clone["origin"], "rev-parse", f"refs/heads/{BRANCH}") == _git(
        work, "rev-parse", "HEAD"
    )


def test_open_pr_refuses_a_branch_the_upstream_remote_does_not_have(
    clone: dict[str, Path],
) -> None:
    work = clone["work"]
    _git(work, "checkout", "-q", "-b", BRANCH)
    _commit(work, "feature.txt", "feature\n")
    reason = unpushed_refusal(work, BRANCH)
    assert reason is not None
    assert f"upstream/{BRANCH}" in reason, reason


def test_a_no_change_reason_reads_the_base_from_the_upstream_remote(
    clone: dict[str, Path],
) -> None:
    work = clone["work"]
    branch = issue_branch(248, TASK)
    _git(work, "checkout", "-q", "-b", branch)
    run_dir = clone["root"] / "run"
    run_dir.mkdir()
    (run_dir / "no-change.txt").write_text("The issue is already fixed.\n")
    assert (
        checked_no_change_reason(work, run_dir, 248, TASK)
        == "The issue is already fixed."
    )


def test_a_no_change_reason_is_refused_when_the_configured_git_cannot_run(
    clone: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    work = clone["work"]
    branch = issue_branch(248, TASK)
    _git(work, "checkout", "-q", "-b", branch)
    run_dir = clone["root"] / "run"
    run_dir.mkdir()
    (run_dir / "no-change.txt").write_text("The issue is already fixed.\n")
    monkeypatch.setattr(
        conventions,
        "_settings",
        {"commands.git": str(clone["root"] / "no-git")},
    )
    assert checked_no_change_reason(work, run_dir, 248, TASK) == ""


def test_the_example_post_step_reads_the_upstream_remote_and_configured_git(
    clone: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = importlib.util.spec_from_file_location("post_step_example", POST_STEP)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.chdir(clone["work"])
    assert module.no_change_verified() is True
    monkeypatch.setenv("ARGUS_GIT", str(clone["root"] / "no-git"))
    assert module.no_change_verified() is False
