"""Manage Lux registrations with the selected local hosts."""

from __future__ import annotations

import subprocess
from typing import Annotated
from zipfile import BadZipFile

import typer

from punt_lux.installation.host_selection import HostSelection
from punt_lux.installation.transaction import Transaction

__all__ = ["_PLUGIN_ID", "install", "uninstall"]

_PLUGIN_ID = "lux@punt-labs"
_Plugins = Annotated[
    str | None,
    typer.Option("--plugins", help="Comma-separated claude,pi,opencode,devin or none."),
]


def _change(
    plugins: _Plugins, *, removing: bool, dry_run: bool, no_plugin: bool = False
) -> None:
    try:
        selection = HostSelection.requested(
            plugins, removing=removing, no_plugin=no_plugin
        )
        transaction = Transaction(selection)
        result = transaction.execute(dry_run=dry_run)
    except (
        OSError,
        BadZipFile,
        subprocess.TimeoutExpired,
        ValueError,
        RuntimeError,
    ) as exc:
        typer.echo(f"Lux: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(result)


def install(
    plugins: _Plugins = None,
    *,
    no_plugin: bool = False,
    dry_run: bool = False,
    non_interactive: bool = False,
) -> None:
    """Install Lux for detected or explicitly selected hosts."""
    if not non_interactive:
        typer.echo("Lux host selection")
    _change(plugins, removing=False, no_plugin=no_plugin, dry_run=dry_run)


def uninstall(plugins: _Plugins = None, *, dry_run: bool = False) -> None:
    """Remove only registrations owned by the Lux installer."""
    _change(plugins, removing=True, dry_run=dry_run)
