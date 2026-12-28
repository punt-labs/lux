"""Play Three in a Row on a running Lux Display. Close the frame to quit."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING, Never
from uuid import uuid4

from native_board import Board

from punt_lux.client import LuxClient
from punt_lux.client.end_server import EndServer
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.frame_generation import FrameGeneration

logger = logging.getLogger(__name__)


class RejoinRequiredError(HubUnavailableError):
    """A fresh handshake must settle any close owed to this owner."""


async def wait_to_retry(closed: asyncio.Event, delay: float) -> None:
    """Let closing the frame interrupt the retry delay."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(closed.wait(), delay)


def report_failure(error: OpError) -> Never:
    """Retry unavailable services, but surface a permanent refusal."""
    if error.may_clear() or error.code in ("display_unavailable", "timeout"):
        raise HubUnavailableError(error.reason)
    raise RuntimeError(error.reason)


async def show(
    client: LuxClient, board: Board, closed: asyncio.Event, *, opening: bool
) -> None:
    """Redraw from the current match without reopening a closed frame."""
    theme = await client.display.get_theme()
    if isinstance(theme, OpError):
        report_failure(theme)
    if closed.is_set():
        return
    render = asyncio.create_task(
        client.scene.show(board.render(theme.theme, opening=opening))
    )
    try:
        result = await asyncio.shield(render)
    except asyncio.CancelledError:
        # REST runs on a worker thread. Let it finish before clearing the scene.
        await asyncio.gather(render, return_exceptions=True)
        raise
    if isinstance(result, OpError):
        if result.frame_gone() and not closed.is_set():
            # A missing frame can mean a new Hub or an undelivered close.
            # Only a new listener handshake can distinguish the two.
            raise RejoinRequiredError(result.reason)
        if not closed.is_set():
            report_failure(result)


async def clear(client: LuxClient, board: Board) -> None:
    """Remove only this match on exit, even after an interrupted turn."""
    try:
        result = await client.scene.clear(board.name)
    except HubUnavailableError:
        logger.warning("Lux is offline; the owned frame will expire with its lease.")
    else:
        if isinstance(result, OpError):
            logger.warning("Could not clear the board: %s", result.reason)


async def redraw_requested(changed: asyncio.Event, closed: asyncio.Event) -> bool:
    """A close during a retry can arrive before the next wait starts."""
    if not closed.is_set():
        await changed.wait()
        changed.clear()
    return not closed.is_set()


async def play() -> None:
    """Keep the local match authoritative; retry rendering, never a move."""
    board = Board(f"crosses-{uuid4().hex}")
    changed = asyncio.Event()
    closed = asyncio.Event()

    async def end(frame: str, _generation: FrameGeneration) -> None:
        if frame == board.name:
            closed.set()
            changed.set()

    def receive(topic: str, payload: Mapping[str, object]) -> None:
        if not closed.is_set() and board.accept(topic, payload):
            changed.set()

    identity = ClientIdentity(
        kind="app", name=board.name, friendly="Games", lease_ttl=60
    )
    ends = EndServer(end)
    client = LuxClient.for_identity(identity, ends=ends)
    listener = client.listener(
        on_callback=lambda _name: None,
        on_event=receive,
        on_connect=changed.set,
        ends=ends,
    )
    listener.subscribe(
        *(f"{board.name}.{action}" for action in ("move", "easy", "reset"))
    )
    opening = True
    delay = 0.5
    async with asyncio.TaskGroup() as tasks:
        leg = tasks.create_task(listener.listen())
        try:
            while await redraw_requested(changed, closed):
                try:
                    await show(client, board, closed, opening=opening)
                except HubUnavailableError as exc:
                    logger.warning("Waiting for Lux: %s", exc)
                    await wait_to_retry(closed, delay)
                    delay = min(30, delay * 2)
                    if isinstance(exc, RejoinRequiredError):
                        leg.cancel()
                        await asyncio.gather(leg, return_exceptions=True)
                        changed.clear()
                        # The listener processes owed ends before on_connect.
                        if not closed.is_set():
                            leg = tasks.create_task(listener.listen())
                    else:
                        changed.set()
                else:
                    opening = False
                    delay = 0.5
        finally:
            closed.set()
            leg.cancel()
            await clear(client, board)


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(play())
