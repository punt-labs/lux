"""The wire and snapshot versions a terminal peer announces in its hello."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest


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

    def reply(self) -> dict[str, object]:
        """Return the hello reply body that announces these versions."""
        return {"version": self.wire, "snapshot_version": self.snapshot}

    def require_peer(self, theirs: HelloVersions) -> None:
        """Accept a peer announcing ``theirs``, or refuse naming both pairs.

        Raises:
            ValueError: ``theirs`` differs from these versions.
        """
        if theirs != self:
            raise ValueError(
                f"wire/model/snapshot mismatch: client speaks {theirs.quoted()}, "
                f"server speaks {self.quoted()}; restart client and daemon"
            )

    def quoted(self) -> str:
        """Return the versions with the snapshot quoted, escaped and capped.

        A peer chooses its snapshot string, so it must not reach a log line or
        a screen with raw newlines or unbounded length.
        """
        return f"wire {self.wire}, snapshot {self.snapshot[:64]!r}"

    def __str__(self) -> str:
        return f"wire {self.wire}, snapshot {self.snapshot}"
