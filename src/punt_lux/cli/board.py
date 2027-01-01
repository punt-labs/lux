"""Read and append immutable local Room entries from the command line."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, final

import typer
from pydantic import ValidationError

from punt_lux.client.facade import LuxClient
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.operations.board import BoardPost
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from punt_lux.wire.operations.board import LocalBoard

board_app = typer.Typer(
    help="Your current Room's local blackboard.", no_args_is_help=True
)


@final
class BoardCommands:
    """Pass JSON to the same client used by Python callers."""

    __slots__ = ()

    @staticmethod
    @board_app.command("read")
    def read() -> None:
        """Print the current Room's local entries as JSON."""
        try:
            BoardCommands._emit(asyncio.run(LuxClient.connect().board.read()))
        except HubUnavailableError as exc:
            raise typer.BadParameter(str(exc)) from exc

    @staticmethod
    @board_app.command("append")
    def append(post: str) -> None:
        """Append JSON with request_id, kind, payload and optional parent_id."""
        try:
            request = BoardPost.model_validate_json(post)
            BoardCommands._emit(asyncio.run(LuxClient.connect().board.append(request)))
        except ValidationError as exc:
            raise typer.BadParameter(OpError.from_validation(exc).reason) from exc
        except HubUnavailableError as exc:
            raise typer.BadParameter(str(exc)) from exc

    @staticmethod
    def _emit(result: LocalBoard | OpError) -> None:
        if isinstance(result, OpError):
            typer.echo(result.reason, err=True)
            raise typer.Exit(1)
        typer.echo(result.render())
