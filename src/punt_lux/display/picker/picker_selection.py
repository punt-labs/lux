"""PickerSelection -- which host and launcher are picked, and which list has keys."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, final

from punt_lux.display.picker.choice_list import ChoiceList
from punt_lux.display.picker.terminal_catalogue import TerminalCatalogue

if TYPE_CHECKING:
    from punt_lux.display.picker.terminal_catalogue import Launcher, TerminalHost

__all__ = ["Column", "PickerSelection"]

type Column = Literal["host", "launcher"]


@final
class PickerSelection:
    """The catalogue on show and the choice made in it.

    The launcher list is the picked host's. Both choices are remembered by name:
    one that leaves the catalogue picks nothing until it returns.
    """

    _catalogue: TerminalCatalogue
    _hosts: ChoiceList
    _launchers: ChoiceList
    _column: Column
    __slots__ = ("_catalogue", "_column", "_hosts", "_launchers")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._catalogue = TerminalCatalogue()
        self._hosts = ChoiceList()
        self._launchers = ChoiceList()
        self._column = "host"
        return self

    @property
    def hosts(self) -> tuple[TerminalHost, ...]:
        """Return the hosts on show."""
        return self._catalogue.hosts

    @property
    def launchers(self) -> tuple[Launcher, ...]:
        """Return the picked host's launchers; none while no host is picked."""
        if self._hosts.index is None:
            return ()
        return self._catalogue.host(self._hosts.selected).launchers

    @property
    def host_index(self) -> int | None:  # PY-TS-14 OK: the host may be gone
        """Return the picked host's row."""
        return self._hosts.index

    @property
    def launcher_index(self) -> int | None:  # PY-TS-14 OK: it may be gone
        """Return the picked launcher's row."""
        return self._launchers.index

    @property
    def column(self) -> Column:
        """Return the list the keys move in."""
        return self._column

    def begin(self, catalogue: TerminalCatalogue, hostname: str) -> None:
        """Start on the host ``hostname`` names, else the first, and on Shell.

        With one host there is nothing to choose there, so the launchers get the
        keys.
        """
        self._catalogue = catalogue
        hosts = catalogue.hosts
        start = next(
            (i for i, host in enumerate(hosts) if host.is_named_by(hostname)), 0
        )
        self._hosts.reset([host.name for host in hosts], start)
        self._launchers.reset(self._launcher_names())
        self._column = "launcher" if len(hosts) == 1 else "host"

    def refresh(self, catalogue: TerminalCatalogue) -> None:
        """Show ``catalogue``, keeping both choices by name."""
        self._catalogue = catalogue
        self._hosts.follow([host.name for host in catalogue.hosts])
        self._launchers.follow(self._launcher_names())

    def move(self, step: int) -> None:
        """Move the choice in the list that has the keys."""
        if self._column == "launcher":
            self._launchers.move(step)
            return
        before = self._hosts.chosen
        self._hosts.move(step)
        self._start_over_on_a_new_host(before)

    def turn_to(self, column: Column) -> None:
        """Give the keys to ``column``."""
        self._column = column

    def switch(self) -> None:
        """Give the keys to the other list."""
        self._column = "launcher" if self._column == "host" else "host"

    def pick_host(self, index: int) -> None:
        """Pick the host at ``index``; its launchers follow, Shell first."""
        self._column = "host"
        before = self._hosts.chosen
        self._hosts.select(index)
        self._start_over_on_a_new_host(before)

    def pick_launcher(self, index: int) -> None:
        """Pick the launcher at ``index``."""
        self._column = "launcher"
        self._launchers.select(index)

    @property
    def chosen(self) -> Launcher:
        """Return the picked launcher, or raise ``LookupError`` when there is none."""
        index = self._launchers.index
        if index is None:
            msg = "no launcher is picked"
            raise LookupError(msg)
        return self.launchers[index]

    def _start_over_on_a_new_host(self, before: str) -> None:
        if self._hosts.chosen != before:
            self._launchers.reset(self._launcher_names())

    def _launcher_names(self) -> list[str]:
        """Return a name for each launcher, telling repeats of a label apart."""
        labels = [item.label for item in self.launchers]
        return [
            f"{label}\0{labels[:at].count(label)}" for at, label in enumerate(labels)
        ]
