"""DisplayCommands -- carries out what a Display key asks of the Display itself."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from punt_lux.display.keys.display_command import DisplayCommand

__all__ = ["DisplayCommands"]


@final
class DisplayCommands:
    """Run each Display command by the action the Display wired to it."""

    _actions: dict[DisplayCommand, Callable[[], None]]
    __slots__ = ("_actions",)

    def __new__(cls, actions: Mapping[DisplayCommand, Callable[[], None]]) -> Self:
        self = super().__new__(cls)
        self._actions = dict(actions)
        return self

    def run(self, command: DisplayCommand) -> None:
        """Do what ``command`` asks."""
        self._actions[command]()
