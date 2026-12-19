"""OwnerSequence — the process nonce and the counters an owner stamps on what it sends.

The nonce is drawn once per owner process. A restarted owner keeps its connection
identity but draws a new nonce and restarts its counters, so the Hub tells the
requests and pushes of the new process from those of the old by the pair.
"""

from __future__ import annotations

import secrets
from typing import Self, final

from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId

__all__ = ["OwnerSequence"]


@final
class OwnerSequence:
    """Number the shows and pushes of one owner process."""

    _nonce: str
    _requests: int
    _pushes: int
    __slots__ = ("_nonce", "_pushes", "_requests")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._nonce = secrets.token_hex(8)
        self._requests = 0
        self._pushes = 0
        return self

    def next_request(self) -> ShowRequestId:
        """Return the id of the next show this process sends."""
        self._requests += 1
        return ShowRequestId(nonce=self._nonce, number=self._requests)

    def next_push(self) -> PushNumber:
        """Return the number of the next push this process makes."""
        self._pushes += 1
        return PushNumber(nonce=self._nonce, number=self._pushes)
