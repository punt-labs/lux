"""CommitQueue — the commits whose echoes have not landed, oldest first.

The in-flight queue ``q`` of ``docs/specs/commit_on_idle_reconciliation.tex``. The Hub
echoes a commit by taking its value, in order but possibly coalescing, so a Hub
value equal to a queued commit retires that commit and every older one. Until
the next echo the Hub is still on the value the window expects: the one it held
at the first commit, then the most recent echo. A Hub value equal to that
expectation has not moved, so it retires nothing however often a frame reads it.
Reconciliation is by value equality alone.

A window whose last echo was invisible (the Hub already held the committed value),
or whose newest commit the Hub dropped, or whose Hub value an agent push moved to
a queued one, would stay open for ever. The queue therefore counts the idle
frames — the Hub unmoved on the expected value, whatever the newest commit — and
drains after ``DRAIN_FRAMES`` of them, the model's ``Idle`` and ``Drain``. The
bound exceeds an echo round trip by a wide margin.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Literal, Self, final

__all__ = ["CommitMemento", "CommitQueue", "WindowLoss"]

# Commits, expected Hub value, idle frames, commits replaced at the bound, and
# whether the window announced a drop: one slot per persisted part.
type CommitMemento[T] = tuple[tuple[T, ...], T, int, int, bool]


@final
@dataclass(frozen=True, slots=True)
class WindowLoss:
    """What a closing window discards: commits the user made that never echoed."""

    cause: Literal["drained", "overridden"]
    unechoed: int
    replaced: int

    @classmethod
    def of(
        cls,
        cause: Literal["drained", "overridden"],
        values: tuple[object, ...],
        expected: object,
        replaced: int,
    ) -> Self | None:  # absence is the contract: no loss means nothing to announce
        """Return the loss of the ``values`` that differ from ``expected``, if any.

        A commit equal to the Hub value (typing back to the original, a slider
        dragged home) can never be echoed, so it is no loss; ``None`` when every
        queued commit is such a one and none was replaced at the bound.
        """
        unechoed = len(values) - values.count(expected)
        return cls(cause, unechoed, replaced) if unechoed + replaced else None

    def describe(self, element_id: str) -> str:
        """Return the log line for ``element_id``'s closing window."""
        how = (
            f"drained after {CommitQueue.DRAIN_FRAMES} idle frames"
            if self.cause == "drained"
            else "closed by a Hub value outside the queue"
        )
        return (
            f"commit window for {element_id} {how}: "
            f"{self.unechoed} commits not echoed, "
            f"{self.replaced} replaced at the bound"
        )


@final
class CommitQueue[T]:
    """An immutable queue of unechoed commits and the Hub value they expect."""

    # 60 frames: 1 s at a 60 Hz display, 2 s at the 30 fps idle rate. Far above a
    # local echo round trip, short enough that a push minutes later finds the
    # window closed.
    DRAIN_FRAMES: ClassVar[int] = 60

    # The most commits kept in flight. A Hub that echoes nothing while the user
    # keeps editing would otherwise grow the queue for the whole session; past
    # the bound a new commit replaces the newest queued one, so every older
    # commit stays recognisable. The replaced commit was already sent: a Hub that
    # echoes it on its own closes the window, and the field shows the replaced
    # value until the Hub echoes the next commit. It is the model's ``MAXQ``.
    MAX_PENDING: ClassVar[int] = 8

    _values: tuple[T, ...]
    _expected: T
    _idle: int
    _dropped: int
    _warned: bool
    __slots__ = ("_dropped", "_expected", "_idle", "_values", "_warned")

    def __new__(
        cls,
        values: tuple[T, ...],
        expected: T,
        idle: int = 0,
        dropped: int = 0,
        *,
        warned: bool = False,
    ) -> Self:
        self = super().__new__(cls)
        self._values = values
        self._expected = expected
        self._idle = idle
        self._dropped = dropped
        self._warned = warned
        return self

    @property
    def last(self) -> T:
        """Return the newest commit — the value the field optimistically shows."""
        return self._values[-1]

    # None is the contract: no first drop, or nothing unechoed, announces nothing.
    def drop_notice_for(self, appended: Self) -> int | None:
        """Return the unechoed commits when ``appended`` is the window's first drop.

        ``appended`` is this queue after :meth:`appended`. The answer is this
        queue's unechoed count, the pending commits that differ from the expected
        Hub value as :meth:`WindowLoss.of` counts them, the first time a window
        replaces a commit while some pending commit is unechoed; ``None`` when
        nothing was dropped, the window already announced a drop, or every pending
        commit equals the expected Hub value, which leaves the notice for a later
        drop.
        """
        if appended._warned and not self._warned:
            return self._unechoed()
        return None

    # None is the contract: an open window, or nothing lost, announces nothing.
    def drain_notice(self) -> WindowLoss | None:
        """Return the loss when the idle bound closed a window with commits unechoed.

        ``None`` while the window is open.
        """
        if self._idle >= self.DRAIN_FRAMES:
            return WindowLoss.of("drained", self._values, self._expected, self._dropped)
        return None

    # None is the contract: an accepted Hub value, or nothing lost, announces nothing.
    def override_notice(self, hub_value: T) -> WindowLoss | None:
        """Return the loss when ``hub_value`` closes the window from outside it.

        A Hub value that is neither a queued commit nor the expected value ends
        the window; ``None`` when it is accepted.
        """
        if self.accepts(hub_value):
            return None
        return WindowLoss.of("overridden", self._values, self._expected, self._dropped)

    @property
    def is_open(self) -> bool:
        """Return whether commits are in flight and the window has not drained."""
        return bool(self._values) and self._idle < self.DRAIN_FRAMES

    def __bool__(self) -> bool:
        return bool(self._values)

    def memento(self) -> CommitMemento[T]:
        """Return the persisted state.

        The slots are the commits, the expected Hub value, the idle frames, the
        commits replaced at the bound, and whether the window announced a drop.
        """
        return (
            self._values,
            self._expected,
            self._idle,
            self._dropped,
            self._warned,
        )

    @classmethod
    def restored(cls, memento: CommitMemento[T]) -> Self:
        """Return the queue a ``memento`` was taken from."""
        values, expected, idle, dropped, warned = memento
        return cls(values, expected, idle, dropped, warned=warned)

    def accepts(self, hub_value: T) -> bool:
        """Return whether ``hub_value`` belongs to this window.

        True for an echo of a queued commit and for the value the window still
        expects; False for an empty queue or an agent override.
        """
        return bool(self._values) and (
            hub_value in self._values or hub_value == self._expected
        )

    def retire(self, hub_value: T) -> Self:
        """Return the queue after the echo ``hub_value``.

        An echo of a queued commit drops it, at its first position, and every older
        one, and becomes the expected value. A Hub value that has not moved from
        the expected one retires nothing, even when it is also queued later, and
        neither does a value that is not queued.
        """
        if hub_value == self._expected or hub_value not in self._values:
            return self
        remaining = self._values[self._values.index(hub_value) + 1 :]
        # An emptied queue has echoed every commit it kept: nothing was lost, so
        # the replaced count ends with the window.
        return type(self)(
            remaining,
            hub_value,
            dropped=self._dropped * bool(remaining),
            warned=self._warned and bool(remaining),
        )

    def after_frame(self, hub_value: T) -> Self:
        """Return the queue after a frame that read ``hub_value``.

        A Hub that moved to a queued commit retires it and restarts the idle
        count. A Hub unmoved on the expected value adds an idle frame, whether or not
        that value is the newest commit; any other frame leaves the count alone.
        """
        retired = self.retire(hub_value)
        if retired is not self:
            return retired
        if self._is_idle(hub_value):
            return type(self)(
                self._values,
                self._expected,
                self._idle + 1,
                self._dropped,
                warned=self._warned,
            )
        return self

    def _is_idle(self, hub_value: T) -> bool:
        """Return whether the Hub stands unmoved on the value the window expects."""
        return hub_value == self._expected

    def appended(self, value: T) -> Self:
        """Return the queue with ``value`` committed after the existing ones.

        At ``MAX_PENDING`` the newest queued commit is replaced by ``value``, as
        the model's ``Commit`` does. Every older commit stays queued, so its echo
        is still recognised. The replaced commit was already sent, so a Hub that
        echoes it separately closes the window and the field shows the replaced
        value until the Hub echoes the next commit; the model covers only a Hub
        that merges it into the next commit.
        """
        kept, dropped, warned = self._values, self._dropped, self._warned
        if len(kept) >= self.MAX_PENDING:
            kept, dropped = kept[: self.MAX_PENDING - 1], dropped + 1
            warned = warned or self._unechoed() > 0
        # The idle count restarts: the new commit opens the window's wait again.
        return type(self)(
            (*kept, value), self._expected, dropped=dropped, warned=warned
        )

    def _unechoed(self) -> int:
        """Return the pending commits that differ from the expected Hub value."""
        return len(self._values) - self._values.count(self._expected)
