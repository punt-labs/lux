"""FilesOperations — relay a request to open a path to the Files daemon."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from pydantic import ValidationError

from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.files_results import FilesOpened

if TYPE_CHECKING:
    from punt_lux.operations.room_requests import RoomAccess
    from punt_lux.operations.services import ServiceOperations
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.files_requests import OpenFilesRequest

__all__ = ["FilesOperations"]


@final
class FilesOperations:
    """Ask Files to open a path; the daemon decides what may be shown."""

    _services: ServiceOperations
    _rooms: RoomAccess | None
    __slots__ = ("_rooms", "_services")

    def __new__(
        cls, services: ServiceOperations, rooms: RoomAccess | None = None
    ) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._services = services
        return self

    def open_files(
        self, request: OpenFilesRequest | OpError, *, scope: Scope
    ) -> FilesOpened | OpError:
        """Show what ``request`` names, or say why not."""
        if isinstance(request, OpError):
            return request
        ticket = self._rooms.begin(scope) if self._rooms else None
        if isinstance(ticket, OpError):
            return ticket
        result = self._open(request, scope)
        return ticket.commit(ticket.request_id, lambda: result) if ticket else result

    def _open(self, request: OpenFilesRequest, scope: Scope) -> FilesOpened | OpError:
        reply = self._services.relay(request.relayed(), scope=scope)
        if isinstance(reply, OpError):
            return self._advised(reply)
        try:
            return FilesOpened.model_validate(reply.payload)
        except ValidationError as exc:
            return OpError.from_reply(exc)

    @staticmethod
    def _advised(error: OpError) -> OpError:
        """Return ``error`` saying what the caller can do about it."""
        if error.code == "provider_unavailable":
            reason = "Files is not running; start it with `lux-files install`"
        elif error.code == "timeout":  # Files goes on working on the request
            reason = (
                "Files is slow to answer; the page may still open; "
                "look before asking again"
            )
        else:
            return error
        return error.model_copy(update={"reason": reason})
