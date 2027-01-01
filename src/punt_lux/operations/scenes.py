"""SceneOperations — render, update, and clear a caller's own scenes.

These are the Hub-owned scene mutations as a *caller* makes them. Each takes a typed
request and returns a discriminated result. The store and the replicator are given at
construction, and element decode is a connection-scoped factory the presentation layer
wires in, so the class runs against real collaborators in a test without the process.

Every operation here is scoped: the caller owns what it writes, and reaching the
Hub at all is that connection's contact, so a show registers the caller's session
and renews its lease. Removing a frame's content is a distinct concern, not one of
the caller's own scenes -- see :class:`~punt_lux.operations.frame_removal.FrameRemover`.

A patch-style ``update`` against a quarantined scene is refused: the scene is
unchanged, so nothing about it has become safe to render.
``render``/``install`` are the
recovery path instead — a wholesale replace is a different tree, presumed
fixed, and ``HubDisplay.replace_scene`` lifts the quarantine as part of
installing it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.scene_writer import HubSceneWriter, SceneScope
from punt_lux.hub.write_result import WriteRejected
from punt_lux.operations.composition_boundary import CompositionBoundary
from punt_lux.operations.scene_clearing import SceneClearer
from punt_lux.operations.scene_installer import SceneInstaller
from punt_lux.operations.scene_submission import SceneSubmission
from punt_lux.operations.wire_tree import WireTreeDecoder
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId, Topic
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import Cleared, SceneShown

if TYPE_CHECKING:
    from punt_lux.hub.hub import Hub
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.quarantine_record import QuarantineRecord
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.operations.room_requests import RoomAccess, RoomRequest
    from punt_lux.operations.scene_deps import SceneOperationsDeps
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.patches import UpdateRequest
    from punt_lux.wire.operations.render import RenderRequest

__all__ = ["SceneOperations"]


@final
class SceneOperations:
    """Install, patch, and clear the calling connection's scenes in ``HubDisplay``."""

    _display: HubDisplay
    _replicator: DirtyMarker
    _hub: Hub
    _decoder: WireTreeDecoder
    _installer: SceneInstaller
    _clearer: SceneClearer
    _rooms: RoomAccess | None
    __slots__ = (
        "_clearer",
        "_decoder",
        "_display",
        "_hub",
        "_installer",
        "_replicator",
        "_rooms",
    )

    def __new__(
        cls, deps: SceneOperationsDeps, rooms: RoomAccess | None = None
    ) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._display = deps.display
        self._replicator = deps.replicator
        self._hub = deps.hub
        self._decoder = WireTreeDecoder(deps.element_factory)
        self._installer = SceneInstaller(deps.display, deps.replicator)
        self._clearer = SceneClearer(deps.display, deps.replicator)
        return self

    def render(
        self, request: RenderRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Decode the wire tree in the caller's scope, install it, or reject it.

        A refusal at any step is recorded against the show's request id, so its
        owner reads ``dropped`` rather than ``unknown``.
        """
        if isinstance(request, OpError):
            return request
        result = self._render(request, scope)
        if isinstance(result, OpError):
            self._display.frames.refused(scope.connection_id, request.show_request())
        return result

    def _render(self, request: RenderRequest, scope: Scope) -> SceneShown | OpError:
        """Decode and install ``request`` in the caller's scope."""
        ticket = self._rooms.begin(scope) if self._rooms else None
        if isinstance(ticket, OpError):
            return ticket
        elements = self._decoder.decode(request.elements, scope.connection_id)
        if isinstance(elements, OpError):
            return (
                ticket.commit(ticket.request_id, lambda: elements)
                if ticket
                else elements
            )
        return self._install(
            SceneSubmission.of(
                elements,
                request.scene_id,
                request.presentation(),
                request.frame_ttl(),
                request.show_request(),
            ).pushed(request.push_number()),
            scope=scope,
            ticket=ticket,
        )

    def install(
        self, submission: SceneSubmission, *, scope: Scope
    ) -> SceneShown | OpError:
        """Install a tree the caller submitted, recording its contact first.

        The shared path for the wire-decode surface (``render``) and the Hub-side
        conveniences that *construct* their tree. Showing a scene is the caller
        reaching the Hub, so the call registers the caller's session and renews its
        lease: a client that only ever shows is still a client, and stays one for
        as long as it keeps showing.
        """
        ticket = self._rooms.begin(scope) if self._rooms else None
        if isinstance(ticket, OpError):
            return ticket
        return self._install(submission, scope, ticket)

    def _install(
        self, submission: SceneSubmission, scope: Scope, ticket: RoomRequest | None
    ) -> SceneShown | OpError:
        def show() -> SceneShown | OpError:
            with self._display.arriving_as(scope):
                return self._installer.install(submission, owner=scope)

        rooms = self._rooms
        if rooms is None or ticket is None:
            return show()
        return ticket.commit(
            ticket.request_id, lambda: rooms.install(scope, submission, show)
        )

    def update(
        self, scene_id: str, request: UpdateRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Apply a patch batch to the store, or return why it was rejected.

        A quarantined target is rejected before the writer ever sees it: a patch
        is not the recovery path (only a wholesale ``render``/``install`` lifts a
        quarantine), so leaving the scene untouched and reporting why is the
        correct answer both here (the pull path — the caller learns on its very
        next write) and for any other agent subscribed to the scene (the push
        path — fanned out on the caller's own topic scope, see
        :meth:`_notify_quarantine`). Otherwise the writer keeps its ownership and
        field-legality rejections; a rejected batch leaves the store untouched.

        The quarantine check and the writer's ``apply`` share one write-lock
        hold, so the sequence "quarantine-record was None, then apply the
        patch" is atomic against a replicator-thread quarantine landing in
        between: without the shared hold, a check-then-act race silently
        converts "reject" into "accepted-but-never-rendered" the moment
        attribution quarantines the scene between the two calls.
        An absent scene is ``not_found`` (the frame is gone: stop updating it); every
        other refusal is ``rejected`` (the frame is still shown), so the code is read
        from the store, never from the cause of the refusal.
        Publication happens after the lock is released to keep subscriber
        fan-out off the store lock. ``scene_id`` is composed against the
        caller's own connection before it ever reaches the store — the same
        choke point every write in this class already goes through — so a
        caller can only ever patch a scene it is the connection for (DES-086).
        """
        if isinstance(request, OpError):
            return request
        sid = CompositionBoundary.compose_or_reject(
            lambda: SceneId(ConnectionScopedId.compose(scope.connection_id, scene_id))
        )
        if isinstance(sid, OpError):
            return sid
        record: QuarantineRecord | None
        with self._display.write_lock():
            if not self._display.scene_roots(sid) or (
                self._rooms and not self._rooms.readable(scope, sid)
            ):
                return OpError(
                    code="not_found", reason=f"scene {scene_id!r} is not shown"
                )
            record = self._display.quarantine_record(sid)
            if record is None:
                return self._apply_patches(sid, scene_id, request, scope)
        self._notify_quarantine(scene_id, record, scope)
        return OpError(code="rejected", reason=record.describe(scene_id))

    def _apply_patches(
        self, sid: SceneId, scene_id: str, request: UpdateRequest, scope: Scope
    ) -> SceneShown | OpError:
        """Replay ``request`` through the writer and mark the scene for resend.

        Called under the write lock the caller holds. The writer's own rejection
        message names the composed store key via repr() (its unit separator is
        escaped text there, not the raw byte), so it is restated with the caller's
        own raw name, the only spelling it ever chose.
        """
        result = HubSceneWriter(self._display).apply(
            SceneScope(scope, sid), request.to_wire()
        )
        if isinstance(result, WriteRejected):
            reason = result.reason.replace(repr(str(sid)), repr(scene_id))
            return OpError(code="rejected", reason=reason)
        self._replicator.mark_dirty(sid)
        return SceneShown(scene_id=scene_id)

    def _notify_quarantine(
        self, local_id: str, record: QuarantineRecord, scope: Scope
    ) -> None:
        """Publish the quarantine to the caller's own raw-named topic subscribers."""
        topic = Topic(f"scene:{local_id}:quarantined")
        self._hub.publish(scope.connection_id, topic, record.to_payload())

    def clear(self, *, scope: Scope, scene_id: str | None = None) -> Cleared | OpError:
        """Blank the caller's scenes — all, or just ``scene_id``.

        Scoped like every operation here: the clearer removes only roots this
        connection owns and reports a scene-scoped miss rather than a false
        ``cleared``.
        """
        return self._clearer.clear(scope, scene_id)
