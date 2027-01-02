"""Render the current Room's public frame results as JSON."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING

from punt_lux.commands._faults import render_fault
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames
    from punt_lux.wire.ops.frame import FrameReadOps


@dataclass(frozen=True, slots=True)
class FrameReads:
    """Run reads under one client identity."""

    _ops: FrameReadOps
    _scope: Scope

    async def listing(self) -> CommandResult:
        """List frames with the IDs needed by inspect."""
        return self._render(
            await asyncio.to_thread(self._ops.list_frames, scope=self._scope)
        )

    async def inspect(self, frame_id: str) -> CommandResult:
        """Read a frame by its listed ID."""
        return self._render(
            await asyncio.to_thread(
                self._ops.inspect_frame, frame_id, scope=self._scope
            )
        )

    @staticmethod
    def _render(result: FrameInspection | RoomFrames | OpError) -> CommandResult:
        if isinstance(result, OpError):
            return render_fault(result)
        return CommandResult(
            text=result.model_dump_json(indent=2),
            json_data=result.model_dump(mode="json"),
        )
