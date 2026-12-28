"""Decide whether one terminal pane's input may be sent to its program."""

from __future__ import annotations

from collections.abc import Callable
from typing import Self, final

from imgui_bundle import ImVec4, imgui

from punt_lux.display.terminal.input_hold import InputHold
from punt_lux.display.terminal.input_pauses import InputPauses

__all__ = ["PaneInput"]


@final
class PaneInput:
    """One pane's gate on input; the render thread alone uses it."""

    _input_hold: InputHold  # every terminal's
    _pauses: InputPauses
    _name: str
    _own_hold: InputHold  # this terminal's, on if an earlier Display showed it
    _ready_frame: int  # first frame that painted the screen ready; -1 before it
    _is_gated: bool  # the ready screen is not yet in front of the user
    _is_unanswered: bool  # input sent that no output has followed
    __slots__ = (
        "_input_hold",
        "_is_gated",
        "_is_unanswered",
        "_name",
        "_own_hold",
        "_pauses",
        "_ready_frame",
    )

    _NOTICE_COLOUR = (1.0, 0.65, 0.0, 1.0)

    def __new__(cls, pauses: InputPauses, name: str) -> Self:
        self = super().__new__(cls)
        self._pauses, self._name = pauses, name
        self._input_hold = pauses.shared
        self._own_hold = pauses.hold_for(name)
        self._ready_frame = -1
        self._is_gated = self._is_unanswered = False
        return self

    def admit(self) -> bool:
        """Return whether input may go now, and if so await output for it."""
        if self._is_gated or self._is_paused:
            return False
        self._is_unanswered = True
        return True

    @property
    def _is_paused(self) -> bool:
        return self._input_hold.is_held or self._own_hold.is_held

    def answered(self) -> None:
        """Note output from the program."""
        self._is_unanswered = False

    def screen_replaced(self) -> None:
        """Note a new screen, which the user has yet to see."""
        self._pauses.record(self._name)
        self._ready_frame = -1

    def link_lost(self) -> None:
        """Pause every terminal if what was sent may not have arrived."""
        if self._is_unanswered:
            self._input_hold.lose()
        self._is_unanswered = False
        self._ready_frame = -1

    def judge(self) -> None:
        """Settle what earlier frames typed; call before this frame sends."""
        self._input_hold.judge()

    def unavailable(self) -> None:
        """Note a frame in which this pane cannot take input."""
        self._input_hold.unavailable()

    def paint_ready(self, paint_screen: Callable[[], bool]) -> None:
        """Paint a ready pane; ``paint_screen`` returns whether it read keys.

        Keys read on the first ready frame, or the one after, were typed before
        that frame reached the screen.
        """
        frame = imgui.get_frame_count()
        if self._ready_frame < 0:
            self._ready_frame = frame
        self._is_gated = frame <= self._ready_frame + 1
        if self._is_gated:
            self._input_hold.unavailable()
        else:
            self._own_hold.offer_resume()
            self._input_hold.offer_resume()
        self._paint_notice()
        if paint_screen() and not self._is_gated:
            self._input_hold.took()

    def _paint_notice(self) -> None:
        """Say above the screen how to resume, while input is paused."""
        if self._is_paused:
            imgui.push_text_wrap_pos(0.0)
            notice = (
                InputHold.NOTICE if self._input_hold.is_held else InputPauses.NOTICE
            )
            imgui.text_colored(ImVec4(*self._NOTICE_COLOUR), notice)
            imgui.pop_text_wrap_pos()
