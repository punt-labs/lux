"""Resolve the synchronous Hub client at a CLI boundary."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, NoReturn

import typer

from punt_lux.client.facade import LuxClient
from punt_lux.client.rest_transport import HubUnavailableError

if TYPE_CHECKING:
    from collections.abc import Coroutine

    from punt_lux.client._sync_ops import SyncOps
    from punt_lux.commands._result import CommandResult
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.ops import ServiceOps
    from punt_lux.wire.ops.display_perf import DisplayPerfOps
    from punt_lux.wire.ops.launchers import LauncherOps

logger = logging.getLogger(__name__)


def connect_client(
    *, identity: ClientIdentity | None = None, timeout: float = 2.0
) -> SyncOps:
    """Return the Hub client for this identity, or report a CLI connection error."""
    return _connect(identity, timeout).sync


def connect_service(
    *, identity: ClientIdentity | None = None, timeout: float = 2.0
) -> ServiceOps:
    """Return the service operations for this identity, or report a CLI error."""
    return _connect(identity, timeout).service.sync


def connect_launcher(
    *, identity: ClientIdentity | None = None, timeout: float = 2.0
) -> LauncherOps:
    """Return the launcher operations for this identity, or exit the CLI."""
    return _connect(identity, timeout).terminal.launcher.sync


def connect_perf(
    *, identity: ClientIdentity | None = None, timeout: float = 2.0
) -> DisplayPerfOps:
    """Return the frame-readout operations for this identity, or exit the CLI."""
    return _connect(identity, timeout).display.perf_sync


def _connect(identity: ClientIdentity | None, timeout: float) -> LuxClient:
    """Build the client, turning an unreachable Hub into a CLI exit."""
    try:
        if identity is not None:
            return LuxClient.for_identity(identity, timeout=timeout)
        return LuxClient.connect(timeout=timeout)
    except HubUnavailableError as exc:
        _exit_unavailable(exc)


def drive(coro: Coroutine[object, object, CommandResult]) -> CommandResult:
    """Run a command to its result; a Hub stalling mid-request exits the CLI."""
    try:
        return asyncio.run(coro)
    except HubUnavailableError as exc:
        _exit_unavailable(exc)


def _exit_unavailable(exc: HubUnavailableError) -> NoReturn:
    """Print the Hub's one actionable sentence and exit non-zero."""
    logger.info("CLI %s failed: %s", command_path(), exc)
    typer.echo(str(exc), err=True)
    raise typer.Exit(code=1) from None


def command_path() -> str:
    """Name the running CLI command (``lux ping``) without its arguments."""
    try:  # typer 0.24+ vendors click; earlier typer runs on click itself
        from typer._click.globals import get_current_context
    except ImportError:
        return _click_command_path()
    context = get_current_context(silent=True)
    return context.command_path if context is not None else "lux"


def _click_command_path() -> str:
    """Name the running command from click's own context stack."""
    from click import get_current_context

    context = get_current_context(silent=True)
    return context.command_path if context is not None else "lux"
