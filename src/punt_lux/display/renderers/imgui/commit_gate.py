"""Commit gates — when a text input fires its ``ValueChanged``, per commit mode.

An ``input_text`` is ``on_commit`` (fire once on Enter or blur) or ``live`` (fire
after each pause in typing). The renderer asks its gate two questions and holds
no mode branch: whether to fire while the widget is still active, and whether
deactivation after an edit fires. The model is ``Commit`` / ``LiveCommit`` /
``BlurNoEdit`` of ``docs/specs/commit_on_idle_reconciliation.tex``.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Final, Protocol, Self, final

from punt_lux.display.renderers.imgui.live_commit_debounce import LiveCommitDebounce

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.wire.model.elements.input_behavior import CommitMode

__all__ = ["CommitGate", "LiveCommitGate", "OnCommitGate", "gate_for"]


class CommitGate(Protocol):
    """The mode-specific half of the commit decision."""

    def fires_while_active(self, *, edited: bool) -> bool:
        """Return whether to fire now, on a frame the widget is still active."""
        ...

    def flushes_on_blur(self, *, edited: bool, cancelled: bool) -> bool:
        """Return whether deactivation fires a commit.

        ``edited`` is whether this very frame changed the text (a keystroke and
        Enter, Tab or a click-away can land together); ``cancelled`` is whether
        the user pressed Escape.
        """
        ...

    def sent(self) -> None:
        """Record that a commit was just fired."""
        ...


@final
class OnCommitGate:
    """Fire only on blur or Enter: never while the user is still typing.

    Holds no state of its own; building one discards a stale live marker.
    """

    __slots__ = ()

    def __new__(
        cls,
        state: WidgetState,
        element_id: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        del clock
        # An on-commit input never sets the live debounce marker, so one left by
        # an earlier live mode of the same element id is stale: drop it, lest it
        # fire again when the mode returns to live.
        LiveCommitDebounce(state, element_id).clear()
        return super().__new__(cls)

    def fires_while_active(self, *, edited: bool) -> bool:
        """Return False: an on-commit input waits for deactivation."""
        del edited
        return False

    def flushes_on_blur(self, *, edited: bool, cancelled: bool) -> bool:
        """Return True: every edit session commits when it ends."""
        del edited, cancelled
        return True

    def sent(self) -> None:
        """Do nothing: an on-commit input keeps no per-commit state."""


@final
class LiveCommitGate:
    """Fire after each pause in typing; flush an unsent edit on blur."""

    _debounce: LiveCommitDebounce
    __slots__ = ("_debounce",)

    def __new__(
        cls,
        state: WidgetState,
        element_id: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        self._debounce = LiveCommitDebounce(state, element_id, clock=clock)
        return self

    def fires_while_active(self, *, edited: bool) -> bool:
        """Return whether the edits so far have paused long enough."""
        if edited:
            self._debounce.touch()
        return self._debounce.is_due()

    def flushes_on_blur(self, *, edited: bool, cancelled: bool) -> bool:
        """Return whether an unsent edit ends the session, so blur never repeats.

        Escape cancels the unsent edit: what the debounce already sent stands, so
        the Hub filter and the box agree.
        """
        if cancelled:
            return self._cancel(self._debounce)
        return self._has_unsent(self._debounce, edited=edited)

    @staticmethod
    def _cancel(debounce: LiveCommitDebounce) -> bool:
        """Discard the unsent edit; the sent text stands."""
        debounce.clear()
        return False

    @staticmethod
    def _has_unsent(debounce: LiveCommitDebounce, *, edited: bool) -> bool:
        """Return whether this frame or an earlier one left text unsent."""
        return edited or debounce.is_pending()

    def sent(self) -> None:
        """Mark the buffer clean: its edit was committed."""
        self._debounce.clear()


# One gate per commit mode; a test pins the keys to ``COMMIT_MODES``.
_GATES: Final[Mapping[CommitMode, type[OnCommitGate] | type[LiveCommitGate]]] = {
    "on_commit": OnCommitGate,
    "live": LiveCommitGate,
}


def gate_for(
    mode: CommitMode,
    state: WidgetState,
    element_id: str,
    clock: Callable[[], float] = time.monotonic,
) -> CommitGate:
    """Return the gate for a commit mode, chosen once per render."""
    return _GATES[mode](state, element_id, clock)
