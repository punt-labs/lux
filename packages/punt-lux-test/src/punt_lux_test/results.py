"""Test results from pytest's verbose progress stream."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable

type BuildStatus = Literal["running", "passed", "failed"]
type TestOutcome = Literal["passed", "failed", "error", "skipped"]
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
class PytestLineParser:
    """Read verbose progress and collection errors without reading tracebacks."""

    _outcomes: ClassVar[dict[str, TestOutcome]] = {
        "PASSED": "passed",
        "FAILED": "failed",
        "ERROR": "error",
        "SKIPPED": "skipped",
        "XFAIL": "skipped",
        "XPASS": "passed",
    }
    _progress = re.compile(
        r"^(?P<node>.+?::.+) (?P<status>PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)"
        r"(?: (?P<detail>.*?))?(?:\s*\[\s*\d+%\])?$"
    )
    _summary = re.compile(
        r"^(?P<status>FAILED|ERROR) (?P<node>.+?)(?: - (?P<detail>.*))?$"
    )

    @classmethod
    def records(cls, lines: Iterable[str]) -> Iterable[TestRecord]:
        """Yield test records represented by verbose stdout lines."""
        for line in lines:
            match = cls._progress.fullmatch(line.strip()) or cls._summary.fullmatch(
                line.strip()
            )
            if match is None:
                continue
            node = match["node"]
            if "::" in node or node.endswith(".py"):
                yield TestRecord(
                    node, cls._outcomes[match["status"]], match["detail"] or ""
                )


@final
class BuildState:
    """Track the active command and retain outcomes outside a targeted rerun."""

    __slots__ = ("_command", "_detail", "_records", "_revision", "_status")
    _command: tuple[str, ...]
    _detail: str
    _records: dict[str, TestRecord]
    _revision: int
    _status: BuildStatus

    def __new__(cls) -> Self:
        """Start with an empty set of test outcomes."""
        self = super().__new__(cls)
        self._command = ()
        self._detail = ""
        self._records = {}
        self._revision = 0
        self._status = "running"
        return self

    @property
    def command(self) -> tuple[str, ...]:
        """Return the active pytest argument vector."""
        return self._command

    @property
    def revision(self) -> int:
        """Identify the run that produced the current frame."""
        return self._revision

    @property
    def detail(self) -> str:
        """Return why pytest stopped without reporting a passing run, if known."""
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
        """Return the pytest selectors represented by the current failures."""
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
        changed = False
        for record in PytestLineParser.records((line,)):
            before = self._records.get(record.node_id)
            if record != before:
                self._records[record.node_id] = record
                changed = True
        return changed

    def finish(self, code: int, *, detail: str = "") -> None:
        """Set the final status from pytest's exit code and the known failures."""
        self._status = "failed" if code or self.failed_nodes else "passed"
        self._detail = detail or (f"pytest exited with status {code}." if code else "")
