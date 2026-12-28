"""``display screenshot`` -- capture the display's next painted frame as a PNG."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, final

from punt_lux.commands._faults import render_error, render_screenshot_fault
from punt_lux.commands._result import CommandResult
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from punt_lux.wire.operations.display_probe import Screenshot
    from punt_lux.wire.ops import Ctx, ScreenshotOps


@final
class DisplayScreenshotCommand:
    """Capture the next painted frame; the result carries the picture itself."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    async def execute(self, ctx: Ctx[ScreenshotOps]) -> Screenshot | OpError:
        """Return the typed screenshot, or the error the display answered with."""
        return await asyncio.to_thread(ctx.ops.screenshot)

    async def __call__(
        self, ctx: Ctx[ScreenshotOps], keep: Callable[[Screenshot], Path]
    ) -> CommandResult:
        """Capture, have ``keep`` save the picture, and name where it put it.

        A refused capture renders through :func:`render_screenshot_fault`; a
        picture that cannot be saved renders as ``"error: <reason>"``.
        """
        shot = await self.execute(ctx)
        if isinstance(shot, OpError):
            return render_screenshot_fault(shot)
        try:
            path = keep(shot)
        except OSError as exc:
            reason = f"cannot save the screenshot: {exc}"
            return render_error(OpError(code="fault", reason=reason))
        size = shot.model_dump(exclude={"kind", "png"})
        return CommandResult(text=str(path), json_data={"path": str(path), **size})


display_screenshot: DisplayScreenshotCommand = DisplayScreenshotCommand()
