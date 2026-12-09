"""FrameRequest -- everything one ``frame remove`` or ``frame end`` call needs.

``execute``/``__call__`` are called directly by two different surfaces (the
MCP tool and the library/CLI accessor); naming their shared input as one type
documents the call once instead of at each call site.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.wire.operations import Scope
    from punt_lux.wire.ops import Ctx, FrameOps

__all__ = ["FrameRequest"]


@final
@dataclass(frozen=True, slots=True)
class FrameRequest:
    """The command context, the frame to act on, and the scope acting on it."""

    ctx: Ctx[FrameOps]
    frame_id: str  # the caller's own name, or a Hub frame id; the Hub resolves it
    scope: Scope
