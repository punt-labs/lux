"""``lux frame`` -- end a frame as its close button does, or remove its content."""

from __future__ import annotations

from typing import Annotated

import typer

from punt_lux.cli._shared import (
    AgentFlag,
    AsFlag,
    JsonFlag,
    KindFlag,
    NameFlag,
    OutputFlags,
    QuietFlag,
    RepoFlag,
    VerboseFlag,
    connect_client,
    identity_from_flags,
    run,
    scope_for,
)
from punt_lux.commands import Ctx, FrameOps, frame_remove
from punt_lux.commands._frame_request import FrameRequest
from punt_lux.commands.frame_end import frame_end
from punt_lux.commands.frame_reads import FrameReads

frame_app = typer.Typer(
    name="frame",
    help="Read local Room frames, end or remove a frame.",
    no_args_is_help=True,
)

__all__ = ["frame_app"]


def _reads() -> FrameReads:
    who = identity_from_flags(as_=None, kind=None, name=None, repo=None, agent=None)
    return FrameReads(connect_client(identity=who), scope_for(who))


@frame_app.command("ls")
def ls(
    *,
    json_out: JsonFlag = False,
    verbose: VerboseFlag = False,
    quiet: QuietFlag = False,
) -> None:
    """List frames in the current local Room, including minimized panels."""
    run(
        _reads().listing(), OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet)
    )


@frame_app.command("inspect")
def inspect(
    frame_id: Annotated[str, typer.Argument(help="Frame ID from lux frame ls.")],
    *,
    json_out: JsonFlag = False,
    verbose: VerboseFlag = False,
    quiet: QuietFlag = False,
) -> None:
    """Print a local Room frame's public contents as JSON."""
    run(
        _reads().inspect(frame_id),
        OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet),
    )


@frame_app.command("remove")
def remove(
    frame_id: Annotated[str, typer.Argument(help="Frame id to remove.")],
    *,
    as_: AsFlag = None,
    kind: KindFlag = None,
    name: NameFlag = None,
    repo: RepoFlag = None,
    agent: AgentFlag = None,
    json_out: JsonFlag = False,
    verbose: VerboseFlag = False,
    quiet: QuietFlag = False,
) -> None:
    """Remove a frame's content: tear down its scenes on the Hub."""
    flags = OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet)
    who = identity_from_flags(as_=as_, kind=kind, name=name, repo=repo, agent=agent)
    ctx: Ctx[FrameOps] = Ctx(ops=connect_client(identity=who), identity=who)
    run(frame_remove(FrameRequest(ctx, frame_id, scope_for(who))), flags)


@frame_app.command("end")
def end(
    frame_id: Annotated[
        str, typer.Argument(help="Frame to end: your own name for it, or its Hub id.")
    ],
    *,
    as_: AsFlag = None,
    kind: KindFlag = None,
    name: NameFlag = None,
    repo: RepoFlag = None,
    agent: AgentFlag = None,
    json_out: JsonFlag = False,
    verbose: VerboseFlag = False,
    quiet: QuietFlag = False,
) -> None:
    """End a frame as its close button does: run the frame's declared end action."""
    flags = OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet)
    who = identity_from_flags(as_=as_, kind=kind, name=name, repo=repo, agent=agent)
    ctx: Ctx[FrameOps] = Ctx(ops=connect_client(identity=who), identity=who)
    run(frame_end(FrameRequest(ctx, frame_id, scope_for(who))), flags)
