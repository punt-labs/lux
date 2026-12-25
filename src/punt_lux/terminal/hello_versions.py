"""The wire and snapshot versions a terminal peer announces in its hello."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, Self

from punt_lux.kernel.peer_text import PeerText
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest


@dataclass(frozen=True, slots=True)
class HelloVersions:
    """The pair of versions two terminal peers must share to talk."""

    wire: int
    snapshot: str

    # Each command is run where that process runs, which may be another host.
    RESTART_TERMINAL: ClassVar[str] = (
        "Run `lux terminal restart` on the terminal daemon's host. "
        "This ends the programs in its open terminals."
    )
    RESTART_DISPLAY: ClassVar[str] = "Run `lux display restart` on the Display's host."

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
        """Accept a peer announcing ``theirs``, or refuse naming the fix and both pairs.

        Raises:
            ValueError: ``theirs`` differs from these versions.
        """
        if theirs != self:
            raise ValueError(
                f"{self._remedy(theirs)} "
                f"wire/model/snapshot mismatch: client speaks {theirs.quoted()}, "
                f"server speaks {self.quoted()}"
            )

    def _remedy(self, client: HelloVersions) -> str:
        """Return the command that updates the older side.

        A snapshot name does not say which side is older, so equal wires name both.
        """
        if client.wire > self.wire:
            return self.RESTART_TERMINAL
        if client.wire < self.wire:
            return self.RESTART_DISPLAY
        return f"{self.RESTART_DISPLAY} If that does not help: {self.RESTART_TERMINAL}"

    def quoted(self) -> str:
        """Return the versions with the snapshot quoted, escaped and capped."""
        return f"wire {self.wire}, snapshot '{PeerText(self.snapshot).field()}'"

    def __str__(self) -> str:
        return f"wire {self.wire}, snapshot {self.snapshot}"
