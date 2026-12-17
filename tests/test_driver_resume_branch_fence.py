# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A resume stops when the branch cut's fence refuses, and launches nothing.

``gitsync --mode branch`` proves the board fence before the cut. The resume
read any failure of it as a branch repair and went on to launch, so a fence
refusal resumed the phase anyway. A refusal must stop the resume; any other
branch failure stays a repair.
"""

from pathlib import Path

import pytest

from driver_maintenance_support import shell

DRIVER = Path(__file__).resolve().parents[1] / "src/argus/driver"

RESUME_BRANCH = """
group_take_declared() { return 0; }
group_active() { return 1; }
phases_dir() { printf phases; }
branch_state_line() { printf 'branch line'; }
python_gitsync() {
  case "$1" in
    */gitsync/main.py) printf '%s' "$BRANCH_OUT"; return "$BRANCH_RC" ;;
    *) "$TEST_PYTHON" "$@" ;;
  esac
}
PYTHON=python_gitsync
RESUME_REFUSAL=""
rc=0; _drive_resume_branch 100020 phases/phase-100020-cut.md || rc=$?
printf 'rc=%s refusal=%s\\n' "$rc" "$RESUME_REFUSAL"
"""


@pytest.mark.parametrize("state", ["FENCED", "COORDINATION_UNAVAILABLE"])
def test_a_fence_refusal_at_the_resume_branch_cut_stops_the_resume(
    tmp_path: Path, state: str
) -> None:
    out = f'{{"ok": false, "mode": "branch", "state": "{state}", "phase": "100020"}}'
    output = shell(tmp_path, f"BRANCH_OUT='{out}'; BRANCH_RC=1\n" + RESUME_BRANCH)
    assert "rc=1" in output
    assert f"the {state} fence refused the branch cut" in output
    events = tmp_path / "events"
    assert not events.exists() or "continuing on" not in events.read_text()


def test_a_resume_branch_failure_that_is_not_a_fence_never_launches(
    tmp_path: Path,
) -> None:
    out = '{"ok": false, "mode": "branch", "state": "BLOCKED"}'
    output = shell(tmp_path, f"BRANCH_OUT='{out}'; BRANCH_RC=1\n" + RESUME_BRANCH)
    assert "rc=1 refusal=could not put phase" in output, output
    assert "continuing on" not in (tmp_path / "events").read_text()


def test_an_issue_resume_branch_failure_halts_as_a_launch_fault(
    tmp_path: Path,
) -> None:
    out = '{"ok": false, "mode": "branch", "state": "BLOCKED"}'
    setup = '. "$TEST_DRIVER/lib-driver-halt-record.sh"; RESUME_RUN_DIR="$RUN_DIR"\n'
    body = f"work_kind=issue; BRANCH_OUT='{out}'; BRANCH_RC=1\n"
    output = shell(tmp_path, setup + body + RESUME_BRANCH)
    assert "rc=1 refusal=\n" in output
    events = (tmp_path / "events").read_text()
    assert "continuing on" not in events
    assert "launch-fault: issue 100020 attempt 1" in events
    halt = (tmp_path / "halted").read_text()
    assert halt.startswith("launch fault: issue 100020 attempt 1")


def test_an_issue_resume_halt_keeps_the_branch_exit_code_and_cause(
    tmp_path: Path,
) -> None:
    reason = "checkout is on issue/334-x with 1 uncommitted path(s)"
    out = (
        '{"ok": false, "mode": "branch", "repos": [{"repo": "clio", "ok": false, '
        f'"blockers": ["{reason}"]}}], "summary": "branch sync BLOCKED: {reason}"}}'
    )
    setup = '. "$TEST_DRIVER/lib-driver-halt-record.sh"; RESUME_RUN_DIR="$RUN_DIR"\n'
    body = f"work_kind=issue; BRANCH_OUT='{out}'; BRANCH_RC=3\n"
    shell(tmp_path, setup + body + RESUME_BRANCH)
    halt = (tmp_path / "halted").read_text()
    assert "rc=3 state=BLOCKED" in halt, halt
    assert reason in (tmp_path / "halted.json").read_text()


def test_the_resume_fences_and_claims_before_it_cuts_a_branch() -> None:
    """The branch step proves the fence, so the fence must be down first.

    Cut before ``resume_fence``, the step read the halted run's expired
    reservation file and refused a resume that would renew or reserve.
    """
    text = (DRIVER / "lib-driver-resume.sh").read_text()
    body = text.split("_drive_resume() {", 1)[1]
    claim_at = body.index('record_claim_fence "$number"')
    cut_at = body.index('_drive_resume_branch "$number" "$rel"')
    assert claim_at < cut_at
