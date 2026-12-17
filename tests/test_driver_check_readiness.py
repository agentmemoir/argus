# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""`argus --check` fails the report when tmux or PyYAML is missing."""

import json
import sys
from pathlib import Path

from test_check_pre_run import build, check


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
