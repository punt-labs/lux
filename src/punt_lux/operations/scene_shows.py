"""Admit a scene show before decoding and commit it under the same authority."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.click_launches import WindowPermit
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.operations.files_write import FilesWrite
from punt_lux.operations.reports import ReportOperations
from punt_lux.operations.scene_installer import SceneInstaller
from punt_lux.operations.scene_submission import SceneSubmission
from punt_lux.operations.terminal_windows import TerminalWindows
from punt_lux.operations.wire_tree import WireTreeDecoder
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.operations.room_requests import RoomAccess, RoomRequest
    from punt_lux.operations.scene_deps import SceneOperationsDeps
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.render import RenderRequest
    from punt_lux.wire.operations.scene_results import SceneShown

__all__ = ["SceneShows"]


@dataclass(frozen=True, slots=True)
class _Admission:
    """Keep the installing owner paired with the approval for this one show."""

    owner: Scope
    ticket: RoomRequest | WindowPermit | FilesWrite | None = None

    @classmethod
    def files(
        cls, rooms: RoomAccess, scope: Scope, request: RenderRequest
    ) -> Self | OpError:
        """Retain Files' listener credential while using the permit's placement."""
        ticket = FilesWrite.begin(rooms, scope, request)
        if isinstance(ticket, OpError):
            return ticket
        if ticket.permit:
            scope = ticket.permit.provider_scope(scope)
        return cls(scope, ticket)

    @classmethod
    def provider(
        cls, rooms: RoomAccess | None, scope: Scope, permit: str
    ) -> Self | OpError:
        """Reject an ambiguous launch before consulting the delegated request."""
        if rooms is None or scope.launch:
            return OpError(code="rejected", reason="Files authorization unavailable")
        ticket = rooms.provider_request(scope, permit)
        if isinstance(ticket, OpError):
            return ticket
        return cls(ticket.provider_scope(scope), ticket)

    @classmethod
    def window(
        cls, rooms: RoomAccess, scope: Scope, frame: str, scene: str
    ) -> Self | OpError:
        """Ask for this exact window or a resident show in the caller's Room."""
        ticket = rooms.begin_show(scope, frame, scene)
        return ticket if isinstance(ticket, OpError) else cls(scope, ticket)

    def refused(self, error: OpError) -> OpError:
        """Consume a resident request even when decoding failed during the visit."""
        ticket = self.ticket
        if ticket and not isinstance(ticket, (WindowPermit, FilesWrite)):
            return ticket.commit(ticket.request_id, lambda: error)
        return error

    def commit(
        self,
        rooms: RoomAccess | None,
        submission: SceneSubmission,
        show: Callable[[], SceneShown | OpError],
    ) -> SceneShown | OpError:
        """Recheck the original permission immediately around the store write."""
        ticket = self.ticket
        if ticket is None:
            return show()
        if isinstance(ticket, FilesWrite):
            return ticket.install(show)
        if isinstance(ticket, WindowPermit):
            if rooms is None:
                return OpError(code="rejected", reason="Room access unavailable")
            return rooms.show_window(ticket, self.owner, submission, show)
        return ticket.install(self.owner, submission, show)


@final
class SceneShows:
    """Install wire and prebuilt scenes through one owner-aware store write."""

    _display: HubDisplay
    _replicator: DirtyMarker
    _rooms: RoomAccess | None
    _decoder: WireTreeDecoder
    _installer: SceneInstaller
    __slots__ = ("_decoder", "_display", "_installer", "_replicator", "_rooms")

    def __new__(cls, deps: SceneOperationsDeps, rooms: RoomAccess | None) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._display = deps.display
        self._replicator = deps.replicator
        self._decoder = WireTreeDecoder(deps.element_factory)
        self._installer = SceneInstaller(deps.display, deps.replicator)
        return self

    @property
    def reports(self) -> ReportOperations:
        """Share the decoder with reports without registering a connection."""
        return ReportOperations(self._display, self._decoder, self._replicator)

    def render(self, request: RenderRequest, scope: Scope) -> SceneShown | OpError:
        """Admit before decode. Terminal maintenance holds the lock throughout."""
        if self._rooms and TerminalMaintenance.permits(scope.connection_id):
            with self._display.write_lock():
                windows = TerminalWindows(self._display, scope)
                if not windows.accepts(request):
                    return windows.refused()
                return self._decode(request, _Admission(scope))
        admission = self._admit(request, scope)
        if isinstance(admission, OpError):
            return admission
        return self._decode(request, admission)

    def _admit(self, request: RenderRequest, scope: Scope) -> _Admission | OpError:
        if scope.files_session and self._rooms:
            return _Admission.files(self._rooms, scope, request)
        if request.files_permit is not None:
            return _Admission.provider(self._rooms, scope, request.files_permit)
        if not self._rooms:
            return _Admission(scope)
        return _Admission.window(
            self._rooms, scope, request.frame_key(), request.scene_id
        )

    def _decode(
        self, request: RenderRequest, admission: _Admission
    ) -> SceneShown | OpError:
        elements = self._decoder.decode(request.elements, admission.owner.connection_id)
        if isinstance(elements, OpError):
            return admission.refused(elements)
        submission = SceneSubmission.of(
            elements,
            request.scene_id,
            request.presentation(),
            request.frame_ttl(),
            request.show_request(),
        ).pushed(request.push_number())
        return self._install(submission, admission)

    def install(
        self, submission: SceneSubmission, scope: Scope
    ) -> SceneShown | OpError:
        """Admit a prebuilt tree against its own scene and frame names."""
        if not self._rooms:
            return self._install(submission, _Admission(scope))
        admission = _Admission.window(
            self._rooms, scope, submission.presentation.frame_id, submission.name
        )
        if isinstance(admission, OpError):
            return admission
        return self._install(submission, admission)

    def _install(
        self, submission: SceneSubmission, admission: _Admission
    ) -> SceneShown | OpError:
        def show() -> SceneShown | OpError:
            with self._display.arriving_as(admission.owner):
                return self._installer.install(submission, owner=admission.owner)

        return admission.commit(self._rooms, submission, show)
