"""Run pytest and show live results beside its Lux terminal."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer

from punt_lux.build.runner import BuildDisplayError, BuildRunner
from punt_lux.client.rest_transport import HubUnavailableError


def build(
    ctx: typer.Context,
    *,
    frame_id: Annotated[
        str | None, typer.Option(help="Override the results frame ID.")
    ] = None,
    title: Annotated[str, typer.Option(help="Results frame title.")] = "Build Results",
    once: Annotated[bool, typer.Option(help="Exit after pytest finishes.")] = False,
) -> None:
    """Run pytest here and show its live results. Put pytest arguments after --."""
    try:
        code = asyncio.run(BuildRunner(frame_id, title, tuple(ctx.args)).run(once=once))
    except (BuildDisplayError, HubUnavailableError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    except KeyboardInterrupt as exc:
        raise typer.Exit(code=130) from exc
    raise typer.Exit(code=code)
