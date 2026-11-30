"""The wire and snapshot versions a terminal peer announces in its hello."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Self

from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HelloVersions:
    """The pair of versions two terminal peers must share to talk."""

    wire: int
    snapshot: str

    @classmethod
    def current(cls) -> Self:
        """Return the versions this build speaks."""
        return cls(WIRE_VERSION, snapshot_version())

    @classmethod
    def of_hello(cls, hello: HelloRequest) -> Self:
        """Return the versions a peer announced in ``hello``."""
        return cls(hello.version, hello.snapshot_version)

    def hello(self, request_id: int) -> HelloRequest:
        """Return the hello request that announces these versions."""
        return HelloRequest(request_id, self.wire, self.snapshot)

    def require_peer(self, theirs: HelloVersions) -> None:
        """Accept a peer announcing ``theirs``, or log both pairs and refuse.

        Raises:
            ValueError: ``theirs`` differs from these versions.
        """
        if theirs != self:
            logger.warning(
                "terminal client refused: client speaks %s, this daemon speaks %s",
                theirs,
                self,
            )
            raise ValueError("wire/model/snapshot mismatch; restart client and daemon")

    def __str__(self) -> str:
        return f"wire {self.wire}, snapshot {self.snapshot}"
