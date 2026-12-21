"""Faults in markdown the agent can fix, recorded once each for ``error_ls``."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.element_cache import ElementCache

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from punt_lux.display.display_log import ErrorRecorder

__all__ = ["MarkdownReports"]


@final
class MarkdownReports:
    """Record a markdown fault the first time it happens, and never again.

    Markdown paints every frame and rich_md asks again each frame, so a fault is
    keyed by what it is about (an element and a path, a URL) and recorded once.
    The keys kept are bounded; a fault forgotten that long ago may be recorded
    a second time, never a thousand times.
    """

    _record: ErrorRecorder
    _seen: ElementCache[None]
    __slots__ = ("_record", "_seen")

    LIMIT: ClassVar[int] = 500

    # What a rich_md callback can raise for a file, a decode or a handler; a
    # programming error (TypeError, AttributeError) must stay loud.
    FAULTS: ClassVar[tuple[type[Exception], ...]] = (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
    )

    def __new__(cls, record_error: ErrorRecorder) -> Self:
        self = super().__new__(cls)
        self._record = record_error
        self._seen = ElementCache(self.LIMIT)
        return self

    @classmethod
    def detached(cls) -> Self:
        """Return reports that record nowhere, for a bare renderer."""

        def discard(_severity: str, _message: str, _context: str) -> None:
            """Drop the report."""

        return cls(discard)

    def warn_once(self, about: str, message: str, elem_id: str) -> None:
        """Record ``message`` for markdown ``elem_id`` unless ``about`` was reported."""
        key = (elem_id, about)
        if key in self._seen:
            return
        self._seen.put(key, None)
        self._record("warning", message, f"markdown:{elem_id}")

    def forget(self, elem_ids: frozenset[str]) -> None:
        """Let the faults of ``elem_ids`` be recorded again, as a new scene arrived."""
        self._seen.forget(elem_ids)

    def attempt[T](
        self, elem_id: str, doing: str, work: Callable[[], T], fallback: T
    ) -> T:
        """Return ``work()``, or ``fallback`` once a fault is recorded as ``doing``."""
        try:
            return work()
        except self.FAULTS as fault:
            self.warn_once(doing, f"{doing} failed: {type(fault).__name__}", elem_id)
            return fallback

    @contextmanager
    def guarding(self, elem_id: str, doing: str) -> Generator[None]:
        """Keep a fault out of a rich_md callback, recording it once as ``doing``."""
        try:
            yield
        except self.FAULTS as fault:
            self.warn_once(doing, f"{doing} failed: {type(fault).__name__}", elem_id)
