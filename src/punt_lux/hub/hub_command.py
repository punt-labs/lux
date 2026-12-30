"""Process command line for starting a Hub."""

from __future__ import annotations

import argparse
import ssl
from typing import Protocol

from punt_lux.hub.cross_host_link import CrossHostEndpoint
from punt_lux.kernel.hub_defaults import DEFAULT_HUB_PORT
from punt_lux.kernel.logging_config import process_diagnostics
from punt_lux.service.proctitle import set_process_title
from punt_lux.trust.display_tls_settings import DisplayTlsSettings


class _Serve(Protocol):
    def __call__(
        self, *, host: str, port: int, remote_display: CrossHostEndpoint | None
    ) -> None: ...


def run_hub_command(serve: _Serve) -> None:
    """Parse launch options and serve under the Hub's process diagnostics."""
    parser = argparse.ArgumentParser(description="Lux session hub daemon")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address")
    parser.add_argument("--port", type=int, default=DEFAULT_HUB_PORT, help="Bind port")
    DisplayTlsSettings.add_arguments(parser)
    args = parser.parse_args()
    try:
        tls = DisplayTlsSettings.from_args(args, role="hub")
        remote_display = (
            None
            if tls is None
            else CrossHostEndpoint(
                tls.host, tls.port, tls.context(ssl.Purpose.SERVER_AUTH)
            )
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    with process_diagnostics("daemon", "luxd-hub"):
        set_process_title("luxd-hub")
        serve(host=args.host, port=args.port, remote_display=remote_display)
