"""Commit gates — when a text input fires its ``ValueChanged``, per commit mode.

An ``input_text`` is ``on_commit`` (fire once on Enter or blur) or ``live`` (fire
after each pause in typing). The renderer asks its gate two questions and holds
no mode branch: whether to fire while the widget is still active, and whether
deactivation after an edit fires. The model is ``Commit`` / ``LiveCommit`` /
``BlurNoEdit`` of ``docs/commit_on_idle_reconciliation.tex``.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Literal, Protocol, Self, final

from punt_lux.display.renderers.imgui.live_commit_debounce import LiveCommitDebounce

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["CommitGate", "LiveCommitGate", "OnCommitGate", "gate_for"]


class CommitGate(Protocol):
    """The mode-specific half of the commit decision."""

    def fires_while_active(self, *, edited: bool) -> bool:
        """Return whether to fire now, on a frame the widget is still active."""
        ...

    def flushes_on_blur(self) -> bool:
        """Return whether deactivation after an edit fires a commit."""
        ...

    def sent(self) -> None:
        """Record that a commit was just fired."""
        ...


@final
class OnCommitGate:
    """Fire only on blur or Enter: never while the user is still typing."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def fires_while_active(self, *, edited: bool) -> bool:
        """Return False: an on-commit input waits for deactivation."""
        del edited
        return False

    def flushes_on_blur(self) -> bool:
        """Return True: every edit session commits when it ends."""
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

    def flushes_on_blur(self) -> bool:
        """Return whether an edit is still unsent, so blur never repeats a commit."""
        return self._debounce.is_pending()

    def sent(self) -> None:
        """Mark the buffer clean: its edit was committed."""
        self._debounce.clear()


def gate_for(
    mode: Literal["on_commit", "live"],
    state: WidgetState,
    element_id: str,
    clock: Callable[[], float] = time.monotonic,
) -> CommitGate:
    """Return the gate for a commit mode, chosen once per render."""
    if mode == "live":
        return LiveCommitGate(state, element_id, clock)
    return OnCommitGate()
