"""Run pytest and show live results beside its Lux terminal."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux_test.pytest_harness import PytestHarness
from punt_lux_test.runner import BuildDisplayError, BuildRunner

app = typer.Typer(add_completion=False)


@app.command(context_settings={"allow_extra_args": True})
def run(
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
        harness = PytestHarness(tuple(ctx.args))
        code = asyncio.run(BuildRunner(frame_id, title, harness).run(once=once))
    except (BuildDisplayError, HubUnavailableError) as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    except KeyboardInterrupt as exc:
        raise typer.Exit(code=130) from exc
    raise typer.Exit(code=code)


def main() -> None:
    """Start the standalone test-results applet."""
    app()
