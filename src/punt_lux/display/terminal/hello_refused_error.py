"""The daemon refused this Display's hello; redialling at once cannot succeed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.terminal.hello_versions import HelloVersions

if TYPE_CHECKING:
    from punt_lux.wire.stream.replies import FailureReply


class HelloRefusedError(ConnectionError):
    """The daemon named a reason for refusing the hello, such as a version mismatch."""

    @classmethod
    def from_reply(cls, reply: FailureReply) -> Self:
        """Return the refusal, led by the command that fixes a version mismatch.

        A daemon rejects a hello only for its versions, so the code identifies the
        mismatch. A daemon whose reason names no ``lux`` command is older than this
        Display, which makes the daemon the side to restart.
        """
        if reply.code != "rejected" or "`lux " in reply.error:
            return cls(reply.error)
        return cls(f"{HelloVersions.RESTART_TERMINAL} {reply.error}")
