# Copyright 2026 Agent Memoir (https://agentmemoir.com/)
# SPDX-License-Identifier: Apache-2.0
"""Issue selection: trust, labels, ordering, evidence, then a fenced claim."""

import sys
from pathlib import Path
from typing import Any

from argus import conventions
from argus.board.reservations import (
    CoordinationError,
    CoordinationUnavailable,
    ReservationConflict,
    ReservationCooldown,
    ReservationStore,
)
from argus.issues import claims
from argus.issues.branches import fresh_task_path
from argus.issues.client import IssueClient
from argus.issues.completed_run import finished_unchecked
from argus.issues.evidence import Evidence, escalated, left_out, signals
from argus.issues.filter import eligible, label_claimed
from argus.issues.leftover import release_closed
from argus.issues.no_change import spent
from argus.issues.order import PREFERENCES, ordering
from argus.issues.owned import fresh_start, tick_pull_requests
from argus.issues.report import _Reports, skip_counts
from argus.issues.task import render, task_directory, task_path, write
from argus.issues.transport import IssuesUnavailable
from argus.issues.trust import Trust
from argus.phases.runstate import run_failed
from argus.select.work_source import WorkSource


class IssuesSource(_Reports, WorkSource):
    name = "issues"

    def __init__(self, repo: str | Path, setting: str | Path | None = None) -> None:  # noqa: ARG002 - registry constructor contract
        self.repo = Path(repo).resolve()
        try:
            self.preference = conventions.setting("issues.preference")
            self.groups = conventions.setting("issues.label-groups")
            self.difficulty = conventions.setting("issues.difficulty-order")
            self.claim_label = conventions.setting("issues.claim-label")
            if (
                conventions.setting("board.repo", None) is None
                or conventions.setting("board.issues-file", None) is None
            ):
                raise ValueError(
                    "issue source requires board.repo and board.issues-file"
                )
        except ValueError as exc:
            raise IssuesUnavailable("configuration", str(exc)) from exc
        if self.preference not in PREFERENCES:
            raise IssuesUnavailable(
                "configuration",
                "unknown issues.preference; known preferences: "
                + ", ".join(PREFERENCES),
            )
        if self.preference in {"category", "search"} and not conventions.setting(
            f"issues.{self.preference}", None
        ):
            raise IssuesUnavailable(
                "configuration", f"issues.{self.preference} is required"
            )
        self.directory = task_directory(self.repo)
        self.client = IssueClient()
        self.trust = Trust(self.repo, self.client)
        self.skipped = skip_counts(self.groups)
        self.rows: list[dict[str, Any]] | None = None
        self.details: dict[int, dict[str, Any]] = {}
        self.records: dict[str, Any] = {}
        self.store: Any = None
        self.truncated = False
        self.notices: list[dict[str, str]] = []
        self.evidence = Evidence(self.client)

    def _load(
        self, *, reserve: bool = False, store: Any = None, listing: bool = True
    ) -> None:
        if self.rows is not None:
            return
        if self.store is None:
            self.store = store or ReservationStore(self.repo, issues=True)
            try:
                state, _ = self.store.read()
            except CoordinationUnavailable:
                if not reserve:
                    raise
                self.store.migrate_board()
                state, _ = self.store.read()
            self.records = state["phases"]
        if not listing:
            return
        rows = self.client.search(self.preference)
        self.truncated = len(rows) == conventions.setting("issues.list-limit", 200)
        filtered = [
            row
            for row in rows
            if eligible(
                row,
                self.trust,
                self.groups,
                self.difficulty,
                self.skipped,
                conventions.setting("issues.category", None),
            )
        ]
        self.rows = ordering(filtered, self.preference, self.difficulty)

    def _detail(self, row: dict[str, Any]) -> dict[str, Any]:
        number = row["number"]
        if number not in self.details:
            detail = self.client.view(number, row)
            # Recheck changing structured labels/state against the search snapshot.
            if not eligible(
                detail,
                self.trust,
                self.groups,
                self.difficulty,
                self.skipped,
                conventions.setting("issues.category", None),
            ):
                detail["evidence"] = "changed"
            elif label_claimed(
                detail, self.records.get(f"{number:06d}"), self.claim_label
            ):
                # A person added the claim label after the search snapshot.
                detail["evidence"] = "claim_label"
                self.skipped["claim_label"] += 1
            else:
                detail["evidence"] = self.evidence.inspect(detail)
                if detail["evidence"]:
                    self.skipped[detail["evidence"]] += 1
            self.details[number] = detail
        return self.details[number]

    def _closed(self, row: dict[str, Any]) -> bool:
        """Ask GitHub whether the issue is still open; the search row can be stale."""
        return bool(self.client.view(row["number"], row)["state"].lower() != "open")

    def _cleanup(self, machine: str, reserve: bool) -> dict[str, Any] | None:
        refusal = claims.pending_refusal(
            self.repo, self.store, self.client, self.records, machine, reserve
        )
        if refusal is None:
            return None
        number, record, error = refusal
        return self._base(
            "WAIT_FOR_CLAIM",
            record=record,
            issue=str(number),
            status="writeback_pending",
            error=error,
        )

    def select(
        self, machine_id: str | None = None, *, reserve: bool = True, store: Any = None
    ) -> dict[str, Any]:
        machine = machine_id or conventions.setting("machine.id")
        self._load(reserve=reserve, store=store, listing=False)
        refused = self._cleanup(machine, reserve)
        if refused:
            return refused
        if reserve and self.store.expire_stale():
            state, _ = self.store.read()
            self.records = state["phases"]
        self._load()
        if reserve:
            self.notices = tick_pull_requests(
                self.client,
                self.store,
                machine,
                self.repo,
                self.directory,
                self.claim_label,
                self.rows or [],
                self.records,
                self.evidence,
            )
        attempts = 0
        last: tuple[dict[str, Any], dict[str, Any]] | None = None
        last_state = "WAIT_FOR_CLAIM"
        for row in self.rows or []:
            number = row["number"]
            record = self.records.get(f"{number:06d}")
            if left_out(self.repo, number, record):
                self.skipped["escalated" if escalated(record) else "read_fault"] += 1
                continue
            if record is not None and claims.held(record):
                if record.get("machine_id") == machine:
                    if self._closed(row):
                        # GitHub, not the search snapshot, says the issue is closed:
                        # its leftover claim is released here and never resumed.
                        if reserve:
                            release_closed(self.store, number, record)
                            self.records.pop(f"{number:06d}", None)
                        continue
                    if self.evidence.owns(number):
                        # An open or merged Argus pull request owns its claim too.
                        self.skipped["open_pull_request"] += 1
                        continue
                    if run_failed(self.repo, number, task_path(self.directory, row)):
                        # The job failed and left its claim; skip it so the line
                        # continues to another issue while the claim waits to
                        # resume through its own windows.
                        self.skipped["failed"] += 1
                        continue
                    stop = spent(self.repo, number)
                    if finished_unchecked(self.repo, number) or stop:
                        # The run finished with no checked close, or its close has no
                        # attempts left. Selection moves on, and no claim is released.
                        self.notices += stop
                        self.skipped["claimed"] += 1
                        continue
                    frozen = claims.snapshot(self.repo, number, record)
                    if frozen is None:
                        return self._base(
                            "COORDINATION_INCONSISTENT",
                            row,
                            record,
                            error="owned issue snapshot is missing or changed",
                        )
                    return self._base(
                        "WAIT_FOR_CLAIM",
                        row,
                        record,
                        path=frozen.relative_to(self.repo).as_posix(),
                    )
                self.skipped["claimed"] += 1
                last = row, record
                last_state = "WAIT_FOR_CLAIM"
                continue
            if label_claimed(row, record, self.claim_label):
                self.skipped["claim_label"] += 1
                continue
            detail = self._detail(row)
            if detail["evidence"]:
                continue
            path = fresh_task_path(self.directory, detail, self.evidence)
            if not reserve:
                return self._base("AVAILABLE", detail)
            if not fresh_start(
                self.store, machine, self.repo, number, self.records, self.evidence
            ):
                continue
            text = render(detail, self.client, self.trust, self.groups, self.preference)
            attempts += 1
            try:
                reservation = self.store.reserve(
                    number, machine, run_id=f"issue-{number:06d}"
                )
            except (ReservationConflict, ReservationCooldown) as exc:
                self.skipped["claimed"] += 1
                last = detail, exc.record
                cooling = isinstance(exc, ReservationCooldown)
                last_state = "COOLDOWN" if cooling else "WAIT_FOR_CLAIM"
                if attempts >= conventions.setting("issues.claim-attempts", 3):
                    break
                continue
            try:
                # Written only after the claim is ours, so a refused claim never
                # changes the frozen snapshot of an earlier claim on this file.
                write(path, text)
                claims.save(self.repo, number, reservation, path)
            except (OSError, IssuesUnavailable, CoordinationError):
                self.store.release_group(claims.token(number, reservation))
                raise
            try:
                self.client.add_label(number, self.claim_label)
            except IssuesUnavailable as exc:
                # The board reservation is the claim; a lost label write keeps it.
                print(f"issue claim: label not added: {exc}", file=sys.stderr)
            rel = path.relative_to(self.repo).as_posix()
            return self._base(
                "RESERVED", detail, reservation, attempts=attempts, path=rel
            )
        if last:
            return self._base(
                last_state,
                *last,
                attempts=attempts,
                error="issue claims are held or claim race was lost",
            )
        return self._base("NO_PHASE")

    def candidates(self) -> list[tuple[int, Path]]:
        self._load()
        survivors: list[tuple[int, Path]] = []
        for row in self.rows or []:
            record = self.records.get(f"{row['number']:06d}")
            if (
                claims.held(record)
                or left_out(self.repo, row["number"], record)
                or label_claimed(row, record, self.claim_label)
            ):
                continue
            detail = self._detail(row)
            if not detail["evidence"]:
                survivors.append((row["number"], task_path(self.directory, detail)))
        return survivors

    def select_next(self) -> tuple[int, Path] | None:
        result = self.select(reserve=False)
        if result["state"] != "AVAILABLE":
            return None
        return int(result["issue"]), self.repo / result["path"]

    def signals(self, item: tuple[int, Path]) -> dict[str, bool]:
        self._load()
        if item[0] not in self.details:
            row = next((r for r in self.rows or [] if r["number"] == item[0]), None)
            self.details[item[0]] = (
                self._detail(row) if row else self.client.view(item[0])
            )
            if row is None:
                self.details[item[0]]["evidence"] = self.evidence.inspect(
                    self.details[item[0]]
                )
        return signals(
            self.details[item[0]],
            self.records.get(f"{item[0]:06d}"),
            conventions.setting("machine.id", None),
        )

    def verbose(self) -> None:
        for number, _path in self.candidates():
            row = self.details[number]
            self._verbose(row, self.signals((number, _path)))

    def audit(self, apply_index: bool = False) -> int:
        if apply_index:
            raise IssuesUnavailable(
                "configuration", "--fix-index is not supported for issues"
            )
        self._load()
        for row in self.rows or []:
            self._detail(row)
        for key, record in self.records.items():
            if escalated(record) or record.get("status") in {
                "claimed",
                "paused",
                "blocked",
            }:
                print(
                    f"issue audit: issue={int(key)} status={'escalated' if escalated(record) else 'claimed-but-idle'}",
                    file=sys.stderr,
                )
        self._base("NO_PHASE")
        return 0
