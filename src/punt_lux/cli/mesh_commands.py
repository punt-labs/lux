"""Local CLI requests to the Hub's private Room control socket."""

from __future__ import annotations

import json
import socket
from typing import final

import typer

from punt_lux.kernel.hub_paths import HubPaths

__all__ = ["mesh_app"]

mesh_app = typer.Typer(
    no_args_is_help=True, help="Manage Room sharing through the local Hub."
)


@final
class _Control:
    """Address only the recorded local Hub, never an arbitrary API endpoint."""

    __slots__ = ()

    @staticmethod
    def _request(payload: dict[str, object]) -> str:
        paths = HubPaths()
        pid = paths.pid_file.recorded_pid()
        if pid is None:
            raise ValueError("Start your local Hub before changing Room sharing.")
        path = paths.dir / f"mesh-{pid}.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(5)
            sock.connect(str(path))
            sock.sendall(json.dumps(payload).encode() + b"\n")
            with sock.makefile("rb") as response:
                line = response.readline(4096)
        if not line.endswith(b"\n"):
            raise ValueError("Incomplete Hub response; check lux hub mesh status.")
        return line.decode().strip()

    @classmethod
    def run(cls, action: str, **options: object) -> None:
        """Print the Hub's decision, surfacing failed persistence to the operator."""
        try:
            response = cls._request({"action": action, **options})
        except OSError as exc:
            typer.echo(
                f"Cannot reach local Room controls: {exc}. "
                "Check the running Hub and its Display TLS configuration.",
                err=True,
            )
            raise typer.Exit(1) from None
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(1) from None
        if response.startswith(("Error:", "Warning:")):
            typer.echo(response, err=True)
            raise typer.Exit(1)
        typer.echo(response)


@mesh_app.command("on")
def enable(
    *,
    layout: str = typer.Option(..., help="Saved Display layout ID."),
    host: str = typer.Option(..., help="Private numeric listener address."),
    port: int = typer.Option(..., min=1, max=65535, help="Dedicated peer port."),
) -> None:
    """Share all notes in the layout with its participating Hubs."""
    _Control.run("on", layout=layout, host=host, port=port)


@mesh_app.command("off")
def disable() -> None:
    """Withdraw this Hub from its current layout, even with the Display closed."""
    _Control.run("off")


@mesh_app.command("status")
def status() -> None:
    """Show this Hub's saved choice, introductions and any unsaved withdrawal."""
    _Control.run("status")
