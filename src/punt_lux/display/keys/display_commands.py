"""DisplayCommands -- carries out what a Display key asks of the Display itself."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.keys.display_command import DisplayCommand

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["DisplayCommands"]


@final
class DisplayCommands:
    """Run each Display command by the action the Display wired to it."""

    _show_keys: Callable[[], None]
    _toggle_names: Callable[[], None]
    __slots__ = ("_show_keys", "_toggle_names")

    def __new__(
        cls, *, show_keys: Callable[[], None], toggle_names: Callable[[], None]
    ) -> Self:
        self = super().__new__(cls)
        self._show_keys = show_keys
        self._toggle_names = toggle_names
        return self

    def run(self, command: DisplayCommand) -> None:
        """Do what ``command`` asks."""
        if command is DisplayCommand.SHOW_KEYS:
            self._show_keys()
        else:
            self._toggle_names()
