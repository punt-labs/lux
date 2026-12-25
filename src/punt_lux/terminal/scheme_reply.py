"""SchemeReply -- the colour-scheme report a terminal gives its program."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from punt_lux.terminal.ffi import Terminal, ffi, handle, lib

if TYPE_CHECKING:
    from pyghostty._ffi import CData, Pointer

    from punt_lux.wire.model.messages.menu import ThemeName

__all__ = ["SchemeReply"]

logger = logging.getLogger(__name__)


class SchemeReply:
    """Answer ``CSI ? 996 n`` with whether the terminal is dark or light.

    The native terminal holds a callback into this object, so keep it for as
    long as the terminal.
    """

    _theme: ThemeName
    _callback: CData

    def __new__(cls, term: Terminal, theme: ThemeName) -> Self:
        self = super().__new__(cls)
        self._theme = theme
        self._callback = ffi.callback("GhosttyTerminalColorSchemeFn", self._answer)
        if result := lib.ghostty_terminal_set(
            handle(term), lib.GHOSTTY_TERMINAL_OPT_COLOR_SCHEME, self._callback
        ):
            logger.warning("colour scheme queries refused: Ghostty result %d", result)
        return self

    @property
    def theme(self) -> ThemeName:
        """The theme the reports name."""
        return self._theme

    @theme.setter
    def theme(self, theme: ThemeName) -> None:
        self._theme = theme

    def report(self) -> bytes:
        """Return the bytes that tell a program the scheme unasked."""
        return b"\x1b[?997;1n" if self._theme == "dark" else b"\x1b[?997;2n"

    def _answer(self, _term: CData, _userdata: CData, scheme: Pointer[int]) -> bool:
        scheme[0] = (
            lib.GHOSTTY_COLOR_SCHEME_DARK
            if self._theme == "dark"
            else lib.GHOSTTY_COLOR_SCHEME_LIGHT
        )
        return True
