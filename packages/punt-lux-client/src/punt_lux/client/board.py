"""Async access to the current Room's immutable blackboard."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, final
from urllib.parse import urlencode

from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_reply import RestReply
from punt_lux.wire.operations.board import LocalBoard

if TYPE_CHECKING:
    from punt_lux.client._rest_transport import _RestTransport
    from punt_lux.wire.operations.board import BoardPost
    from punt_lux.wire.operations.common import OpError


@final
@dataclass(frozen=True, slots=True)
class BoardAccessor:
    """Read and append through the client's normal REST connection."""

    _transport: _RestTransport

    async def read(self, after: str | None = None) -> LocalBoard | OpError:
        """Return a page of Room entries, optionally following next_after."""
        path = "/board" if after is None else "/board?" + urlencode({"after": after})
        return await self._send(HttpCall.read(path, self._transport.headers))

    async def append(self, post: BoardPost) -> LocalBoard | OpError:
        """Append once; keep the same request ID if the reply is lost."""
        return await self._send(HttpCall.post("/board", post, self._transport.headers))

    async def _send(self, call: HttpCall) -> LocalBoard | OpError:
        response = await asyncio.to_thread(self._transport.http.request, call)
        return RestReply(response).read(LocalBoard)
