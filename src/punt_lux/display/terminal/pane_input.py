"""Decide whether one terminal pane's input may be sent to its program."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.terminal.input_hold import InputHold
from punt_lux.display.terminal.input_pauses import HubInputPauses
from punt_lux.display.terminal.notice_line import NoticeLine
from punt_lux.display.terminal.terminal_journal import TerminalJournal

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.terminal.painter import CellGrid
    from punt_lux.display.terminal.render_state import RenderState
    from punt_lux.display.terminal.view import Overlay

__all__ = ["PaneInput"]


@final
class PaneInput:
    """One pane's gate on input; the render thread alone uses it."""

    _pauses: HubInputPauses
    _session: str
    _pause: InputHold  # this terminal's
    _asked_s: float  # how long the Display had run at the last attach request
    _ready_frame: int  # first frame that painted the screen ready; -1 before it
    _is_gated: bool  # the ready screen is not yet in front of the user
    _is_unanswered: bool  # input sent that no output has followed
    _journal: TerminalJournal
    __slots__ = (
        "_asked_s",
        "_is_gated",
        "_is_unanswered",
        "_journal",
        "_pause",
        "_pauses",
        "_ready_frame",
        "_session",
    )

    def __new__(cls, pauses: HubInputPauses, session: str) -> Self:
        self = super().__new__(cls)
        self._pauses, self._session = pauses, session
        self._pause = pauses.hold_for(session)
        self._asked_s = 0.0
        self._ready_frame = -1
        self._is_gated = self._is_unanswered = False
        self._journal = TerminalJournal(pauses.describe(session))
        return self

    @property
    def journal(self) -> TerminalJournal:
        """Return this terminal's log."""
        return self._journal

    def admit(self) -> bool:
        """Return whether input may go now, and if so await output for it."""
        if self._pause.is_held:
            self._journal.dropped("paused")
            return False
        if self._is_gated:
            self._journal.dropped("screen_not_shown")
            return False
        self._is_unanswered = True
        self._journal.sent()
        return True

    def answered(self, size: int = 0) -> None:
        """Note ``size`` bytes of output from the program."""
        self._is_unanswered = False
        self._journal.received(size)

    def asked(self) -> None:
        """Note an attach request going to the daemon."""
        self._asked_s = self._pauses.running_s
        self._journal.asked()

    def attached(self, age_s: object) -> None:
        """Take the terminal's age from the daemon's answer to that request."""
        age = None
        if isinstance(age_s, int | float) and not isinstance(age_s, bool):
            age = float(age_s) if age_s >= 0 else None
        self._pauses.judge(self._session, age, self._asked_s)

    def screen_replaced(self) -> None:
        """Note a new screen, which the user has yet to see."""
        self._ready_frame = -1

    def link_lost(self, *, has_unsent: bool = False) -> None:
        """Pause every terminal if what was typed may not have arrived."""
        if self._is_unanswered or has_unsent:
            self._pauses.lose_all(
                f"the link to terminal {self._session} dropped with its input "
                "unanswered or unsent",
                "link_lost",
            )
        self._is_unanswered = False
        self._ready_frame = -1

    def judge(self) -> None:
        """Settle what earlier frames typed; call before this frame sends."""
        self._pauses.keys.judge()

    def unavailable(self) -> None:
        """Note a frame in which this pane cannot take input."""
        self._pauses.keys.unavailable()

    def typed_at(self) -> None:
        """Note keys or a paste read from the user, sent or not."""
        self._pause.typed_at()

    def overlay(self, notice: str) -> Overlay:
        """Return what is painted over this pane's screen.

        That is its pause line while paused, and ``notice`` while there is one.
        """
        return NoticeLine(notice).over(self._paint_pause, lambda: self._pause.is_held)

    @staticmethod
    def ended_overlay(notice: str) -> Overlay:
        """Return what is painted over an ended terminal, which pauses nothing."""
        return NoticeLine(notice).over(lambda _screen, _grid: None, lambda: False)

    def paint_ready(
        self, paint_screen: Callable[[Overlay], bool], notice: str = ""
    ) -> None:
        """Paint a ready pane; ``paint_screen`` returns whether it read keys.

        It is given what this pane paints over the screen.

        Keys read on the first ready frame, or the one after, were typed before
        that frame reached the screen. The chord is taken only while this terminal
        has the keyboard, so resuming never resumes another.
        """
        frame = imgui.get_frame_count()
        if self._ready_frame < 0:
            self._ready_frame = frame
        self._is_gated = frame <= self._ready_frame + 1
        if self._is_gated:
            self._pauses.keys.unavailable()
        if paint_screen(self.overlay(notice)) and not self._is_gated:
            self._offer_resume()
            self._pauses.keys.took()

    def _offer_resume(self) -> None:
        was_held = self._pause.is_held
        self._pause.offer_resume()
        if was_held and not self._pause.is_held:
            self._journal.resumed(self._pauses.resumed(self._session))

    def _paint_pause(self, screen: RenderState, grid: CellGrid) -> None:
        if self._pause.is_held:
            self._pause.line.paint(screen, grid)
