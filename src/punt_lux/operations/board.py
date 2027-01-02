"""Authorize each local blackboard operation at the point of use."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from ipaddress import ip_address
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.hub.room_board import (
    BoardConflictError,
    BoardPage,
    BoardSeat,
    InvalidBoardRowError,
    RoomBoard,
)
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.operations.board import LocalBoard
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from contextlib import AbstractContextManager

    from punt_lux.hub.room_placement import RoomPlacements
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.board import BoardPost


logger = logging.getLogger(__name__)


class BoardAccess(Protocol):
    """Supply the trusted process and its current local seat, or deny access."""

    def hold(self, scope: Scope) -> AbstractContextManager[BoardSeat | None]:
        """Pin the authenticated placement until the read or commit completes."""
        ...


@final
@dataclass(frozen=True, slots=True)
class PlacedWriters:
    """Keep the verified writer's placement pinned until the board operation ends."""

    placements: RoomPlacements

    @contextmanager
    def hold(self, scope: Scope) -> Generator[BoardSeat | None]:
        """Resolve identity and layout from the Hub for this request only."""
        with self.placements.hold(scope) as seat:
            yield BoardSeat(*seat) if seat else None


@final
class Unplaced:
    """Deny access when no local placement authority is installed."""

    __slots__ = ()

    def hold(self, scope: Scope) -> nullcontext[None]:
        """Never treat a declared client name or origin as proof of placement."""
        del scope
        return nullcontext()


@final
@dataclass(frozen=True, slots=True)
class BoardOperations:
    """Share the same authorization and failure behavior across every adapter."""

    store: RoomBoard
    access: BoardAccess

    @classmethod
    def local(cls, access: BoardAccess) -> Self:
        """Use the Hub's private durable directory, independent of its socket."""
        return cls(RoomBoard(HubPaths().dir / "room-board.db"), access)

    def read(self, *, scope: Scope, after: str | None = None) -> LocalBoard | OpError:
        """List the current Room's local history."""
        return self._run(scope, "read", lambda seat: self.store.page(seat, after))

    def append(self, post: BoardPost, *, scope: Scope) -> LocalBoard | OpError:
        """Append as the verified writer and return just that receipt."""
        return self._run(
            scope, "append", lambda seat: BoardPage((self.store.append(seat, post),))
        )

    @staticmethod
    def _local(scope: Scope) -> bool:
        try:
            return (
                scope.is_contact and ip_address(scope.client_host.address).is_loopback
            )
        except ValueError:
            return False

    def _run(
        self, scope: Scope, operation: str, action: Callable[[BoardSeat], BoardPage]
    ) -> LocalBoard | OpError:
        denied = OpError(
            code="rejected", reason="A current local Room seat is required"
        )
        if not self._local(scope):
            return denied
        try:
            with self.access.hold(scope) as seat:
                if (
                    not seat
                    or not seat.layout_id
                    or not seat.room_id
                    or not seat.author
                ):
                    return denied
                coverage = self.store.coverage.report(seat.layout_id)
                page = action(seat)
                return LocalBoard(
                    room_id=seat.room_id,
                    rows=page.rows,
                    next_after=page.next_after,
                    status=coverage.status,
                    peers=coverage.peers,
                )
        except BoardConflictError as exc:
            return OpError(code="rejected", reason=str(exc))
        except InvalidBoardRowError as exc:
            return OpError(code="invalid_request", reason=str(exc))
        except (OSError, sqlite3.Error, ValueError) as exc:
            # Paths, validation errors and row contents must stay private.
            code = getattr(exc, "sqlite_errorname", getattr(exc, "errno", "validation"))
            logger.error(
                "Board %s failed (%s, %s)", operation, type(exc).__name__, code
            )
            return OpError(
                code="fault",
                reason="Local blackboard unavailable; retain the request ID",
            )
