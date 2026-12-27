"""ThemeBook -- which theme each session wears, as Displays say theirs."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.pty.core import SessionCore
    from punt_lux.pty.peer import Peer
    from punt_lux.pty.session import TerminalSession
    from punt_lux.pty.viewers import ViewerBindings
    from punt_lux.wire.model.messages.menu import ThemeName

logger = logging.getLogger(__name__)


class ThemeBook:
    """The daemon's theme, and the theme of each connected Display.

    A new session wears the daemon's theme. A Display's first theme declares
    what it already wears, so it changes sessions only while no other Display
    has declared. A later one is a choice: it reaches the sessions that Display
    views and those nobody views.
    """

    _core: SessionCore
    _bindings: ViewerBindings
    _theme: ThemeName
    _displays: dict[Peer, ThemeName]  # the connected Displays that declared

    def __new__(cls, core: SessionCore, bindings: ViewerBindings) -> Self:
        self = super().__new__(cls)
        self._core, self._bindings = core, bindings
        self._theme = "dark"
        self._displays = {}
        return self

    @property
    def theme(self) -> ThemeName:
        """The daemon's theme, which a new session wears."""
        return self._theme

    def resume(self, theme: ThemeName) -> None:
        """Wear ``theme`` again; each Display declares its own when it returns."""
        self._theme = theme

    def heard(self, peer: Peer, theme: ThemeName) -> None:
        """Record ``peer``'s theme and dress the sessions it reaches."""
        is_choice = peer in self._displays
        is_first = not self._displays
        self._displays[peer] = theme
        if is_choice:
            self._theme = theme
            self._dress(self._seen_by(peer))
        elif is_first:
            self._theme = theme
            self._dress(self._core.sessions)

    def typed(self, peer: Peer, name: str) -> None:
        """Dress ``name`` for ``peer``, which is about to send it input."""
        if (theme := self._displays.get(peer)) is None:
            return
        self._theme = theme
        self._dress(s for s in self._core.sessions if s.name == name)

    def welcome(self, session: TerminalSession) -> None:
        """Dress a session that has parsed no output yet."""
        session.wear(self._theme)

    def forget(self, peer: Peer) -> None:
        """Drop a Display whose connection went away."""
        self._displays.pop(peer, None)

    def _seen_by(self, peer: Peer) -> list[TerminalSession]:
        """Return the sessions ``peer`` views and those nobody views."""
        viewed = {binding.session for binding in self._bindings.all}
        own = {b.session for b in self._bindings.all if b.peer is peer}
        return [s for s in self._core.sessions if s.name in own or s.name not in viewed]

    def _dress(self, sessions: Iterable[TerminalSession]) -> None:
        for session in sessions:
            try:
                session.wear(self._theme)
            except (OSError, RuntimeError, BufferError):
                # A failed write fails the session, and the sweep removes it. A
                # refused colour raises nothing: the session stays and the next
                # theme message retries it.
                logger.exception("terminal %s: theme notice failed", session.name)
