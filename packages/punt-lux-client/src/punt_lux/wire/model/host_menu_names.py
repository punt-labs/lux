"""HostMenuNames: menu names numbered within each machine, held between reads.

Two things that read the same on one machine are told apart with a number; on two
machines they are told apart by the machine, so numbering never crosses one. Each
machine keeps its own :class:`MenuNames`, and a machine with nothing wanted is
forgotten so its numbers are free again.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.menu_name import MenuNames

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["HostMenuNames"]


@final
class HostMenuNames[K]:
    """The numbered label each key holds, numbered within its machine."""

    _hosts: dict[str, MenuNames[K]]
    __slots__ = ("_hosts",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hosts = {}
        return self

    def sync(self, wanted: Mapping[K, tuple[str, str]]) -> dict[K, str]:
        """Return each wanted key's label; *wanted* maps a key to (host, base)."""
        by_host = self._by_host(wanted)
        self._hosts = {host: self._hosts.get(host) or MenuNames() for host in by_host}
        return self._synced(by_host)

    @staticmethod
    def _by_host(wanted: Mapping[K, tuple[str, str]]) -> dict[str, dict[K, str]]:
        """Return each machine's keys with the base each asks to be called."""
        by_host: defaultdict[str, dict[K, str]] = defaultdict(dict)
        for key, (host, base) in wanted.items():
            by_host[host][key] = base
        return by_host

    def _synced(self, by_host: dict[str, dict[K, str]]) -> dict[K, str]:
        """Return every key's label after syncing each machine's names."""
        labels: dict[K, str] = {}
        for host, bases in by_host.items():
            labels.update(self._hosts[host].sync(bases))
        return labels
