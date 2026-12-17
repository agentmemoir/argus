# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""A gh call that times out ends as a timeout refusal, even when its process
group has already exited by the time the kill runs."""

import subprocess

import pytest

from argus.issues import transport


class _ExitedAtDeadline:
    pid = 4242

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        self._calls = 0

    def communicate(self, timeout: float | None = None) -> tuple[str, str]:
        self._calls += 1
        if self._calls == 1:
            raise subprocess.TimeoutExpired(cmd="gh", timeout=timeout or 0)
        return "", ""


@pytest.mark.parametrize("error", [ProcessLookupError, PermissionError])
def test_kill_after_the_group_exited_is_still_a_timeout(
    monkeypatch: pytest.MonkeyPatch, error: type[OSError]
) -> None:
    monkeypatch.setattr(transport.subprocess, "Popen", _ExitedAtDeadline)

    def gone(_pid: int, _sig: int) -> None:
        raise error(3, "no such process group")

    monkeypatch.setattr(transport.os, "killpg", gone)

    with pytest.raises(transport.IssuesUnavailable) as caught:
        transport.run("gh", ["issue", "list"], 1.0)
    assert caught.value.reason == "timeout", caught.value
