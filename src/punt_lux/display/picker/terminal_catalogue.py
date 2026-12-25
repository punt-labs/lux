"""TerminalCatalogue -- the hosts and launchers the Hubs' menus offer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.keys.key_action import HubItem, KeyAction
from punt_lux.display.menus.wire import WireAction, WireMenu
from punt_lux.wire.stream.launcher_callback import LauncherCallback

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

__all__ = ["Launcher", "TerminalCatalogue", "TerminalHost"]


@dataclass(frozen=True, slots=True)
class Launcher:
    """One thing a host can start: the name shown and the menu item that starts it."""

    label: str
    item_key: str


@dataclass(frozen=True, slots=True)
class TerminalHost:
    """A machine with a terminal service, and what it can start there."""

    name: str
    launchers: tuple[Launcher, ...]

    def is_named_by(self, hostname: str) -> bool:
        """Return whether ``hostname``, full or short, names this machine."""
        mine, theirs = self.name.casefold(), hostname.casefold()
        return mine == theirs or mine.split(".")[0] == theirs.split(".")[0]


@final
class TerminalCatalogue:
    """Every host with a terminal service, read out of the composed menu tree.

    A terminal service is a menu holding the item registered under the id the
    New terminal key fires; its label is never read.
    """

    _hosts: tuple[TerminalHost, ...]
    __slots__ = ("_hosts",)

    def __new__(cls, hosts: Iterable[TerminalHost] = ()) -> Self:
        self = super().__new__(cls)
        self._hosts = tuple(hosts)
        return self

    @classmethod
    def read(cls, menus: Iterable[WireMenu]) -> Self:
        """Return the hosts ``menus`` offer, in the order the menus list them."""
        found: dict[str, list[Launcher]] = {}
        for menu in menus:
            for host, service in cls._services(menu, menu.host):
                found.setdefault(host, []).extend(cls._launchers(service))
        return cls(TerminalHost(name, tuple(items)) for name, items in found.items())

    @property
    def hosts(self) -> tuple[TerminalHost, ...]:
        """Return the hosts, in menu order."""
        return self._hosts

    def host(self, name: str) -> TerminalHost:
        """Return the host called ``name``, or raise ``KeyError``."""
        for host in self._hosts:
            if host.name == name:
                return host
        raise KeyError(name)

    @classmethod
    def _services(cls, menu: WireMenu, host: str) -> Iterator[tuple[str, WireMenu]]:
        """Yield each terminal service at or under ``menu`` with its host's name."""
        here = menu.base if menu.is_host else menu.host or host
        if any(cls._is_shell(entry) for entry in menu.entries):
            yield here, menu
        for entry in menu.entries:
            if isinstance(entry, WireMenu):
                yield from cls._services(entry, here)

    @classmethod
    def _launchers(cls, service: WireMenu) -> Iterator[Launcher]:
        """Yield Shell first, then each launcher as the menu names it."""
        actions = [e for e in service.entries if isinstance(e, WireAction)]
        shells = [a for a in actions if cls._is_shell(a)]
        others = [
            a
            for a in actions
            if not cls._is_shell(a)
            and LauncherCallback.owns(HubItem.named_by(a.item_id).item_id)
        ]
        for action in (*shells, *others):
            if action.enabled:
                yield cls._launcher(action, service.label)

    @classmethod
    def _launcher(cls, action: WireAction, menu_label: str) -> Launcher:
        """Return the Launcher that ``action``, in menu ``menu_label``, starts."""
        label = action.label
        if cls._is_shell(action):
            label = label.replace("New terminal", "Shell", 1)
        hub = action.click_target(menu_label).hub
        if hub is None:
            msg = f"menu item {action.label!r} is not assigned to a Hub"
            raise ValueError(msg)
        return Launcher(label, action.imgui_label(hub.wire_token))

    @staticmethod
    def _is_shell(entry: object) -> bool:
        """Return whether ``entry`` is a terminal service's New terminal item."""
        return (
            isinstance(entry, WireAction)
            and HubItem.named_by(entry.item_id) == KeyAction.NEW_TERMINAL.target
        )
