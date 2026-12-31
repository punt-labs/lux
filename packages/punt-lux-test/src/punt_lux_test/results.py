"""Run state and test outcomes shared by harnesses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Self, final

if TYPE_CHECKING:
    from punt_lux_test.harness import TestHarness

type BuildStatus = Literal["running", "passed", "failed"]
type TestStatus = Literal["running", "passed", "failed", "error", "skipped"]


@dataclass(frozen=True, slots=True)
class TestRecord:
    """One test's stable node ID and latest reported outcome."""

    node_id: str
    status: TestStatus
    detail: str = ""

    @property
    def failed(self) -> bool:
        """Return whether the test can be rerun as a failure."""
        return self.status in ("failed", "error")


@final
class BuildState:
    """Track the active command and retain outcomes outside a targeted rerun."""

    __slots__ = ("_command", "_detail", "_harness", "_records", "_revision", "_status")
    _command: tuple[str, ...]
    _detail: str
    _harness: TestHarness
    _records: dict[str, TestRecord]
    _revision: int
    _status: BuildStatus

    def __new__(cls, harness: TestHarness) -> Self:
        """Start with an empty set of outcomes for the harness."""
        self = super().__new__(cls)
        self._command = ()
        self._detail = ""
        self._harness = harness
        self._records = {}
        self._revision = 0
        self._status = "running"
        return self

    @property
    def command(self) -> tuple[str, ...]:
        """Return the active command's argument vector."""
        return self._command

    @property
    def revision(self) -> int:
        """Identify the run that produced the current frame."""
        return self._revision

    @property
    def detail(self) -> str:
        """Return why the run stopped without passing, if known."""
        return self._detail

    @property
    def status(self) -> BuildStatus:
        """Return the overall status, including failures retained from prior runs."""
        return self._status

    @property
    def records(self) -> tuple[TestRecord, ...]:
        """Return the latest result for each node, in discovery order."""
        return tuple(self._records.values())

    @property
    def failed_nodes(self) -> tuple[str, ...]:
        """Return the test IDs represented by the current failures."""
        return tuple(
            record.node_id for record in self._records.values() if record.failed
        )

    def count(self, status: TestStatus) -> int:
        """Count the records with the requested status."""
        return sum(record.status == status for record in self._records.values())

    def begin(self, command: tuple[str, ...], *, selective: bool) -> None:
        """Record a new run; keep known outcomes only for a targeted rerun."""
        self._command = command
        self._revision += 1
        self._status = "running"
        self._detail = ""
        if not selective:
            self._records.clear()

    def apply(self, line: str) -> bool:
        """Record any result from one output line; report whether a row changed."""
        record = self._harness.parse_line(line)
        if record is None or self._records.get(record.node_id) == record:
            return False
        self._records[record.node_id] = record
        return True

    def finish(self, code: int, *, detail: str = "") -> None:
        """Set the final status from the exit code and the known failures."""
        self._status = "failed" if code or self.failed_nodes else "passed"
        self._detail = detail or (
            f"{self._harness.name} exited with status {code}." if code else ""
        )
