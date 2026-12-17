# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Timing, limit, and geometry values that would stall or busy-loop the driver are refused."""

import copy
import json
from pathlib import Path

import pytest

from argus.config import cli as cfgmod
from argus.config.errors import ConfigError
from config_fixture import BASE, write


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("driver.stale-after", 0),
        ("driver.outage-stale", 0),
        ("driver.quiet-minutes", -1),
        ("driver.keep-logs-days", 0),
        ("driver.merge-check-max", 0),
        ("tmux.width", 0),
        ("tmux.height", -5),
        ("tmux.refresh", 0),
    ],
)
def test_zero_or_negative_value_is_refused_by_name(
    tmp_path: Path, key: str, value: int
) -> None:
    document = copy.deepcopy(BASE)
    section, name = key.split(".")
    document[section][name] = value
    with pytest.raises(ConfigError, match=key):
        cfgmod.load(str(write(str(tmp_path), json.dumps(document))))


def test_least_values_are_accepted(tmp_path: Path) -> None:
    document = copy.deepcopy(BASE)
    document["driver"].update(
        {"stale-after": 1, "quiet-minutes": 0, "merge-check-max": 1}
    )
    document["tmux"].update({"width": 1, "height": 1, "refresh": 1})
    config = cfgmod.load(str(write(str(tmp_path), json.dumps(document))))
    assert config.get("driver.quiet-minutes") == 0
    assert config.get("tmux.refresh") == 1


@pytest.mark.parametrize("state", [".", ".."])
def test_driver_state_refuses_the_dot_folder_names(tmp_path: Path, state: str) -> None:
    document = copy.deepcopy(BASE)
    document["driver"]["state"] = state
    with pytest.raises(ConfigError, match="driver.state"):
        cfgmod.load(str(write(str(tmp_path), json.dumps(document))))
