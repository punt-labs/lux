"""Register checkout integration, diagnostics, and Claude Code hook commands."""

from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import typer

from punt_lux.cli._shared import (
    JsonFlag,
    OutputFlags,
    QuietFlag,
    VerboseFlag,
)
from punt_lux.cli.hook_cli import HookCommands
from punt_lux.cli.registry import PLUGIN_ID
from punt_lux.cli.repo_enablement import RepoCommands
from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.service.hooks import emit, handle_session_start

if TYPE_CHECKING:
    from punt_lux.service.doctor_checks import CheckReporter


class RootCommands:
    @staticmethod
    def register(app: typer.Typer) -> None:
        hooks = typer.Typer(hidden=True)
        app.add_typer(hooks, name="hook")
        hooks.command("session-start")(RootCommands.session_start)
        RepoCommands.register(app)
        app.command()(RootCommands.status)
        app.command()(RootCommands.doctor)

    @staticmethod
    def session_start() -> None:
        """Return display context without waiting for hook stdin to close."""
        if (checkout := Checkout.find(Path.cwd())) is None:
            return
        if not (state := checkout.reported_state()).enabled:
            if state.unreadable:
                typer.echo(state.describe(), err=True)
            return
        HookCommands.configure_logging()
        # A committed marker, or one older than the list, is learned here.
        EnabledCheckouts.sync(checkout)
        emit(handle_session_start())

    @staticmethod
    def status(
        socket: str | None = typer.Option(None, "--socket", "-s", help="Socket path"),
        *,
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """Check whether the display server is running."""
        from punt_lux.service.display_paths import DisplayPaths

        OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet).apply_logging()
        dp = DisplayPaths(Path(socket) if socket else None)
        line = dp.running_status_line()
        if not quiet:
            print(RepoCommands.status_line())
            print(
                line[:1].upper() + line[1:]
                if line
                else f"Display not running at {dp.socket_path}"
            )
        raise typer.Exit(code=0 if line else 1)

    @staticmethod
    def doctor(
        socket: str | None = typer.Option(None, "--socket", "-s", help="Socket path"),
        *,
        host: Literal["claude", "opencode", "pi", "both", "none"] = "claude",
        # Accepted for surface parity; verbose/quiet not currently distinguished
        # in this command, and its output has no JSON payload yet.
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """Check installation health."""
        from punt_lux.service.doctor_report import OPTIONAL, DoctorReport

        OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet).apply_logging()
        _check = DoctorReport()
        RootCommands._environment(_check, socket)
        RootCommands._hosts(_check, host)
        _check(OPTIONAL, RepoCommands.status_line(), required=False)
        if json_out:
            print(_check.render_json())
        elif not quiet:
            print(_check.render())
        raise typer.Exit(code=int(_check.failed > 0))

    @staticmethod
    def _environment(_check: CheckReporter, socket: str | None) -> None:
        from punt_lux.service.display_foreground import DisplayForeground
        from punt_lux.service.display_paths import DisplayPaths
        from punt_lux.service.doctor_checks import EnvironmentChecks
        from punt_lux.service.doctor_report import FAIL, OK, OPTIONAL

        # Python version
        v = sys.version_info
        if v >= (3, 13):
            _check(OK, f"Python {v.major}.{v.minor}.{v.micro}")
        else:
            _check(
                FAIL,
                f"Python {v.major}.{v.minor}.{v.micro} (requires 3.13+)",
            )

        # imgui-bundle (part of display extras)
        try:
            import_module("imgui_bundle")
            import_module("imgui_bundle.imgui")

            _check(OK, "imgui-bundle installed")
        except ImportError:
            _check(
                OPTIONAL,
                "imgui-bundle not installed (run: "
                f"{DisplayForeground.INSTALL_COMMAND})",
                required=False,
            )

        # Fonts and the plugin are the machine's business, not lux's — advisory
        # either way, so a missing one never fails the run.
        checks = EnvironmentChecks(_check, PLUGIN_ID)
        checks.fonts()

        # Display server
        dp = DisplayPaths(Path(socket) if socket else None)
        path = dp.socket_path
        if dp.is_running():
            _check(OK, f"Display server running at {path}")
        else:
            _check(OPTIONAL, f"Display server not running at {path}", required=False)

    @staticmethod
    def _hosts(_check: CheckReporter, host: str) -> None:
        from punt_lux.service.doctor_checks import EnvironmentChecks
        from punt_lux.service.opencode_doctor import OpenCodeDoctor

        if host == "pi":
            from punt_lux.service.pi_doctor import PiDoctor

            PiDoctor(_check).report()
            return
        if host in ("claude", "both"):
            claude = EnvironmentChecks(_check, PLUGIN_ID)
            claude.plugin()
            claude.wake()
        if host in ("opencode", "both"):
            OpenCodeDoctor(_check).report()
