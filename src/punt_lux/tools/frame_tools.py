"""The MCP tools that act on a frame: remove its content, or end it."""

from __future__ import annotations

import asyncio

from punt_lux.commands import Ctx as CommandCtx, FrameOps, frame_remove as remove_cmd
from punt_lux.commands._frame_request import FrameRequest
from punt_lux.commands.frame_end import frame_end as end_cmd
from punt_lux.tools import tools as _core
from punt_lux.tools.server import mcp
from punt_lux.wire.operations import Ok, OpError
from punt_lux.wire.operations.frame_end import FrameEndResult

__all__ = ["frame_end", "frame_remove"]


def _request(frame_id: str) -> FrameRequest:
    """Build the request both frame tools run, for this session's caller."""
    ctx: CommandCtx[FrameOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    return FrameRequest(ctx, frame_id, _core.scope())


@mcp.tool(name="frame_remove")
def frame_remove(frame_id: str) -> Ok | OpError:
    """Remove the caller's own ``frame_id``: tear down its scenes on the Hub.

    A foreign, missing, or malformed id is a named error, never a false success.
    """
    return asyncio.run(remove_cmd.execute(_request(frame_id)))


@mcp.tool(name="frame_end")
def frame_end(frame_id: str) -> FrameEndResult | OpError:
    """End ``frame_id`` as its close button does: run the frame's declared end action.

    ``frame_id`` is your own name for a frame you showed, or a frame's Hub id as
    ``list_frames`` shows it. The result's ``outcome`` is ``removed`` when the Hub
    removed the frame's scenes, or ``owner_asked`` when the end request was handed
    to the frame's owner: the owner then ends the content and clears its scenes,
    so the frame may still be on screen when this returns. If the owner's
    connection drops while the request is still pending, the Hub removes the
    content and keeps the end owed only if that showing is still current.

    Refusals: ``invalid_request`` for a blank name, ``not_found`` for an unknown
    frame, ``rejected`` for a frame declared ``end_action: none`` or whose owner
    is already being asked, ``provider_unavailable`` (retryable; call again) when
    the owner is busy, and ``fault`` when the request could not be sent.
    """
    return asyncio.run(end_cmd.execute(_request(frame_id)))
