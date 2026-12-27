"""WindowFonts -- every font the person can choose, and when the window loads it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_font import InterfaceFont
from punt_lux.display.terminal.terminal_text import TerminalText

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.settings import SettingsStore

__all__ = ["WindowFonts"]


class _Callbacks(Protocol):
    """The two moments HelloImGui gives an application to change its fonts."""

    load_additional_fonts: Callable[[], None]
    pre_new_frame: Callable[[], None]


class _Runner(Protocol):
    """The part of HelloImGui's runner parameters this sets."""

    @property
    def callbacks(self) -> _Callbacks: ...


@final
class WindowFonts:
    """Load the interface's fonts, then the terminal's, and follow both choices."""

    _interface: InterfaceFont
    _terminal: TerminalText
    __slots__ = ("_interface", "_terminal")

    def __new__(cls, store: SettingsStore) -> Self:
        """Take every choice of font from ``store``."""
        self = super().__new__(cls)
        self._interface = InterfaceFont.from_store(store)
        self._terminal = TerminalText.from_store(store)
        return self

    @property
    def interface(self) -> InterfaceFont:
        """The face and size the interface is drawn in."""
        return self._interface

    @property
    def terminal(self) -> TerminalText:
        """The face and size terminals are drawn in."""
        return self._terminal

    def configure(self, params: _Runner, record_error: ErrorRecorder) -> None:
        """Have the window load the chosen faces, and follow later choices.

        ``record_error`` hears of a face that cannot be drawn.
        """
        self._interface.report_to(record_error)
        self._terminal.report_to(record_error)
        params.callbacks.load_additional_fonts = self.load
        params.callbacks.pre_new_frame = self.follow

    def load(self) -> None:
        """Fill the window's empty atlas; call it once, before the first frame."""
        self._interface.load()
        FontLoader.load_code()
        self._terminal.load()

    def follow(self) -> None:
        """Make every choice true for the frame about to begin."""
        self._interface.follow()
        self._terminal.follow()
