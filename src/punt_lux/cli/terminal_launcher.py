"""``lux terminal launcher add|ls|remove`` -- the programs a Lux terminal can start."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from punt_lux.cli._connection import connect_launcher
from punt_lux.cli._shared import (
    JsonFlag,
    OutputFlags,
    QuietFlag,
    VerboseFlag,
    identity_from_flags,
    run,
    scope_for,
)
from punt_lux.commands import Ctx
from punt_lux.commands.terminal_launcher_add import terminal_launcher_add
from punt_lux.commands.terminal_launcher_ls import terminal_launcher_ls
from punt_lux.commands.terminal_launcher_remove import terminal_launcher_remove
from punt_lux.wire.operations.launcher_requests import (
    AddLauncherRequest,
    ListLaunchersRequest,
    RemoveLauncherRequest,
)

if TYPE_CHECKING:
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.ops.launchers import LauncherOps

__all__ = ["launcher_app"]

HostFlag = Annotated[
    str | None, typer.Option("--host", help="Machine to ask; default: this one.")
]


class LauncherCommands:
    """The ``lux terminal launcher`` verbs, registered on :data:`launcher_app`."""

    @staticmethod
    def _identity() -> ClientIdentity:
        return identity_from_flags(
            as_=None, kind=None, name=None, repo=None, agent=None
        )

    @staticmethod
    def _ctx(identity: ClientIdentity) -> Ctx[LauncherOps]:
        return Ctx(ops=connect_launcher(identity=identity), identity=identity)

    @staticmethod
    def add(
        name: str = typer.Argument(help="Name shown in the Terminals menu."),
        command: str = typer.Argument(help="Command line to run, in quotes."),
        *,
        cwd: str = typer.Option("", help="Directory to start in; default: home."),
        host: HostFlag = None,
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """Add a launcher, if terminals.toml sets allow_runtime_launchers = true."""
        identity = LauncherCommands._identity()
        # On this machine, a relative path means the caller's directory.
        if host is None and cwd and not cwd.startswith("~"):
            cwd = str(Path.cwd() / cwd)
        request = AddLauncherRequest.parse(name, command, cwd, host)
        ctx = LauncherCommands._ctx(identity)
        run(
            terminal_launcher_add(ctx, request, scope=scope_for(identity)),
            OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet),
        )

    @staticmethod
    def ls(
        *,
        host: HostFlag = None,
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """List the launchers, their file and its problems."""
        identity = LauncherCommands._identity()
        request = ListLaunchersRequest.parse(host)
        ctx = LauncherCommands._ctx(identity)
        run(
            terminal_launcher_ls(ctx, request, scope=scope_for(identity)),
            OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet),
        )

    @staticmethod
    def remove(
        name: str = typer.Argument(help="Name of a launcher added with add."),
        *,
        host: HostFlag = None,
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """Remove a launcher added with add."""
        identity = LauncherCommands._identity()
        request = RemoveLauncherRequest.parse(name, host)
        ctx = LauncherCommands._ctx(identity)
        run(
            terminal_launcher_remove(ctx, request, scope=scope_for(identity)),
            OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet),
        )


launcher_app = typer.Typer(
    name="launcher",
    help="Add, list and remove the programs a Lux terminal can start.",
    no_args_is_help=True,
)
launcher_app.command("add")(LauncherCommands.add)
launcher_app.command("ls")(LauncherCommands.ls)
launcher_app.command("remove")(LauncherCommands.remove)
