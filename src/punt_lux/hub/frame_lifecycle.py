"""FrameLifecycle — a scene's frame, from how it is shown to how it is torn down.

Everything the store knows about a frame lives here: how each scene is framed for
a resend (its :class:`ScenePresentation`), its optional TTL deadline, and the two
ways it is torn down: an explicit removal request, or its time-to-live passing. All
of it sits behind one lock discipline rather than scattered across the store
facade, because a frame's presentation, its deadline, and its teardown must not be
read or written half-applied. This component composes the presentation registry,
the subtree remover (the teardown walk), the :class:`FrameExpiry` deadlines, and
the store lock.

A frame is torn down only by a caller *asking* to remove it (:meth:`remove_frame`),
the user pressing a frame's close button when its declaration allows it
(:meth:`end_frame`), a door ending the showing that is live (:meth:`end_current`),
the client taking its content away (an empty push or
manifest purge through :meth:`forget`), or its deadline passing (:meth:`expire_due`).

Recording a presentation, arming a deadline, and sweeping expiry all take the same
lock every store write takes, so a frame re-armed with a fresh TTL is never torn
down by a stale deadline: the re-show's ``set_deadline`` and the sweep's
``expire_due`` serialize, and whichever runs second sees the other's effect.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

from punt_lux.hub.frame_close_policy import FrameClosePolicy
from punt_lux.hub.frame_end_outcome import FrameEnded, FrameEndRefused, FrameEndRelayed
from punt_lux.hub.frame_expiry import FrameExpiry
from punt_lux.hub.frame_generations import FrameGenerations
from punt_lux.hub.frame_owners import FrameKey
from punt_lux.hub.owned_frame_grace import OwnedFrameGrace
from punt_lux.hub.owner_ends import OwnerEnds
from punt_lux.hub.scene_presentation import ScenePresentationRegistry
from punt_lux.hub.show_records import ShowRecords
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from contextlib import ExitStack

    from punt_lux.hub.frame_end_outcome import FrameEndOutcome
    from punt_lux.hub.grace_setting import GraceSetting
    from punt_lux.hub.owner import Owner
    from punt_lux.hub.owner_ends import UserClose
    from punt_lux.hub.owner_inbox_port import PostToOwner
    from punt_lux.hub.scene_contents import SceneContents
    from punt_lux.hub.store_lock import StoreLock
    from punt_lux.wire.model import ConnectionId, SceneId
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.end_notices import OwedEnd
    from punt_lux.wire.model.messages.kept_frame import KeptFrame
    from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId
    from punt_lux.wire.model.scene_presentation import ScenePresentation
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.show_outcome import ShowOutcome

__all__ = ["FrameLifecycle", "OwnerChannels", "SceneRootRemover"]

logger = logging.getLogger(__name__)


@runtime_checkable
class SceneRootRemover(Protocol):
    """The one teardown operation FrameLifecycle needs — the ``SubtreeRemover`` side.

    A structural interface so the lifecycle depends on the teardown it uses, not on
    the whole remover, and a test can drive it with a fake.
    """

    def drop_scene_roots(self, scene_id: SceneId) -> None:
        """Tear down every root of ``scene_id`` whatever its owner."""
        ...


@dataclass(frozen=True, slots=True)
class OwnerChannels:
    """The two delivery paths for live owners, unused by detached reports."""

    listening: Callable[[ConnectionId], bool]
    post: PostToOwner

    def ends(self, generations: FrameGenerations) -> OwnerEnds:
        """Bind end requests to the current showing of each frame."""
        return OwnerEnds(generations, self.listening, self.post)


@final
class FrameLifecycle:
    """Own each scene's presentation, its TTL deadline, and its teardown, under lock."""

    _close: FrameClosePolicy
    _frames: ScenePresentationRegistry
    _remover: SceneRootRemover
    _expiry: FrameExpiry
    _generations: FrameGenerations
    _grace: OwnedFrameGrace
    _owner_ends: OwnerEnds
    _lock: StoreLock
    _scenes: SceneContents
    _shows: ShowRecords
    _revoke: Callable[[str], None]
    _revoked: set[str]
    _drop_report: Callable[[SceneId], None]
    __slots__ = (
        "_close",
        "_drop_report",
        "_expiry",
        "_frames",
        "_generations",
        "_grace",
        "_lock",
        "_owner_ends",
        "_remover",
        "_revoke",
        "_revoked",
        "_scenes",
        "_shows",
    )

    def __new__(
        cls,
        remover: SceneRootRemover,
        clock: Callable[[], float],
        grace: GraceSetting,
        lock: StoreLock,
        scenes: SceneContents,
        channels: OwnerChannels,
        *,
        drop_report: Callable[[SceneId], None] | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._frames = ScenePresentationRegistry()
        self._remover = remover
        self._drop_report = drop_report or remover.drop_scene_roots
        self._expiry = FrameExpiry(clock)
        self._grace = OwnedFrameGrace(self._frames, FrameExpiry(clock), scenes, grace)
        self._generations = FrameGenerations()
        self._owner_ends = channels.ends(self._generations)
        self._close = FrameClosePolicy(self._frames, scenes, self._generations)
        self._lock = lock
        self._scenes = scenes
        self._shows = ShowRecords(clock)
        self._revoke = lambda _: None
        self._revoked = set()
        return self

    def bind_revocation(self, revoke: Callable[[str], None]) -> None:
        """Bind durable revocation before admitting detached reports."""
        self._revoke = revoke

    def renewable(self, frame_id: str) -> bool:
        """Reject an elapsed monotonic deadline even before the sweep runs."""
        with self._lock.read():
            return (
                self.has_content(frame_id)
                and self._expiry.is_armed(frame_id)
                and frame_id not in self._expiry.due_frames()
            )

    def checkpoint_report(self, scene: SceneId, rollback: ExitStack) -> None:
        """Preserve a report's presentation and exact timer under the write lock.

        A report has one scene with the same ID as its frame. Forget a failed
        first install without invoking the durable close or expiry handlers.
        """
        if self._expiry.is_armed(scene):
            rollback.callback(self._expiry.checkpoint(scene))
            rollback.callback(self.record, scene, self.presentation_for(scene))
        else:
            rollback.callback(self.forget, scene)

    def present(
        self,
        scene_id: SceneId,
        presentation: ScenePresentation,
        ttl_seconds: float | None,
    ) -> None:
        """Record how a scene is framed and arm its frame's TTL, in one locked step.

        Recording the presentation and arming the deadline is a single method, so
        a caller cannot install a frame yet forget to (re-)arm it: the atomicity
        the sweep relies on is a property of this method, not a convention the
        caller must uphold. A ``ttl_seconds`` of None clears any prior deadline, so
        a re-show without a TTL makes the frame permanent.
        """
        with self._lock.write():
            self._frames.record(scene_id, presentation)
            self._expiry.set_deadline(presentation.frame_id, ttl_seconds)

    def framed_from(
        self,
        presentation: ScenePresentation,
        scope: Scope,
        publisher: ClientIdentity | None,
    ) -> ScenePresentation:
        """Return ``presentation`` carrying the terminal that created its frame."""
        with self._lock.read():
            return self._frames.framed_from(
                presentation, scope, publisher, self._scenes.holds_roots
            )

    def require_consistent_ending(self, presentation: ScenePresentation) -> None:
        """Raise unless ``presentation``'s ending is the one its frame already holds.

        Raises:
            FrameEndingConflictError: the frame holds a different declaration.
        """
        with self._lock.read():
            self._frames.require_ending(presentation, self._scenes.holds_roots)

    def end_frame(
        self, frame_id: str, scene_id: SceneId, generation: FrameGeneration
    ) -> FrameEndOutcome:
        """End ``frame_id`` on a close-button press and say what happened.

        One write hold covers every check and the teardown, so the frame cannot
        change between deciding it may end and ending it. The close button runs
        the frame's declared end action: a ``hub_remove`` frame is removed, an
        ``owner`` frame whose owner holds a listen leg is relayed to the owner,
        and an ``owner`` frame whose owner has no leg is removed and owed the end.
        ``generation`` is the showing the button was drawn on: a close delayed past
        a re-show of the same frame id names an older one and is refused.

        Returns:
            ``FrameEnded`` with the scenes removed, ``FrameEndRelayed`` when the
            owner is to be asked, or ``FrameEndRefused`` when the Hub holds no
            such frame, the scene is not one of its scenes, its end action is
            ``none``, the scene was cleared since the button was drawn, or
            ``generation`` is not the live one; a refusal removes nothing.
        """
        with self._lock.write():
            scenes = self._frames.scenes_in_frame(frame_id)
            verdict = self._close.pressed(frame_id, scene_id, generation, scenes)
            if isinstance(verdict, FrameEndRefused):
                return verdict
            outcome = self._finish_end(frame_id, scenes)
            if isinstance(outcome, FrameEndRelayed):
                self._owner_ends.pressed(outcome)
            return outcome

    def pending_close(self, frame_id: str) -> UserClose | None:
        """Identify a pending Display close independently of client end requests."""
        with self._lock.read():
            return self._owner_ends.pending_close(frame_id)

    def end_current(self, frame_id: str) -> FrameEndOutcome:
        """End the showing ``frame_id`` holds now, for a caller that names no showing.

        A door (``lux frame end``, ``frame_end``, REST, the library) never saw the
        Display's window, so it has no generation to name and no scene it pressed.
        It ends whatever is live, under the same hold and the same end action as
        :meth:`end_frame`; only the checks that tie a press to the window it was
        drawn on are left out. The Display's close keeps those checks, so a stale
        press is still refused.

        Returns:
            ``FrameEnded``, ``FrameEndRelayed``, or ``FrameEndRefused`` when the
            Hub holds no such frame (``cause`` ``no_such_frame``) or the frame is
            not endable or its owner was already asked (``not_allowed``).
        """
        if FrameKey(frame_id).publication:
            return FrameEndRefused(frame_id, "Only the user may close reports", ())
        with self._lock.write():
            scenes = self._frames.scenes_in_frame(frame_id)
            verdict = self._close.current(frame_id, scenes)
            if isinstance(verdict, FrameEndRefused):
                return verdict
            return self._finish_end(frame_id, scenes)

    def _finish_end(self, frame_id: str, scenes: list[SceneId]) -> FrameEndOutcome:
        """Carry out an accepted end: ask the owner or remove the content. Locked."""
        ending = self._frames.ending_of(frame_id, self._scenes.holds_roots)
        asked = self._owner_ends.decide(ending, frame_id, scenes)
        if asked is not None:
            return asked
        return FrameEnded(frame_id, self.remove_frame(frame_id))

    def generation_of(self, frame_id: str) -> FrameGeneration:
        """Return the generation now showing in ``frame_id``, read under lock."""
        with self._lock.read():
            return self._generations.generation_of(frame_id)

    def readable_scenes(
        self, grants: Mapping[str, FrameGeneration]
    ) -> dict[str, list[SceneId]]:
        """Group live scenes in one pass, excluding stale and expired showings."""
        with self._lock.read():
            expired = self._expiry.due_frames() | self._grace.due_frames()
            current = (
                key
                for key, generation in grants.items()
                if key not in expired
                and generation == self._generations.generation_of(key)
            )
            return {
                key: list(filter(self._attributed, scenes))
                for key, scenes in self._frames.scenes_by_frame(current).items()
            }

    def _attributed(self, scene_id: SceneId) -> bool:
        return (
            self._scenes.holds_roots(scene_id)
            and self._frames.presentation_for(scene_id).provenance is not None
        )

    def open_frame(self, frame_id: str) -> FrameGeneration:
        """Return the generation a show into ``frame_id`` belongs to.

        A frame holding content keeps its generation; a show into one that holds
        none starts the next and drops the ends owed for the older showings. Called
        before the show writes, under the store lock the show holds.
        """
        with self._lock.write():
            held = self._frames.scenes_in_frame(frame_id)
            if any(map(self._scenes.holds_roots, held)):
                return self._generations.generation_of(frame_id)
            self._owner_ends.reshown(frame_id)
            self._shows.showing_again(frame_id)
            return self._generations.next(frame_id)

    def has_content(self, frame_id: str) -> bool:
        """Return whether ``frame_id`` holds content: a push has something to update."""
        with self._lock.read():
            return any(
                map(self._scenes.holds_roots, self._frames.scenes_in_frame(frame_id))
            )

    def admit_push(self, frame_id: str, push: PushNumber | None) -> bool:
        """Return whether ``push`` may change ``frame_id``, and hold its number if so.

        A push is numbered or it is not; an unnumbered one always applies.

        Raises:
            FrameGoneError: ``push`` is numbered and the frame holds no content.
        """
        with self._lock.write():
            return push is None or self._shows.admit_push(
                frame_id, push, has_content=self.has_content(frame_id)
            )

    def owed_ends(self, connection_id: ConnectionId) -> tuple[OwedEnd, ...]:
        """Return every end ``connection_id`` has not acknowledged."""
        with self._lock.read():
            return self._owner_ends.owed_to(connection_id)

    def kept_frames(self, connection_id: ConnectionId) -> tuple[KeptFrame, ...]:
        """Return the owned frames ``connection_id`` created that still hold content.

        Each carries the live generation and the scenes it holds, in the owner's
        own names, read under one lock hold so the three agree.
        """
        with self._lock.read():
            return tuple(
                FrameKey(frame_id).retained(self._frames, self._generations)
                for frame_id in self._frames.owned_frame_ids(
                    connection_id, self._scenes.holds_roots
                )
            )

    def recording(
        self,
        owner: ConnectionId,
        request: ShowRequestId | None,
        apply: Callable[[], FrameGeneration],
    ) -> FrameGeneration:
        """Run a show's ``apply`` and record what became of its ``request``.

        Raises:
            ShowAnsweredError: ``request`` was answered unknown; nothing is applied.
        """
        with self._lock.write():
            return self._shows.recording(owner, request, apply)

    def refused(self, owner: ConnectionId, request: ShowRequestId | None) -> None:
        """Record that a show of ``owner`` was refused, so its request reads dropped."""
        with self._lock.write():
            self._shows.refused(owner, request)

    def show_outcome(self, owner: ConnectionId, request: ShowRequestId) -> ShowOutcome:
        """Answer what became of ``request`` from ``owner``, finally.

        The kept frames an unknown answer carries are read under the hold that
        writes its tombstone, so the owner reconciles against a state no later show
        can contradict.
        """
        with self._lock.write():
            return self._shows.outcome(owner, request, self.kept_frames(owner))

    def acknowledge_end(self, connection_id: ConnectionId, end: OwedEnd) -> bool:
        """Forget ``end`` for ``connection_id``; say whether it was still owed."""
        with self._lock.write():
            return self._owner_ends.acknowledge(connection_id, end)

    def record(self, scene_id: SceneId, presentation: ScenePresentation) -> None:
        """Remember how a scene is framed, without touching its TTL.

        The presentation half of :meth:`present`, kept for callers (and tests) that
        set up or refresh a frame's presentation with no bearing on its deadline.
        """
        with self._lock.write():
            self._frames.record(scene_id, presentation)

    def delivered(self, scene_id: SceneId, sent: ScenePresentation) -> None:
        """Note that a scene reached the Display as ``sent``."""
        with self._lock.write():
            self._frames.delivered(scene_id, sent)

    def forget(self, scene_id: SceneId) -> None:
        """Drop a scene's presentation; disarm its frame's TTL once the frame empties.

        A blanked scene's frame should not keep a live deadline the sweep would
        later wake to act on for nothing. Once this scene is forgotten, if no other
        scene remains in its frame the frame's deadline is disarmed. Idempotent.
        """
        with self._lock.write():
            frame_id = self._frames.presentation_for(scene_id).frame_id
            # A blank repaint can precede storage cleanup after observer failure.
            # Keep the presentation and its retry deadline until cleanup finishes.
            if frame_id in self._revoked:
                return
            self._frames.forget(scene_id)
            if not self._frames.scenes_in_frame(frame_id):
                self._disarm(frame_id)

    def presentation_for(self, scene_id: SceneId) -> ScenePresentation:
        """Return how a scene was shown, or a self-framed default, read under lock."""
        with self._lock.read():
            return self._frames.presentation_for(scene_id)

    def recorded(self, scene_id: SceneId) -> ScenePresentation:
        """Read the current heading and attribution without replaying an event."""
        with self._lock.read():
            return self._frames.recorded(scene_id)

    def scenes_in_frame(self, frame_id: str) -> list[SceneId]:
        """Return ``frame_id``'s scenes, oldest entrant first, read under lock."""
        with self._lock.read():
            return self._frames.scenes_in_frame(frame_id)

    def frame_id_for_local(
        self, local_id: str, *, connection: ConnectionId
    ) -> str | None:
        """Resolve ``connection``'s own local frame name to its scoped id, locked."""
        with self._lock.read():
            return self._frames.frame_id_for_local(local_id, connection=connection)

    def remove_frame(self, frame_id: str) -> frozenset[SceneId]:
        """Remove ``frame_id`` outright: tear down scenes, disarm its TTL, return them.

        Reached by an explicit removal request (the ``frame_remove``/
        ``remove_frame`` command) and by the close button on an endable frame.
        Each scene's roots are
        dropped whatever the (possibly departed) owner, so an orphaned frame
        is still removed, and the deadline is disarmed so a removed frame is
        never swept again.
        """
        with self._lock.write():
            torn = self._tear_down(frame_id)
            self._disarm(frame_id)
            return torn

    def expire_due(self, *, scheduled: bool = False) -> frozenset[SceneId]:
        """Retire due frames and return their scenes for repaint.

        The scheduled sweep respects every retry time. Report admission calls
        directly and can retry an uncommitted revocation to reclaim capacity.
        Once revoked, a report consumes no quota and cleanup always backs off.
        Selection and removal share the write lock with re-shows.
        """
        with self._lock.write():
            scenes: set[SceneId] = set()
            absent = self._grace.cleanup_due()
            ready = self._expiry.cleanup_due() | absent
            if not scheduled:
                ready |= frozenset(
                    key
                    for key in self._expiry.due_frames() - ready - self._revoked
                    if FrameKey(key).publication
                )
            for frame_id in ready:
                scenes |= self._sweep_one(frame_id)
            self._shows.forget_owners_of(absent)
            return frozenset(scenes)

    def _sweep_one(self, frame_id: str) -> frozenset[SceneId]:
        """Retire one due frame; return its scenes, or none if it could not be. Locked.

        Frames are isolated the way ``Hub.publish`` isolates subscribers: a frame
        whose tear-down raises is logged and left armed to retry, never aborting
        the others. Tearing down comes before disarming, so a frame is never
        disarmed on the strength of a tear-down that did not happen.
        """
        try:
            return self.remove_frame(frame_id)
        except ProgrammerError:
            raise
        except Exception:
            self._expiry.defer_cleanup(frame_id)
            self._grace.defer_cleanup(frame_id)
            logger.exception("frame tear-down failed; retrying with backoff")
            return frozenset()

    def owner_left(self, connection_id: ConnectionId) -> None:
        """Schedule removal of the owned frames ``connection_id`` created."""
        with self._lock.write():
            self._grace.owner_left(connection_id)

    def owner_returned(self, owner: Owner) -> None:
        """Cancel the scheduled removal of a returning owner's frames, then re-own them.

        A frame whose period already ran out stays scheduled and is not re-owned.
        """
        with self._lock.write():
            self._grace.owner_returned(owner)

    def post_owed_ends(self, connection_id: ConnectionId) -> None:
        """Put every end still owed to ``connection_id`` in its inbox."""
        with self._lock.write():
            self._owner_ends.post_owed(connection_id)

    def owner_showed(self, frame_id: str) -> None:
        """Cancel the scheduled removal of a frame its owner has just shown."""
        with self._lock.write():
            self._grace.disarm(frame_id)

    def seconds_until_next(self) -> float | None:
        """Return the wait until the soonest deadline, or None when none are armed."""
        with self._lock.read():
            waits = [
                wait
                for wait in (
                    self._expiry.seconds_until_next(),
                    self._grace.seconds_until_next(),
                )
                if wait is not None
            ]
            return min(waits, default=None)

    def end_answered(self, request: FrameEndRelayed) -> None:
        """Free the showing ``request`` asked about once its owner answered or failed.

        A newer showing of the same frame id keeps its own pending ask.
        """
        with self._lock.write():
            self._owner_ends.answered(
                request, still_open=self.has_content(request.frame_id)
            )

    def owner_lost(self, request: FrameEndRelayed) -> frozenset[SceneId]:
        """Remove the frame of an owner that left unanswered; return its scenes.

        The end is owed to the owner as for one that was never connected. A frame
        shown again since the request is left alone.
        """
        with self._lock.write():
            self._owner_ends.answered(request, still_open=True)
            if not self._owner_ends.owe_lost(request):
                return frozenset()
            self._disarm(request.frame_id)
            return self._tear_down(request.frame_id)

    def _disarm(self, frame_id: str) -> None:
        """Drop both of ``frame_id``'s deadlines: its TTL and its owner's grace."""
        self._expiry.disarm(frame_id)
        self._grace.disarm(frame_id)
        self._owner_ends.forget(frame_id)

    def _tear_down(self, frame_id: str) -> frozenset[SceneId]:
        """Drop the roots of every scene in ``frame_id``; return the scenes. Locked."""
        scenes = self._frames.scenes_in_frame(frame_id)
        drop: Callable[[SceneId], None] = self._remover.drop_scene_roots
        if FrameKey(frame_id).publication and frame_id not in self._revoked:
            self._revoke(frame_id)
            self._revoked.add(frame_id)
            # Once committed, even a manual close must stay due until cleanup
            # succeeds. A retry no longer depends on database availability.
            self._expiry.arm(frame_id, 0.0)
        if frame_id in self._revoked:
            drop = self._drop_report
        for scene_id in scenes:
            drop(scene_id)
        self._revoked.discard(frame_id)
        return frozenset(scenes)
