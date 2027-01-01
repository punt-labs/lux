"""FilesOperations — relay a request to open a path to the Files daemon."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from pydantic import ValidationError

from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.files_results import (
    FilesCheckouts,
    FilesOpened,
    FilesScenes,
)

if TYPE_CHECKING:
    from punt_lux.operations.room_requests import RoomAccess
    from punt_lux.operations.services import ServiceOperations
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.files_requests import OpenFilesRequest
    from punt_lux.wire.operations.service_results import RelayReply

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

    def scenes(self, scope: Scope) -> FilesScenes | OpError:
        """Read a single snapshot of the current listener's bound windows."""
        if self._rooms:
            store = self._rooms.store
            with store.write_lock():
                if store.files.authentic(scope):
                    ids = store.files.scenes(scope.connection_id)
                    return FilesScenes(scene_ids=ids)
        return OpError(code="rejected", reason="Files provider unavailable")

    def checkouts(self, scope: Scope) -> FilesCheckouts | OpError:
        """Keep filesystem probes outside the lock and recheck before disclosure."""
        denied = OpError(code="rejected", reason="Files provider unavailable")
        if self._rooms is None:
            return denied
        store = self._rooms.store
        with store.write_lock():
            if not store.files.authentic(scope):
                return denied
        roots = store.files.checkouts()
        with store.write_lock():
            if not store.files.authentic(scope):
                return denied
            return FilesCheckouts(roots=roots)

    def open_files(
        self, request: OpenFilesRequest | OpError, *, scope: Scope
    ) -> FilesOpened | OpError:
        """Show what ``request`` names, or say why not."""
        if isinstance(request, OpError):
            return request
        if self._rooms is None:
            return self._result(self._services.relay(request.relayed(), scope=scope))
        if not self._services.identified(scope):
            return OpError.identification_required(
                "call session_identify first to open a path in Files"
            )
        ticket = self._rooms.begin(scope)
        if isinstance(ticket, OpError):
            return ticket
        try:
            reply = self._services.relay(request.relayed(), scope=scope, files=ticket)
            return ticket.commit(ticket.request_id, lambda: self._result(reply))
        finally:
            self._rooms.retire(ticket)

    def _result(self, reply: RelayReply | OpError) -> FilesOpened | OpError:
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
