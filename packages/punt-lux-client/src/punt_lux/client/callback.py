"""Register callbacks through the client session's REST connection."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.client._rest_transport import _RestTransport
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.operations import Ok, OpError


@final
class CallbackAccessor:
    """Register callbacks delivered through the same session's listener."""

    _rest: _RestTransport
    _identity: ClientIdentity
    __slots__ = ("_identity", "_rest")

    def __new__(cls, rest: _RestTransport, identity: ClientIdentity) -> Self:
        """Bind callback registration to this transport and identity."""
        self = super().__new__(cls)
        self._rest = rest
        self._identity = identity
        return self

    async def register(
        self,
        callback_id: str,
        label: str,
        frame_id: str | None = None,
        shortcut: str = "",
        *,
        leading: bool = False,
        folder: str = "",
        project: str = "",
    ) -> Ok | OpError:
        """Register a menu callback for this session.

        Args:
            frame_id: Applet-only frame to raise locally on click. Omit for
                agent callbacks that only notify the listener.
            shortcut: The chord that fires the command, as a menu spells it
                (``Mod+Return``); empty for none.
            leading: List this command above the session's others.
            folder: Host menu folder for a named terminal program.
            project: Absolute checkout path for a project launcher.
        """
        return await asyncio.to_thread(
            self._rest.register_callback,
            callback_id,
            label,
            frame_id,
            shortcut,
            leading=leading,
            folder=folder,
            project=project,
        )

    async def unregister(self, callback_id: str) -> Ok | OpError:
        """Withdraw one of this session's menu callbacks; one already gone is ``Ok``."""
        return await asyncio.to_thread(self._rest.unregister_callback, callback_id)
