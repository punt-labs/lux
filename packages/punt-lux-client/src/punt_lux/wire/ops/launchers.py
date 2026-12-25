"""The ops surface the ``terminal launcher`` commands read."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.common import OpError
    from punt_lux.wire.operations.launcher_requests import (
        AddLauncherRequest,
        ListLaunchersRequest,
        RemoveLauncherRequest,
    )
    from punt_lux.wire.operations.launcher_results import LauncherAdded, LauncherList
    from punt_lux.wire.operations.menu_results import Ok

__all__ = ["LauncherOps"]


@runtime_checkable
class LauncherOps(Protocol):
    """Add, list and remove the launchers of one machine's terminal daemon."""

    def add_launcher(
        self, request: AddLauncherRequest | OpError, *, scope: Scope
    ) -> LauncherAdded | OpError:
        """Add a launcher until the daemon stops."""
        ...

    def list_launchers(
        self, request: ListLaunchersRequest | OpError, *, scope: Scope
    ) -> LauncherList | OpError:
        """List the launchers and what is wrong with their file."""
        ...

    def remove_launcher(
        self, request: RemoveLauncherRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Remove an added launcher."""
        ...
