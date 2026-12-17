# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the security findings: machine IDs, tmux quoting, git output, and action pins."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from argus.board.core import ReservationConflict
from argus.gitsync import git as gitmod

ROOT = Path(__file__).resolve().parents[1]
DRIVER_DIR = ROOT / "src/argus/driver"
MACHINE = "machine-sentinel-7f3a"
CANARY = "credential-sentinel-9c21"


def test_reservation_conflict_message_omits_machine_id() -> None:
    exc = ReservationConflict("100020", {"machine_id": MACHINE, "status": "active"})
    assert MACHINE not in str(exc)


def test_fence_refusal_does_not_echo_the_board_reply(tmp_path: Path) -> None:
    reply = json.dumps(
        {
            "state": "WAIT_FOR_CLAIM",
            "phase": 100020,
            "owner": MACHINE,
            "status": "active",
            "error": f"phase 100020 is unavailable (owner={MACHINE}, status=active)",
        }
    )
    script = (
        "set -u\n"
        f"PYTHON={sys.executable!r}; RUN_DIR={str(tmp_path)!r}; ARGUS_CONFIG_ARGS=()\n"
        f". {str(DRIVER_DIR / 'lib-driver-fence.sh')!r}\n"
        "resume_fence_reserve 100020 || true\n"
        'printf "%s" "$RESUME_REFUSAL"\n'
    )
    env = dict(os.environ, DRIVER_STUB_BOARD_REPLY=reply)
    proc = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, env=env, check=False
    )
    assert proc.returncode == 0, proc.stderr
    assert MACHINE not in proc.stdout
    assert "phase 100020" in proc.stdout


def test_tmux_launch_quotes_session_name(tmp_path: Path) -> None:
    injected = tmp_path / "injected"
    seen = tmp_path / "seen"
    launch_file = tmp_path / "launch"
    session = f"x'; touch '{injected}'; echo '"
    script = f"""
set -u
SESSION={session!r}; number=100020; rel=phase; SELF={str(DRIVER_DIR / "phase-driver.sh")!r}
REPO={str(tmp_path)!r}; RUN_DIR={str(tmp_path)!r}; CURRENT={str(tmp_path / "current")!r}
ARGUS_CONFIG_ARGS=(); reservation_id=""; reservation_generation=""; RESUME_MODE=0
work_kind=phase; _DRIVE_RC=0
. {str(DRIVER_DIR / "lib-driver-launch.sh")!r}
tmux_session_ensure() {{ return 0; }}
tmux_set_title() {{ :; }}
tmux_phase_window_select() {{ :; }}
group_record() {{ :; }}
log() {{ :; }}
notify() {{ :; }}
tmux_phase_window_open() {{ printf '%s' "$1" > {str(launch_file)!r}; }}
_drive_launch
"""
    proc = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stderr
    # The launch string runs under sh; a shell function stands in for bash so
    # that the environment it receives is recorded without an executable file.
    recorder = f"bash() {{ printf '%s' \"$CLIO_TMUX_SESSION\" > '{seen}'; }}; "
    subprocess.run(["sh", "-c", recorder + launch_file.read_text()], check=False)
    assert not injected.exists()
    assert seen.read_text() == session


def test_pipe_pane_log_path_with_quote_is_a_valid_command(tmp_path: Path) -> None:
    logdir = tmp_path / "it's"
    logdir.mkdir()
    logfile = logdir / "session.log"
    captured = tmp_path / "cmd"
    script = f"""
set -u
SESSION=s; TMUX_PHASE_WINDOW=phase; REPO={str(tmp_path)!r}
. {str(DRIVER_DIR / "phase-tmux.sh")!r}
TMUX_BIN=faketmux
faketmux() {{ if [ "$1" = pipe-pane ]; then printf '%s' "$5" > {str(captured)!r}; fi; return 0; }}
tmux_window_id() {{ printf '@1'; }}
tmux_phase_window_open "true" {str(logfile)!r}
"""
    proc = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stderr
    cmd = captured.read_text()
    subprocess.run(["sh", "-c", cmd], input="hello\n", text=True, check=True)
    assert logfile.read_text() == "hello\n"


def test_git_stderr_and_failed_stdout_drop_credential_urls(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_run(
        args: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        text = f"fatal: unable to access 'https://ci:{CANARY}@example.invalid/r.git/'"
        return subprocess.CompletedProcess(args, 1, text, text)

    monkeypatch.setattr(gitmod.subprocess, "run", fake_run)
    monkeypatch.setattr(gitmod, "git_binary", lambda: "git")
    rc, out, err = gitmod.git(tmp_path, "fetch")
    assert rc == 1
    assert CANARY not in out
    assert CANARY not in err
    assert "example.invalid" in err


def test_workflow_actions_are_pinned_to_commit_shas() -> None:
    uses = re.compile(r"^\s*-?\s*uses:\s*(\S+)", re.MULTILINE)
    unpinned: list[str] = []
    for workflow in sorted((ROOT / ".github/workflows").glob("*.yml")):
        for ref in uses.findall(workflow.read_text(encoding="utf-8")):
            if ref.startswith("./"):
                continue
            version = ref.partition("@")[2]
            if not re.fullmatch(r"[0-9a-f]{40}", version):
                unpinned.append(f"{workflow.name}: {ref}")
    assert unpinned == []
