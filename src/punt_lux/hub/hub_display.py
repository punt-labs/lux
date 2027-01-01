"""HubDisplay — facade over the Hub-side Element and owner store.

``HubDisplay`` is the single public surface the rest of the system talks to for
Hub-side scene state. Internally it composes typed collaborators, each with one
responsibility:

- ``ElementIndex`` — ``(scene_id, element_id) → Element`` lookup.
- ``OwnerTracker`` — every Element's owning ``ConnectionId``.
- ``RootRegistry`` — scene-root ABC Elements in the property-Observer cascade.
- ``ChildIndex`` — parent → children edges for one-walk descendant removal.
- ``ScenePresentationRegistry`` — how each live scene is framed for a resend.
- ``FrameExpiry`` — per-frame TTL deadlines, swept under the store lock so a
  re-show and an expiry never race.
- ``SubtreeInstaller`` / ``SubtreeRemover`` — the install and teardown walks.

A scene's presentation is kept until blanked away or re-shown, so an emptied
scene can still be blanked into its frame; the replicator reclaims it after.
Departure (``ClientLifecycle.depart``, a lapsed lease, or ``apply``'s own sweep
of others) releases a connection's ownership but never tears its content down.

Every write runs under ``StoreLock`` so a snapshot never reads a half-applied
scene. Every read takes the lock in read mode too — the replicator's crossing
reads through ``scene_snapshot`` and ``live_scene_ids``, and the facade's own
``scene_roots`` and ``presentation_for`` — so the lock discipline is the store's
own behavior and never escapes to the caller.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from punt_lux.hub.child_index import ChildIndex
from punt_lux.hub.dismissal_walk import DismissalWalk
from punt_lux.hub.element_index import (
    ElementIndex,
    UnknownElementError,
    UnknownSceneError,
)
from punt_lux.hub.files_maintenance import FilesMaintenance
from punt_lux.hub.frame_lifecycle import FrameLifecycle, OwnerChannels
from punt_lux.hub.hub_reads import HubReads
from punt_lux.hub.indexed_scene_contents import IndexedSceneContents
from punt_lux.hub.owner import Owner
from punt_lux.hub.quarantine_registry import QuarantineRegistry
from punt_lux.hub.room_placement import RoomPlacements
from punt_lux.hub.root_registry import RootRegistry
from punt_lux.hub.root_removal_router import RootRemovalRouter
from punt_lux.hub.scene_eviction import SceneEviction
from punt_lux.hub.scene_snapshot import SceneReader
from punt_lux.hub.scene_updates import SceneUpdates
from punt_lux.hub.subtree_installer import SubtreeInstaller
from punt_lux.hub.subtree_remover import SubtreeRemover
from punt_lux.hub.write_seam import WriteSeam
from punt_lux.kernel.tracing import trace
from punt_lux.wire.model.update import AddElement, RemoveElement, SetProperty

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence

    from punt_lux.hub.click_launches import ClickLaunches
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.grace_setting import GraceSetting
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.owner_inbox_port import OwnerInbox
    from punt_lux.hub.owner_tracker import OwnerTracker
    from punt_lux.hub.quarantine_record import QuarantineRecord
    from punt_lux.hub.store_lock import StoreGuard, StoreLock
    from punt_lux.wire.model import ConnectionId, ElementId, SceneId
    from punt_lux.wire.model.element import Element as WireElement
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId
    from punt_lux.wire.model.scene_presentation import ScenePresentation
    from punt_lux.wire.model.scope import Scope

    QuarantineClearedObserver = Callable[[SceneId], None]

__all__ = [
    "HubDisplay",
    "UnknownElementError",
    "UnknownSceneError",
]


@dataclass(frozen=True, slots=True)
class StoreContext:
    """Group the client door with its shared lock and ownership records."""

    lock: StoreLock
    owners: OwnerTracker
    lifecycle: ClientLifecycle
    clients: HubClientRegistry


@dataclass(frozen=True, slots=True)
class ShowSequence:
    """Identify an owner's show or ordered refresh."""

    request: ShowRequestId | None = None
    push: PushNumber | None = None


class HubDisplay:
    """Hub-side authoritative store of Elements and their owners.

    Facade over typed collaborators: invariants are established at ``apply``
    time and trusted thereafter (every installed Element has a known owner;
    a scene-root ABC Element's observer routes ``_removed`` back through
    ``apply``). The client door -- arrival, contact, departure -- is not a store
    member: callers hold the ``ClientLifecycle`` they use. ``HubStoreFactory``
    builds the lock and ownership map the store shares with the door, and
    ``hub_store_factory`` also exports the production singletons.
    """

    _index: ElementIndex
    _owners: OwnerTracker
    _roots: RootRegistry
    _children: ChildIndex
    _dismissal: DismissalWalk
    _clients: HubClientRegistry
    _inboxes: OwnerInbox
    _seam: WriteSeam
    _remover: SubtreeRemover
    _installer: SubtreeInstaller
    _lock: StoreLock
    _reader: SceneReader
    _reads: HubReads
    _frame_lifecycle: FrameLifecycle
    _quarantine: QuarantineRegistry
    _eviction: SceneEviction
    _updates: SceneUpdates
    _lifecycle: ClientLifecycle
    _rooms: RoomPlacements
    _files: FilesMaintenance

    def __new__(
        cls,
        context: StoreContext,
        grace: GraceSetting,
        clock: Callable[[], float] = time.monotonic,
        *,
        inboxes: OwnerInbox,
    ) -> Self:
        self = super().__new__(cls)
        self._index = ElementIndex()
        self._clients = context.clients
        self._inboxes = inboxes
        self._owners = context.owners
        self._roots = RootRegistry()
        self._children = ChildIndex()
        self._dismissal = DismissalWalk(self._index, self._children)
        self._quarantine = QuarantineRegistry()
        self._seam = WriteSeam(self._index)
        self._remover = SubtreeRemover(
            self._index, self._owners, self._roots, self._children
        )
        # The one path every scene-teardown flows through — replace_scene,
        # frame close, and TTL expiry — so quarantine never outlives the
        # scene it was attached to.
        self._eviction = SceneEviction(self._remover, self._quarantine.clear)
        contents = IndexedSceneContents(self._index, self._owners)
        self._updates = SceneUpdates(self._clients, self._eviction, contents)
        root_removal = RootRemovalRouter(self._owners, self.apply)
        self._installer = SubtreeInstaller(
            self._index,
            self._owners,
            self._roots,
            self._children,
            root_removal.route,
        )
        self._lock = context.lock
        self._lifecycle = context.lifecycle
        self._frame_lifecycle = FrameLifecycle(
            self._updates,
            clock,
            grace,
            self._lock,
            contents,
            OwnerChannels(
                lambda owner: (
                    (session := self._clients.session_of(owner)) is not None
                    and session.takes_end_requests
                ),
                inboxes.offer,
            ),
            drop_report=self._drop_report,
        )
        self._lifecycle.watch_owners(self._frame_lifecycle)
        self._reader = SceneReader(self._index, self._frame_lifecycle, self._lock)
        self._reads = HubReads(self._index, self._owners, self._lock)
        self._rooms = RoomPlacements(self, context, clock)
        self._files = FilesMaintenance(self._lifecycle, self._clients, self.frames)
        self._updates.when_empty(self._removed)
        self._lifecycle.watch_disconnects(self._rooms.disconnected)
        return self

    @property
    def rooms(self) -> RoomPlacements:
        """Return the Hub's placement records and local roster."""
        return self._rooms

    @property
    def launches(self) -> ClickLaunches:
        """Return the launch permits bound to this store's layout authority."""
        return self._rooms.launches

    @property
    def files(self) -> FilesMaintenance:
        """Return the authenticated Files listener's window bindings."""
        return self._files

    def _removed(self, scene: SceneId) -> None:
        self._rooms.removed(scene)
        self._files.removed(scene)

    def _drop_report(self, scene: SceneId) -> None:
        """Finish a committed revocation even if a root observer fails. Locked."""
        if self._remover.recover_report(scene, self._updates.drop_scene_roots):
            self._quarantine.clear(scene)
            self._removed(scene)

    @property
    def write_seam(self) -> WriteSeam:
        """Return the field-mutation seam the authoritative write path uses."""
        return self._seam

    def write_lock(self) -> StoreGuard:
        """Hold the store lock across an external mutation batch; reentrant."""
        return self._lock.write()

    @contextmanager
    def writing_as(self, scope: Scope) -> Generator[None]:
        """Hold the store lock as the scope's connection, its contact recorded first.

        The contact half of ``apply``'s prologue for a write that does not go
        through ``apply`` (a field patch): the write is the caller's contact.
        """
        with self._lock.write():
            self._lifecycle.contact(scope)
            yield

    @contextmanager
    def arriving_as(self, scope: Scope) -> Generator[None]:
        """Hold the store lock as the scope's connection, its arrival recorded first.

        The show path's counterpart of :meth:`writing_as`: showing a scene is the
        caller reaching the Hub, so the caller registers (a write registers nobody
        -- a session comes only from its own arrival) and then writes, one hold.
        """
        with self._lock.write():
            self._lifecycle.arrive(scope.connection_id, scope.client_host)
            yield

    # -- index access ------------------------------------------------------

    def scene_roots(self, scene_id: SceneId) -> list[WireElement]:
        """Return non-removed root elements for a scene, read under the lock."""
        return self._reads.scene_roots(scene_id)

    @property
    def reader(self) -> SceneReader:
        """Return the replicator-facing read side — locked snapshots and live ids."""
        return self._reader

    @property
    def frames(self) -> FrameLifecycle:
        """Return the frame authority — presentations, TTL expiry, and teardown."""
        return self._frame_lifecycle

    def resolve(self, scene_id: SceneId, element_id: ElementId) -> WireElement:
        """Return the indexed Element or raise ``UnknownElementError``."""
        return self._index.lookup(scene_id, element_id)

    def owner_of(self, scene_id: SceneId, element_id: ElementId) -> ConnectionId | None:
        """Return the element's owner, or ``None`` if installed but unowned.

        ``None`` is a distinct, valid state (a departure released it), not an
        error; ``UnknownElementError`` is for an element the index never held.
        """
        with self._lock.read():
            if not self._index.contains(scene_id, element_id):
                raise UnknownElementError.of(scene_id, element_id)
            owner = self._owners.get(scene_id, element_id)
            return owner.connection_id if owner is not None else None

    @property
    def dismissal(self) -> DismissalWalk:
        """Return the ancestor-dismissal walk over the index and child edges."""
        return self._dismissal

    def elements_owned_by(
        self,
        connection_id: ConnectionId,
    ) -> tuple[tuple[SceneId, ElementId], ...]:
        """Return every ``(scene, element)`` pair this connection installed."""
        with self._lock.read():
            return self._owners.keys_for(connection_id)

    # -- authoritative reads (introspection) -------------------------------

    def live_scene_ids(self) -> tuple[SceneId, ...]:
        """Return every non-quarantined scene still holding a non-removed root.

        The replication-facing read: quarantined scenes are excluded at the
        source, so no caller re-marks one for a fresh Display to crash on
        again. Introspection uses :meth:`all_scene_ids`, which keeps one visible.
        """
        with self._lock.read():
            quarantined = self._quarantine.quarantined_ids()
            return tuple(
                s for s in self._reader.live_scene_ids() if s not in quarantined
            )

    def all_scene_ids(self) -> tuple[SceneId, ...]:
        """Return every scene still holding a non-removed root, quarantined or not."""
        return self._reader.live_scene_ids()

    def element_count(self, scene_id: SceneId) -> int:
        """Return the count of non-removed elements in a scene, read under lock."""
        return self._reads.element_count(scene_id)

    def scene_owners(self, scene_id: SceneId) -> tuple[Owner, ...]:
        """Return each scene's distinct root owners, first-appearance order."""
        return self._reads.scene_owners(scene_id)

    # -- quarantine ----------------------------------------------------------

    def quarantine(self, scene_id: SceneId, record: QuarantineRecord) -> None:
        """Quarantine ``scene_id``: stop replicating it, keep it for inspection.

        Called by :class:`~punt_lux.hub.crash_attribution.CrashAttribution`
        through the ``QuarantinePort`` this class satisfies structurally. The
        scene stays installed — quarantine is a replication decision, not a
        deletion — so an agent can still ``inspect_scene`` it to see what it built.

        Runs under the store write lock, paired with the readers below and
        with the check-then-write sequence in
        :meth:`~punt_lux.operations.scenes.SceneOperations.update`: an update
        that saw "not quarantined" cannot then race with this write and land a
        patch on a now-quarantined scene, because both hold the same
        reentrant lock across the compound decision.
        """
        with self._lock.write():
            self._quarantine.quarantine(scene_id, record)

    def is_quarantined(self, scene_id: SceneId) -> bool:
        """Return whether ``scene_id`` currently carries a quarantine record."""
        with self._lock.read():
            return self._quarantine.is_quarantined(scene_id)

    def quarantine_record(self, scene_id: SceneId) -> QuarantineRecord | None:
        """Return the scene's quarantine record, or None if not quarantined."""
        with self._lock.read():
            return self._quarantine.record_for(scene_id)

    def add_quarantine_cleared_observer(
        self, observer: QuarantineClearedObserver
    ) -> None:
        """Register a callback for quarantine-lift; runs under the lock, no I/O."""
        with self._lock.write():
            self._quarantine.watch(observer)

    @trace
    def replace_scene(
        self,
        scope: Scope,
        scene_id: SceneId,
        roots: Sequence[WireElement],
    ) -> None:
        """Replace ``scene_id`` wholesale with ``roots`` owned by ``scope``.

        The scene is the unit of replacement: a re-show tears down every root the
        scene holds — whatever connection owns it — then re-installs through the
        normal ``apply(AddElement(...))`` path, rebuilding ownership, observers, and
        child indexes in one place. The latest show defines the whole scene, so an
        orphan from a departed session is cleared, never stranded beside new roots.
        A write registers nobody: a session comes only from its own arrival. A root
        nested past the cap raises ``NestingExceededError`` before anything drops.

        A wholesale replace is a *different tree*, presumed fixed, so it lifts any
        quarantine the scene carried — the owner's recovery after reading a
        quarantine record and fixing the element. It routes through the eviction
        adapter so the observer cascade (resetting the attribution tally, so a
        re-crash needs the full threshold again) fires as it does for a frame close
        or a TTL expiry.
        """
        with self._lock.write():
            self._seam.require_within_cap(roots)  # before any root is dropped
            self._eviction.drop_scene_roots(scene_id)
            for root in roots:
                self.apply(
                    scope,
                    AddElement(scene_id=scene_id, element=root, parent_id=None),
                )

    def _check_owner(self, scope: Scope, presentation: ScenePresentation) -> bool:
        """Require an end channel and report whether it is an inbox."""
        if presentation.ending.lifetime != "owned":
            return False
        if self._inboxes.holds(scope.connection_id):
            return True
        self._clients.require_listener(scope.connection_id)
        return False

    def show_scene(
        self,
        scope: Scope,
        scene_id: SceneId,
        roots: Sequence[WireElement],
        presentation: ScenePresentation,
        *,
        ttl_seconds: float | None = None,
        sequence: ShowSequence = ShowSequence(),
    ) -> FrameGeneration:
        """Replace a scene's roots and show it into its frame with a TTL.

        Returns the frame's generation: a show into a frame that holds no content
        starts a new one.

        Both writes share one write lock, so a snapshot never pairs new roots with
        an old presentation and an expiry sweep never races the deadline arm. A
        ``ttl_seconds`` of None clears any prior deadline, making a re-show permanent.

        Raises:
            FrameEndingConflictError: the frame holds a different ending; nothing is
                written.
            PushRequiredError: the ending is ``owned`` and the caller holds
                neither an inbox nor a listen leg; nothing is written.
            FrameGoneError: ``push`` is numbered and the frame holds no content; a
                push updates a frame and never opens one.
            ShowAnsweredError: ``request`` was already answered unknown; nothing is
                written.

        A ``request`` is recorded under the same hold that applies the show: applied
        with its generation, or dropped when the show is refused. A ``push`` older
        than the one the frame holds changes nothing: the frame keeps the newer
        content and the call returns its generation.
        """

        def place() -> FrameGeneration:
            # An owner is told its frame ended in an inbox or on a leg.
            told_by_inbox = self._check_owner(scope, presentation)
            self._frame_lifecycle.require_consistent_ending(presentation)
            initial = self.launches.place(scope, scene_id, presentation)
            admitted = self._frame_lifecycle.admit_push(
                presentation.frame_id, sequence.push
            )
            framed = self._frame_lifecycle.framed_from(
                initial, scope, self._clients.identity_of(scope.connection_id)
            )
            generation = self._frame_lifecycle.open_frame(presentation.frame_id)
            if not admitted:
                return generation
            with self._updates.replacing(scene_id, presentation.title or ""):
                self.replace_scene(scope, scene_id, roots)
                self._frame_lifecycle.present(scene_id, framed, ttl_seconds)
                if framed.initial_room:
                    self._rooms.inherit(framed.frame_id, framed.initial_room)
            # A session with an inbox may also hold a leg that is asked, and that
            # leg's loss scheduled a removal this show calls off.
            if told_by_inbox:
                self._frame_lifecycle.owner_showed(presentation.frame_id)
            return generation

        with self._lock.write():
            return self._frame_lifecycle.recording(
                scope.connection_id, sequence.request, place
            )

    # -- apply -------------------------------------------------------------

    def apply(
        self,
        scope: Scope,
        update: AddElement | SetProperty | RemoveElement,
    ) -> None:
        """Commit a state change to the index. Owner is the caller.

        ``AddElement`` installs the root then recurses into its children, so a Button
        buried in a Dialog lands in the index and later clicks resolve. ``SetProperty``
        and ``RemoveElement`` mutate an installed element and require the caller to
        own it, so a misbehaving client cannot evict another client's state. A write
        that nests an element past the cap raises ``NestingExceededError``.

        Three things happen in order, one atomic step: the caller's own lease
        renews first if it already holds one (a write still registers nobody — an
        unregistered or departed caller proceeds unregistered, as always). Every
        *other* lapsed connection is then departed and released. Only then does the
        ownership check run, so a live claimant is never blocked by a grip this
        same step just let go of.
        """
        with self._lock.write():
            self._lifecycle.contact(scope)
            self._lifecycle.depart_lapsed(frozenset({scope.connection_id}))
            match update:
                case AddElement(scene_id=sid, parent_id=pid, element=elem):
                    self._seam.require_within_cap([elem])
                    session = self._clients.session_of(scope.connection_id)
                    owner = Owner.from_session(scope.connection_id, session)
                    self._installer.install(sid, elem, parent_id=pid, owner=owner)
                case SetProperty(
                    scene_id=sid, element_id=eid, field=field, value=value
                ):
                    self._owners.require_ownership(sid, eid, scope.connection_id)
                    self._seam.set_property(sid, eid, field, value)
                case RemoveElement(scene_id=sid, element_id=eid):
                    self._owners.require_ownership(sid, eid, scope.connection_id)
                    self._remover.remove_subtree(sid, eid)
                    if not self._index.scene_roots(sid):
                        # An explicit clear (or any removal) that empties the
                        # scene removes its quarantine along with it — a scene
                        # with nothing to render has nothing left to be
                        # quarantined from. Routes through the shared helper
                        # so the observer cascade (tally reset, etc.) fires
                        # exactly as on any other quarantine-clear path.
                        self._quarantine.clear(sid)
                        self._updates.removed(sid)
