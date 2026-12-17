# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""`argus --check` fails the report when tmux or PyYAML is missing."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from config_issue_fixture import issue_document
from test_check_pre_run import ROOT, build, check


def _config(tmp_path: Path, exec_dir: Path) -> tuple[Path, Path]:
    """A configuration whose report is healthy: the phases folder is in the checkout.

    The same report with the phases folder outside the checkout exits 1 for that
    reason alone, so the only failing line in a test is the one under test.
    """
    stub = exec_dir / "glide"
    stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    stub.chmod(0o755)
    config, root = build(tmp_path, stub, None)
    document = json.loads(config.read_text(encoding="utf-8"))
    document["phases"]["repo"] = str(root)
    config.write_text(json.dumps(document), encoding="utf-8")
    (root / "plans").mkdir()
    (root / "plans" / "phase-1.md").write_text("# phase\n", encoding="utf-8")
    return config, root


def _set_command(config: Path, name: str, value: str) -> None:
    document = json.loads(config.read_text(encoding="utf-8"))
    document["commands"][name] = value
    config.write_text(json.dumps(document), encoding="utf-8")


def test_missing_tmux_is_reported_and_fails_the_report(
    tmp_path: Path, exec_dir: Path
) -> None:
    config, root = _config(tmp_path, exec_dir)
    _set_command(config, "tmux", str(tmp_path / "no-such-tmux"))
    done = check(config, root)
    assert "tmux: MISSING" in done.stdout, done.stdout + done.stderr
    assert done.returncode != 0, done.stdout + done.stderr


def test_missing_pyyaml_is_reported_and_fails_the_report(
    tmp_path: Path, exec_dir: Path
) -> None:
    # A python that refuses `import yaml` and runs everything else as the test's own.
    wrapper = exec_dir / "python-without-yaml"
    wrapper.write_text(
        '#!/bin/sh\ncase "$*" in *"import yaml"*) exit 1;; esac\n'
        f'exec "{sys.executable}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    config, root = _config(tmp_path, exec_dir)
    _set_command(config, "python", str(wrapper))
    done = check(config, root)
    assert "PyYAML MISSING" in done.stdout, done.stdout + done.stderr
    assert done.returncode != 0, done.stdout + done.stderr


def _report(config: Path, root: Path) -> subprocess.CompletedProcess[str]:
    """`--check` with a bound that lets the self-tests finish on a loaded host."""
    return subprocess.run(
        [str(ROOT / "bin/argus"), "--config", str(config), "--check"],
        cwd=root,
        env={**os.environ, "DISABLE_NOTIFY": "1"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=900,
        check=False,
    )


def _document(config: Path) -> dict[str, Any]:
    return json.loads(config.read_text(encoding="utf-8"))


def _save(config: Path, document: dict[str, Any]) -> None:
    config.write_text(json.dumps(document), encoding="utf-8")


def _logged_python(tmp_path: Path, exec_dir: Path) -> tuple[Path, Path]:
    """A python that records each call's arguments, then runs the real one."""
    log = tmp_path / "python-calls.log"
    wrapper = exec_dir / "python-logged"
    wrapper.write_text(
        f'#!/bin/sh\necho "$*" >> "{log}"\nexec "{sys.executable}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    return wrapper, log


def test_selector_exit_1_with_output_fails_the_report(
    tmp_path: Path, exec_dir: Path
) -> None:
    # The selector exits 1 with nothing printed when nothing is left to run. A
    # crash also exits 1 (Python's uncaught error), and it prints a traceback.
    wrapper = exec_dir / "python-selector-crash"
    wrapper.write_text(
        "#!/bin/sh\n"
        'case "$*" in *next_phase.py*) case "$*" in *--self-test*) ;; '
        '*) echo "Traceback (most recent call last):" >&2; exit 1;; esac;; esac\n'
        f'exec "{sys.executable}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    config, root = _config(tmp_path, exec_dir)
    _set_command(config, "python", str(wrapper))
    done = _report(config, root)
    assert "work source command line: UNEXPECTED" in done.stdout, (
        done.stdout + done.stderr
    )
    assert done.returncode != 0, done.stdout + done.stderr


def test_issue_configuration_runs_both_self_tests(
    tmp_path: Path, exec_dir: Path
) -> None:
    config, root = _config(tmp_path, exec_dir)
    document = _document(config)
    document["driver"]["provider"] = "issues"
    document["board"] = {
        "repo": str(tmp_path),
        "file": "coordination/phases.json",
        "issues-file": "coordination/issues.json",
        "branch": "claims",
        "remote": "origin",
    }
    document["issues"] = issue_document()["issues"]
    document["issues"]["task-dir"] = str(root / "issue-tasks")
    _save(config, document)
    wrapper, log = _logged_python(tmp_path, exec_dir)
    _set_command(config, "python", str(wrapper))
    done = _report(config, root)
    calls = log.read_text(encoding="utf-8") if log.exists() else ""
    assert "next_phase.py --self-test" in calls, done.stdout + done.stderr
    assert "reservations.py self-test" in calls, done.stdout + done.stderr


def test_phase_preflight_refusal_is_reported(tmp_path: Path, exec_dir: Path) -> None:
    # A run_dir template that names no input: the first tick refuses with it.
    config, root = _config(tmp_path, exec_dir)
    pipeline = tmp_path / "pipeline.yaml"
    pipeline.write_text(
        pipeline.read_text(encoding="utf-8").replace("runs/{ticket}", "runs/{nope}"),
        encoding="utf-8",
    )
    done = _report(config, root)
    assert "phase preflight: REFUSED (invalid pipeline configuration" in done.stdout, (
        done.stdout + done.stderr
    )
    assert done.returncode != 0, done.stdout + done.stderr


def test_missing_hermes_fails_the_report_only_when_notifications_are_on(
    tmp_path: Path, exec_dir: Path
) -> None:
    config, root = _config(tmp_path, exec_dir)
    document = _document(config)
    document["notify"] = {
        "profile": "example-profile",
        "channel": "discord:000000000000000000",
        "disabled": False,
    }
    document["commands"]["hermes"] = str(tmp_path / "no-such-hermes")
    _save(config, document)
    on = _report(config, root)
    assert "hermes: MISSING" in on.stdout and on.returncode != 0, on.stdout + on.stderr
    document["notify"]["disabled"] = True
    _save(config, document)
    off = _report(config, root)
    assert "hermes: MISSING" in off.stdout, off.stdout + off.stderr
    # A host whose temporary folder does not run files fails the report for its own
    # reason, so the notifications-off result is compared with the same report
    # with hermes present, not with zero.
    document["commands"]["hermes"] = str(exec_dir / "glide")
    _save(config, document)
    present = _report(config, root)
    assert off.returncode == present.returncode, off.stdout + present.stdout


def test_dry_run_names_the_repair_a_completed_halt_record_launches(
    tmp_path: Path, exec_dir: Path
) -> None:
    # The halt record of a finished run is a repair the tick launches on its own
    # branch. The dry run must say the same, not that it would refuse.
    config, root = _config(tmp_path, exec_dir)
    state = tmp_path / "runs" / "state"
    state.mkdir(parents=True)
    record = {
        "version": 1,
        "phase": "1",
        "phase_file": "plans/phase-1.md",
        "run_dir": str(state / "phase-1"),
        "marker": "halted",
        "reservation_id": "",
        "generation": "",
        "recorded_at": "2026-12-17T00:00:00Z",
        "state": "completed",
        "source": "run-end",
        "rc": 0,
    }
    (state / "halted.json").write_text(json.dumps(record), encoding="utf-8")
    done = subprocess.run(
        [str(ROOT / "bin/argus"), "--config", str(config), "--dry-run"],
        cwd=root,
        env={**os.environ, "DISABLE_NOTIFY": "1"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    out = done.stdout + done.stderr
    assert "would refuse the resume" not in out, out
    assert "continuing on its own branch for the repair" in out, out
