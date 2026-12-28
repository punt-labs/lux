"""``lux display screenshot`` -- save the Display's next frame on this machine.

Its own module, so the folder the picture is written to stays out of
``cli/display.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from punt_lux.cli._shared import (
    JsonFlag,
    OutputFlags,
    QuietFlag,
    VerboseFlag,
    connect_client,
    identity_from_flags,
    run,
)
from punt_lux.cli.screenshot_folder import ScreenshotFolder
from punt_lux.commands import Ctx, display_screenshot

if TYPE_CHECKING:
    import typer

    from punt_lux.commands import ScreenshotOps

__all__ = ["DisplayScreenshotCommand"]


@final
class DisplayScreenshotCommand:
    """The screenshot verb, and the folder on this machine it saves into."""

    __slots__ = ()

    @classmethod
    def register(cls, app: typer.Typer) -> None:
        """Add screenshot to app."""
        app.command("screenshot")(cls.screenshot)

    @staticmethod
    def screenshot(
        *,
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """Capture the next painted frame to a PNG on this machine."""
        flags = OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet)
        identity = identity_from_flags(
            as_=None, kind=None, name=None, repo=None, agent=None
        )
        ctx: Ctx[ScreenshotOps] = Ctx(
            ops=connect_client(identity=identity), identity=identity
        )
        keep = ScreenshotFolder.beside_display_socket().keep
        run(display_screenshot(ctx, keep), flags)
