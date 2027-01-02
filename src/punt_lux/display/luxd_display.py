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
import ssl
from typing import final

from punt_lux.display.connection.cross_host_leg import CrossHostLeg
from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.display.display_process import DisplayProcess
from punt_lux.service.entry_runtime import DaemonRuntime
from punt_lux.trust.display_tls_settings import DisplayTlsSettings

__all__ = ["DisplayEntryPoint"]

logger = logging.getLogger(__name__)


@final
class DisplayEntryPoint:
    """Namespace for the ``luxd-display`` executable's boot sequence."""

    __slots__ = ()

    @staticmethod
    def serve(
        socket: str | None,
        *,
        test_auto_click: bool = False,
        cross_host: CrossHostListener | None = None,
    ) -> None:
        """Start the Lux display server (the ImGui render loop process). Blocks.

        ``socket`` is the display's own listen path; ``None`` resolves the
        session default via :class:`DisplayPaths`. A supplied ``cross_host``
        listener is additional to that path.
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
            if cross_host is None:
                DisplayProcess(socket, test_auto_click=test_auto_click).run()
            else:
                cross_host.log_bound_address()
                DisplayProcess(
                    socket,
                    test_auto_click=test_auto_click,
                    cross_host=CrossHostLeg(cross_host),
                ).run()
            logger.info("Display stopped")

    @staticmethod
    def main() -> None:
        """Boot luxd-display — the top-level executable launchd/systemd invoke."""
        parser = argparse.ArgumentParser(description="Lux display window server")
        DisplayTlsSettings.add_arguments(parser)
        parser.add_argument("--socket", "-s", default=None, help="Socket path")
        parser.add_argument(
            "--test-auto-click",
            action="store_true",
            help="Auto-fire click events for buttons (testing)",
        )
        args = parser.parse_args()
        try:
            listener = DisplayEntryPoint._listener(args)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        if listener is None:
            DisplayEntryPoint.serve(args.socket, test_auto_click=args.test_auto_click)
            return
        try:
            DisplayEntryPoint.serve(
                args.socket,
                test_auto_click=args.test_auto_click,
                cross_host=listener,
            )
        finally:
            listener.shutdown()

    @staticmethod
    def _listener(args: argparse.Namespace) -> CrossHostListener | None:
        tls = DisplayTlsSettings.from_args(args, role="display")
        if tls is None:
            return None
        address = tls.bind_address()
        listener = CrossHostListener(tls.context(ssl.Purpose.CLIENT_AUTH))
        listener.setup(address, tls.port)
        if not DisplayTlsSettings.has_explicit_settings(args):
            listener.watch_remote(DisplayTlsSettings.trust_directory())
        return listener
