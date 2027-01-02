"""Publish an outside file as passive data without a normal scene fallback."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, NoReturn

import typer

from punt_lux.client.report_job import ReportJob, ReportRefusedError
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from punt_lux.cli._shared import OutputFlags


def outside() -> bool:
    """Determine whether the CLI lacks a terminal origin."""
    return not TerminalOrigin.from_environment(os.environ)


def publish(
    name: str, raw: dict[str, object], flags: OutputFlags, *, fresh: bool
) -> None:
    """Report outcomes without printing the receipt or submitted content."""
    flags.apply_logging()
    try:
        ReportJob.local(name).publish(raw, fresh=fresh)
    except ReportRefusedError as exc:
        _fail(str(exc), flags)
    except PermissionError:
        _fail("Report unavailable. Use lux scene resubmit after closure.", flags)
    except (ValueError, OSError):
        _fail("Report failed. Check Hub availability and passive elements.", flags)
    if not flags.quiet:
        typer.echo('{"kind":"ok"}' if flags.json else "Report accepted")


def _fail(reason: str, flags: OutputFlags) -> NoReturn:
    message = (
        json.dumps({"code": "rejected", "reason": reason}) if flags.json else reason
    )
    typer.echo(message, err=True)
    raise typer.Exit(1) from None
