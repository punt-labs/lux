"""Publish an outside file as passive data without a normal scene fallback."""

from __future__ import annotations

import os

import typer

from punt_lux.client.report_job import ReportJob
from punt_lux.wire.model.terminal_origin import TerminalOrigin


def outside() -> bool:
    """Determine whether the CLI lacks a terminal origin."""
    return not TerminalOrigin.from_environment(os.environ)


def publish(name: str, raw: dict[str, object], *, fresh: bool) -> None:
    """Report outcomes without printing the receipt or submitted content."""
    try:
        ReportJob.local(name).publish(raw, fresh=fresh)
    except PermissionError:
        typer.echo(
            "Report unavailable. Use lux scene resubmit after closure.", err=True
        )
        raise typer.Exit(1) from None
    except (ValueError, OSError):
        typer.echo(
            "Report failed. Check Hub availability and passive elements.", err=True
        )
        raise typer.Exit(1) from None
