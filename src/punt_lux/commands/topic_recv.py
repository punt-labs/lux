"""``topic recv`` -- take the next business event for the caller's session.

Text shape matches the shipped ``recv`` MCP tool byte-for-byte:
``"event:<topic>:<json-payload>"`` for a delivered event, ``"none"`` for an
empty inbox or an elapsed wait. A zero ``RecvWait`` never waits and the
caller polls on its own schedule; a longer one parks on the inbox for at most
that long and returns the moment an event arrives.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_error
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from punt_lux.wire.operations import Scope
    from punt_lux.wire.operations.pubsub import Received
    from punt_lux.wire.operations.recv_wait import RecvWait
    from punt_lux.wire.ops import Ctx, TopicOps


@final
class TopicRecvCommand:
    """Take the next business event waiting for the caller's session, or none."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(
        self, ctx: Ctx[TopicOps], *, scope: Scope, wait: RecvWait
    ) -> Received | OpError:
        """Return the next event for ``scope`` (``event=None`` when none arrives).

        The wait parks on the session inbox without holding a thread, so the
        event loop and other sessions stay free for its whole length.
        """
        return await ctx.ops.receive(scope=scope, wait=wait)

    async def __call__(
        self, ctx: Ctx[TopicOps], *, scope: Scope, wait: RecvWait
    ) -> CommandResult:
        """Run :meth:`execute` and render its outcome into the shared envelope."""
        result = await self.execute(ctx, scope=scope, wait=wait)
        if isinstance(result, OpError):
            return render_error(result)
        return self._render(result)

    @staticmethod
    def _render(result: Received) -> CommandResult:
        """Render a received event, or the empty inbox, in the shipped text shape."""
        if result.event is None:
            return CommandResult(text="none", json_data={"event": None})
        payload = json.dumps(result.event.payload, sort_keys=True)
        return CommandResult(
            text=f"event:{result.event.topic}:{payload}",
            json_data={
                "event": {
                    "topic": result.event.topic,
                    "payload": dict(result.event.payload),
                }
            },
        )


topic_recv: TopicRecvCommand = TopicRecvCommand()
