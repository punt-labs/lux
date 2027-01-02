"""TerminalQuiet -- which key presses terminals must not read."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.key_drain import KeyDrain

if TYPE_CHECKING:
    from punt_lux.display.keys.key_drain import DrainedPanel
    from punt_lux.display.keys.naming import Naming

__all__ = ["ClosablePanel", "TerminalQuiet"]


class ClosablePanel(Protocol):
    """A panel that reads Escape alone, to shut itself."""

    @property
    def has_focus(self) -> bool:
        """Return whether the panel reads the keyboard."""
        ...


@final
class TerminalQuiet:
    """Keep from terminals what a chord, the terminal panel and the name field took.

    A name field holds every key while it is open. The keys down when a chord acts,
    when Escape shuts another panel, or when the terminal panel or the field lets
    go, stay withheld until they are up.
    """

    _claims: KeyClaims
    _closable: tuple[ClosablePanel, ...]
    _drain: KeyDrain
    _naming: Naming
    _panel: DrainedPanel
    _was_naming: bool
    __slots__ = (
        "_claims",
        "_closable",
        "_drain",
        "_naming",
        "_panel",
        "_was_naming",
    )

    def __new__(
        cls,
        panel: DrainedPanel,
        naming: Naming,
        closable: tuple[ClosablePanel, ...] = (),
    ) -> Self:
        self = super().__new__(cls)
        self._claims = KeyClaims.shared()
        self._panel = panel
        self._closable = closable
        self._drain = KeyDrain(panel, self._claims)
        self._naming = naming
        self._was_naming = False
        return self

    def run(self) -> None:
        """Withhold this frame's share; call after the dispatch, before the tiles."""
        if self._claims.any_claimed:  # a chord acted: its repeats are not typing
            self._drain.take()
        if self._is_shutting_a_panel():
            self._drain.take()  # the Escape is the panel's, as are its repeats
        is_naming = self._naming.is_naming
        if self._panel.has_focus or any(p.has_focus for p in self._closable):
            self._claims.leave_to_panel()
        if is_naming:
            self._claims.hold_all()
        elif self._was_naming:
            self._drain.take()  # the key that closed the field is still down
        self._was_naming = is_naming
        self._drain.run()

    def _is_shutting_a_panel(self) -> bool:
        """Return whether Escape went down for a focused panel."""
        return any(p.has_focus for p in self._closable) and imgui.is_key_pressed(
            imgui.Key.escape, repeat=False
        )
