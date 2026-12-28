"""Decide whether one terminal pane's input may be sent to its program."""

from __future__ import annotations

from collections.abc import Callable
from typing import Self, final

from imgui_bundle import ImVec4, imgui

from punt_lux.display.terminal.input_hold import InputHold
from punt_lux.display.terminal.input_pauses import HubInputPauses, InputPauses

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
    _is_restarted: bool  # paused for having run before the Display did
    __slots__ = (
        "_asked_s",
        "_is_gated",
        "_is_restarted",
        "_is_unanswered",
        "_pause",
        "_pauses",
        "_ready_frame",
        "_session",
    )

    _NOTICE_COLOUR = (1.0, 0.65, 0.0, 1.0)

    def __new__(cls, pauses: HubInputPauses, session: str) -> Self:
        self = super().__new__(cls)
        self._pauses, self._session = pauses, session
        self._pause = pauses.hold_for(session)
        self._asked_s = 0.0
        self._ready_frame = -1
        self._is_gated = self._is_unanswered = self._is_restarted = False
        return self

    def admit(self) -> bool:
        """Return whether input may go now, and if so await output for it."""
        if self._is_gated or self._pause.is_held:
            return False
        self._is_unanswered = True
        return True

    def answered(self) -> None:
        """Note output from the program."""
        self._is_unanswered = False

    def asked(self) -> None:
        """Note an attach request going to the daemon."""
        self._asked_s = self._pauses.running_s

    def attached(self, age_s: object) -> None:
        """Take the terminal's age from the daemon's answer to that request."""
        age = None
        if isinstance(age_s, int | float) and not isinstance(age_s, bool):
            age = float(age_s) if age_s >= 0 else None
        was_held = self._pause.is_held
        self._pauses.judge(self._session, age, self._asked_s)
        self._is_restarted = self._is_restarted or self._pause.is_held > was_held

    def screen_replaced(self) -> None:
        """Note a new screen, which the user has yet to see."""
        self._ready_frame = -1

    def link_lost(self) -> None:
        """Pause every terminal if what was sent may not have arrived."""
        if self._is_unanswered:
            self._pauses.lose_all()
        self._is_unanswered = False
        self._ready_frame = -1

    def judge(self) -> None:
        """Settle what earlier frames typed; call before this frame sends."""
        self._pauses.keys.judge()

    def unavailable(self) -> None:
        """Note a frame in which this pane cannot take input."""
        self._pauses.keys.unavailable()

    def paint_ready(self, paint_screen: Callable[[], bool]) -> None:
        """Paint a ready pane; ``paint_screen`` returns whether it read keys.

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
        self._paint_notice()
        if paint_screen() and not self._is_gated:
            self._pause.offer_resume()
            self._pauses.keys.took()

    def _paint_notice(self) -> None:
        """Say above the screen why input is paused and how to resume."""
        if not self._pause.is_held:
            self._is_restarted = False
            return
        cause = InputPauses.RESTARTED if self._is_restarted else InputPauses.DISCARDED
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(
            ImVec4(*self._NOTICE_COLOUR), f"{cause} {InputPauses.RESUME}"
        )
        imgui.pop_text_wrap_pos()
