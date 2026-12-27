"""Machine-local opt-in terminal daemon: install, uninstall, status and restart."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

import typer

from punt_lux.cli.terminal_launcher import launcher_app
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.service.terminal_report import TerminalReport
from punt_lux.service.terminal_service import TerminalService

terminal_app = typer.Typer(help="Manage the Lux terminal daemon and its launchers.")
terminal_app.add_typer(launcher_app, name="launcher")


class TerminalCommands:
    @staticmethod
    def _action(operation: Callable[[], str]) -> None:
        try:
            typer.echo(operation())
        except RuntimeError as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error

    @staticmethod
    @terminal_app.command("enable", hidden=True, deprecated=True)
    @terminal_app.command()
    def install() -> None:
        """Enable on this machine: install/start the supervised owner and launcher."""
        TerminalCommands._action(TerminalService().enable)

    @staticmethod
    @terminal_app.command("disable", hidden=True, deprecated=True)
    @terminal_app.command()
    def uninstall() -> None:
        """Disable here: stops held programs and removes supervisor registration."""
        TerminalCommands._action(TerminalService().disable)

    @staticmethod
    @terminal_app.command()
    def restart(
        *,
        end_programs: Annotated[
            bool,
            typer.Option("--end-programs", help="End every terminal and start afresh."),
        ] = False,
    ) -> None:
        """Take the installed build; running programs stay where they are."""
        TerminalCommands._action(
            lambda: TerminalService().restart(end_programs=end_programs)
        )

    @staticmethod
    @terminal_app.command()
    def status() -> None:
        """Say whether the daemon runs and how many terminals it holds.

        Also says how many have a frame in Lux. Starts nothing and changes nothing.
        """
        if not TerminalService().is_active:
            typer.echo("luxd-pty not running")
            return
        report = TerminalReport(LuxHome.resolve().pty_socket)
        typer.echo(f"luxd-pty running: {report.sentence()}")
