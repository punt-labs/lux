"""The ``client.terminal.*`` nouns: today, the launchers."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.client._rest_launchers import _LauncherRestOps
from punt_lux.wire.operations.launcher_requests import (
    AddLauncherRequest,
    ListLaunchersRequest,
    RemoveLauncherRequest,
)

if TYPE_CHECKING:
    from punt_lux.client._rest_transport import _RestTransport
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.common import OpError
    from punt_lux.wire.operations.launcher_results import LauncherAdded, LauncherList
    from punt_lux.wire.operations.menu_results import Ok
    from punt_lux.wire.ops.launchers import LauncherOps


@final
class LauncherAccessor:
    """The ``client.terminal.launcher.*`` verbs, over the session's REST leg."""

    _ops: _LauncherRestOps
    _scope: Scope
    __slots__ = ("_ops", "_scope")

    def __new__(cls, ops: _LauncherRestOps, scope: Scope) -> Self:
        """Bind the accessor to the launcher wire methods and the caller's scope."""
        self = super().__new__(cls)
        self._ops = ops
        self._scope = scope
        return self

    @property
    def sync(self) -> LauncherOps:
        """The synchronous launcher operations, for callers that must not use a loop."""
        return self._ops

    async def add(
        self, name: str, command: str, *, cwd: str = "", host: str | None = None
    ) -> LauncherAdded | OpError:
        """Add a launcher until that machine's terminal daemon stops.

        Refused unless the user set ``allow_runtime_launchers`` in
        ``terminals.toml``.
        """
        request = AddLauncherRequest.parse(name, command, cwd, host)
        return await asyncio.to_thread(
            self._ops.add_launcher, request, scope=self._scope
        )

    async def ls(self, *, host: str | None = None) -> LauncherList | OpError:
        """List a machine's launchers and what is wrong with their file."""
        request = ListLaunchersRequest.parse(host)
        return await asyncio.to_thread(
            self._ops.list_launchers, request, scope=self._scope
        )

    async def remove(self, name: str, *, host: str | None = None) -> Ok | OpError:
        """Remove a launcher that was added at runtime."""
        request = RemoveLauncherRequest.parse(name, host)
        return await asyncio.to_thread(
            self._ops.remove_launcher, request, scope=self._scope
        )


@final
class TerminalAccessor:
    """The ``client.terminal.*`` nouns."""

    _launcher: LauncherAccessor
    __slots__ = ("_launcher",)

    def __new__(cls, launcher: LauncherAccessor) -> Self:
        self = super().__new__(cls)
        self._launcher = launcher
        return self

    @classmethod
    def over(cls, rest: _RestTransport, scope: Scope) -> Self:
        """Build the accessor over the REST transport a client composes."""
        ops = _LauncherRestOps(rest.http, rest.headers)
        return cls(LauncherAccessor(ops, scope))

    @property
    def launcher(self) -> LauncherAccessor:
        """The programs a Lux terminal can start."""
        return self._launcher
