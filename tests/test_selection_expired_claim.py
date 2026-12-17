# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""An expired phase claim is claimed again after its cooldown, and waits inside it."""

from pathlib import Path
from typing import Any

from argus.board.core import ReservationCooldown
from argus.phases.server import select_server_phase
from test_selection_blocked import FakeStore, phase_file
from test_selection_blocked import repo as repo  # noqa: F401

NUMBER = 100090
KEY = f"{NUMBER:06d}"


class ReservingStore(FakeStore):
    """A board double whose reserve takes the phase, or refuses it in cooldown."""

    def __init__(self, cooling: bool) -> None:
        super().__init__(
            {
                KEY: {
                    "machine_id": "machine-2",
                    "status": "expired",
                    "reservation_id": "rsv-old",
                    "generation": 1,
                    "cooldown_until": "2000-01-01T00:00:00Z",
                }
            }
        )
        self.cooling = cooling
        self.reserved: list[str] = []

    def reserve(
        self, number: int, machine_id: str, run_id: str | None = None
    ) -> dict[str, Any]:
        self.reserved.append(f"{number:06d}")
        if self.cooling:
            existing = self.state["phases"][f"{number:06d}"]
            raise ReservationCooldown(number, 60, existing, kind="phase")
        return {
            "phase": KEY,
            "machine_id": machine_id,
            "status": "claimed",
            "reservation_id": "rsv-new",
            "generation": 2,
            "run_id": run_id,
        }


def _select(repo: Path, store: ReservingStore) -> dict[str, Any]:
    return select_server_phase(
        repo, "server-01", store=store, reserve=True, phases=repo / "phases"
    )


def test_an_expired_claim_past_its_cooldown_is_reserved_again(repo: Path) -> None:
    phase_file(repo, NUMBER)
    store = ReservingStore(cooling=False)

    got = _select(repo, store)

    assert got["state"] == "RESERVED", got
    assert store.reserved == [KEY]


def test_an_expired_claim_inside_its_cooldown_waits(repo: Path) -> None:
    phase_file(repo, NUMBER)
    store = ReservingStore(cooling=True)

    got = _select(repo, store)

    assert got["state"] == "WAIT_FOR_CLAIM", got
    assert got["phase"] == KEY
    assert store.reserved == [KEY]
