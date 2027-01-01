"""Remove the caller's frame content or report why it could not be removed."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.window_rights import WindowRights
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.menu_results import Ok

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.wire.model.scope import Scope

__all__ = ["FrameRemover"]


@final
class FrameRemover:
    """Resolve the caller's own local frame name and tear it down, or refuse."""

    _display: HubDisplay
    _replicator: DirtyMarker
    __slots__ = ("_display", "_replicator")

    def __new__(cls, display: HubDisplay, replicator: DirtyMarker) -> Self:
        self = super().__new__(cls)
        self._display = display
        self._replicator = replicator
        return self

    def remove_for(self, local_id: str, scope: Scope) -> Ok | OpError:
        """Only the registered maintenance session can remove a Files binding."""
        with self._display.write_lock():
            try:
                frame = self._display.frames.frame_id_for_local(
                    local_id, connection=scope.connection_id
                )
            except ValueError as exc:
                return OpError(code="invalid_request", reason=str(exc))
            files = self._display.files
            bound = frame is not None and files.bound(SceneId(frame))
            if (scope.files_session or bound) and not (
                bound and files.authentic(scope)
            ):
                return OpError(code="not_found", reason="no such Files frame")
            rights = WindowRights(self._display, scope)
            if frame and not (rights.matches_end(frame) and rights.frame(frame)):
                return OpError(code="not_found", reason="Window unavailable")
            return self.remove(local_id, scope.connection_id)

    def remove(self, local_id: str, owner: ConnectionId) -> Ok | OpError:
        """Tear down ``owner``'s own ``local_id`` frame; report truthfully otherwise.

        Resolved through :meth:`FrameLifecycle.frame_id_for_local` against
        ``owner`` -- the same choke point every other write in this domain
        composes at. An unresolved name means ``owner`` never recorded a
        presentation under it, whether because no such frame exists at all or
        because it belongs to a different connection; the two are
        indistinguishable from here (DES-086's composition already refuses
        the collision), so both report the identical ``not_found`` rather
        than a blanket success that removed nothing. A ``local_id`` that
        cannot compose at all -- blank, or carrying the unit separator --
        raises `ValueError` from that same composition step; caught here and
        reported as the caller's own malformed input rather than an
        unhandled fault.
        """
        try:
            frame_id = self._display.frames.frame_id_for_local(
                local_id, connection=owner
            )
        except ValueError as exc:
            return OpError(code="invalid_request", reason=str(exc))
        if frame_id is None:
            return OpError(code="not_found", reason=f"no frame named {local_id!r}")
        for scene_id in self._display.frames.remove_frame(frame_id):
            self._replicator.mark_dirty(scene_id)
        return Ok()
