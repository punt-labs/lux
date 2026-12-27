"""SessionAppearance -- the theme one session's program sees."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.terminal.colours import TerminalColours
from punt_lux.terminal.scheme_reply import SchemeReply

if TYPE_CHECKING:
    from punt_lux.pty.colour_askers import ColourAskers
    from punt_lux.terminal.ffi import Terminal
    from punt_lux.wire.model.messages.menu import ThemeName


class SessionAppearance:
    """What one session wears, installed as its terminal's defaults."""

    _term: Terminal
    _scheme: SchemeReply
    _askers: ColourAskers
    _is_installed: bool  # false after a refusal, so the next wear retries

    def __new__(cls, term: Terminal, theme: ThemeName, askers: ColourAskers) -> Self:
        self = super().__new__(cls)
        self._term, self._askers = term, askers
        self._scheme = SchemeReply(term, theme)
        self._is_installed = TerminalColours.named(theme).install(term)
        return self

    def record(self) -> dict[str, object]:
        """Return the theme and who asked for its colours, for a hand-over."""
        return {"theme": self._scheme.theme, "askers": list(self._askers.asked)}

    def wear(self, theme: ThemeName) -> bytes:
        """Change to ``theme`` and return the bytes then owed to the program.

        Nothing is owed unless the theme changes. A program that set mode 2031
        is owed the scheme report, and a tmux that asked for the colours is owed
        the new ones. A refused install owes nothing and leaves the old theme
        recorded.
        """
        is_change = theme != self._scheme.theme
        if not is_change and self._is_installed:
            return b""
        colours = TerminalColours.named(theme)
        self._is_installed = colours.install(self._term)
        if not (self._is_installed and is_change):
            return b""
        self._scheme.theme = theme
        notice = self._scheme.report() if self._term.mode(2031) else b""
        return notice + (colours.reports() if self._askers.takes_reports() else b"")
