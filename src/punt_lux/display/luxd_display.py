"""luxd-display — the Lux display window process entry point.

Boots the ImGui render loop that renders the Hub's replicated UI. This is
the top-level executable launchd/systemd invoke directly — ``binary_name``
on :data:`~punt_lux.service.DISPLAY_SPEC` resolves to it. ``lux display
serve`` (``punt_lux.cli.display``) execs this entry point through the service
launcher for interactive/manual use; the two entry points share one implementation.

This module requires the ``[display]`` extra — installing ``luxd-display``
implies it. Lifecycle clients check for the extra before launching this process.
"""

from __future__ import annotations

import argparse
import logging
import signal
from typing import final

from punt_lux.display.display_process import DisplayProcess
from punt_lux.service.entry_runtime import DaemonRuntime

__all__ = ["DisplayEntryPoint"]

logger = logging.getLogger(__name__)


@final
class DisplayEntryPoint:
    """Namespace for the ``luxd-display`` executable's boot sequence."""

    __slots__ = ()

    @staticmethod
    def serve(socket: str | None, *, test_auto_click: bool = False) -> None:
        """Start the Lux display server (the ImGui render loop process). Blocks.

        ``socket`` is the display's own listen path; ``None`` resolves the
        session default via :class:`DisplayPaths`.
        """
        with DaemonRuntime("luxd-display").run():
            # A Python handler runs only on the main thread, which sits in ImGui's
            # native loop and never reaches it while the window is hidden. Only the
            # kernel's default action can stop a stuck Display, so the logging
            # runtime's handlers are removed before the render loop starts. The
            # layout save catches them again only while a change waits.
            for number in (signal.SIGTERM, signal.SIGHUP):
                signal.signal(number, signal.SIG_DFL)
            logger.info("SIGTERM and SIGHUP keep their default action")
            logger.info("Starting Display")
            DisplayProcess(socket, test_auto_click=test_auto_click).run()
            logger.info("Display stopped")

    @staticmethod
    def main() -> None:
        """Boot luxd-display — the top-level executable launchd/systemd invoke."""
        parser = argparse.ArgumentParser(description="Lux display window server")
        parser.add_argument("--socket", "-s", default=None, help="Socket path")
        parser.add_argument(
            "--test-auto-click",
            action="store_true",
            help="Auto-fire click events for buttons (testing)",
        )
        args = parser.parse_args()
        DisplayEntryPoint.serve(args.socket, test_auto_click=args.test_auto_click)
