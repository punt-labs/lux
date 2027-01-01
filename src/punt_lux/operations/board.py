"""Authorize each local blackboard operation at the point of use."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import nullcontext
from dataclasses import dataclass
from ipaddress import ip_address
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.hub.room_board import BoardConflictError, InvalidBoardRowError, RoomBoard
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.operations.board import LocalBoard
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from punt_lux.hub.room_board import BoardSeat
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.board import BoardPost, BoardRow


logger = logging.getLogger(__name__)


class BoardAccess(Protocol):
    """Supply the trusted process and its current local seat, or deny access."""

    def hold(self, scope: Scope) -> AbstractContextManager[BoardSeat | None]:
        """Pin the authenticated placement until the read or commit completes."""
        ...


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

    def read(self, *, scope: Scope) -> LocalBoard | OpError:
        """List the current Room's local history."""
        return self._run(scope, self.store.read)

    def append(self, post: BoardPost, *, scope: Scope) -> LocalBoard | OpError:
        """Append as the verified writer and return just that receipt."""
        return self._run(scope, lambda seat: (self.store.append(seat, post),))

    @staticmethod
    def _local(scope: Scope) -> bool:
        try:
            return (
                scope.is_contact and ip_address(scope.client_host.address).is_loopback
            )
        except ValueError:
            return False

    def _run(
        self, scope: Scope, action: Callable[[BoardSeat], tuple[BoardRow, ...]]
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
                return LocalBoard(room_id=seat.room_id, rows=action(seat))
        except BoardConflictError as exc:
            return OpError(code="rejected", reason=str(exc))
        except InvalidBoardRowError as exc:
            return OpError(code="invalid_request", reason=str(exc))
        except (OSError, sqlite3.Error, ValueError) as exc:
            # Paths, validation errors and row contents must stay private.
            logger.error("Local board storage failed (%s)", type(exc).__name__)
            return OpError(
                code="fault",
                reason="Local blackboard unavailable; retain the request ID",
            )
