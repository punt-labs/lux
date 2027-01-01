"""The Display's replica of the scene graph the Hub sent it."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Self

from punt_lux.display.replica._wiring import (
    Frame,
    FrameBook,
    OnSceneReplacedFn,
    SceneDeparture,
    StaleIds,
    WidgetState,
    WidgetStateStore,
    WireScalar,
)
from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.display.replica.eviction_compensator import EvictionCompensator
from punt_lux.display.replica.owner_facts_cache import OwnerFactsStore
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.identity import HubId, HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.evictions import Evictions
    from punt_lux.display.replica.popup_ledger import PopupLedger
    from punt_lux.display.replica.retired_elements import RetiredCause

__all__ = ["OnSceneReplacedFn", "SceneReplica"]

# Receives the session names the replica's scenes still hold, after every
# change; a replica built without terminal replicas settles nothing.
type _OnTerminalsHeldFn = Callable[[frozenset[HubScopedKey]], None]

# handle_framed_scene's own-Hub default; stands in for the many existing
# callers with no real Hub connection -- production resolves the real HubId.
_NO_HUB = HubId.stub()


class SceneReplica:
    """Coordinate framed scenes, widget state, and stale-element bookkeeping.

    Two authorities write here: a client owns *content*, the user owns *visibility* --
    why ``close``/``dispose_frame`` differ.
    """

    _book: FrameBook
    _compensator: EvictionCompensator
    _popups: PopupLedger
    _widget_state: WidgetStateStore
    _stale: StaleIds
    _owner_facts: OwnerFactsStore
    _departure: SceneDeparture
    _on_terminals_held: _OnTerminalsHeldFn
    _settling: int

    def __new__(
        cls,
        *,
        on_scene_replaced: OnSceneReplacedFn,
        popups: PopupLedger,
        on_terminals_held: _OnTerminalsHeldFn = lambda _terminals: None,
        on_frame_raised: Callable[[HubScopedKey], None] = lambda _key: None,
    ) -> Self:
        self = super().__new__(cls)
        self._book = FrameBook(on_frame_raised)
        self._popups = popups
        self._widget_state = WidgetStateStore(popups)
        self._compensator = EvictionCompensator(
            widget_state_for=lambda scene_id, token: self.widget_state_for(
                scene_id, hub_token=token
            ),
            popups=popups,
        )
        self._stale = StaleIds(self._book, on_scene_replaced)
        self._owner_facts = OwnerFactsStore()
        self._departure = SceneDeparture(self._book, self._owner_facts, self)
        self._on_terminals_held = on_terminals_held
        self._settling = 0
        return self

    @property
    def frames(self) -> Mapping[str, Frame]:
        return self._book.frames

    @property
    def scene_count(self) -> int:
        """Total scenes held across every frame."""
        return sum(len(f.scenes) for f in self._book.frames.values())

    def __len__(self) -> int:
        return len(self._book)

    @property
    def is_empty(self) -> bool:
        return not len(self._book)

    @property
    def hub_count(self) -> int:
        """The number of distinct Hubs with a frame currently held."""
        return self._book.hub_count()

    @property
    def active_scene_id(self) -> str | None:
        """The first painted frame's active tab -- a docked tab is never it."""
        for frame in self._book.on_screen():
            if frame.active_tab is not None:
                return frame.active_tab
        return None

    @property
    def scene_to_frame(self) -> Mapping[str, str]:
        return self._book.scene_to_frame

    @property
    def scene_to_owner(self) -> Mapping[str, int]:
        return self._book.scene_to_owner

    def minimize(self, frame_id: str) -> None:
        """Dock the named frame. No-op if it is gone."""
        self._book.minimize(frame_id)

    def raise_frame(self, frame_id: str, hub: HubId = _NO_HUB) -> bool:
        """Restore the named frame in its Hub's scope and raise it; report if held."""
        return self._book.restore(frame_id, hub)

    def take_closed(self) -> tuple[HubScopedKey, ...]:
        """Return the frames closed since last asked, then forget them."""
        return self._book.take_closed()

    def take_asked(self) -> tuple[HubScopedKey, ...]:
        """Return the frames a show asked about since last time."""
        return self._book.take_asked()

    def on_screen_frames(self) -> list[Frame]:
        """Return the frames the renderer paints."""
        return self._book.on_screen()

    def all_frames(self) -> list[Frame]:
        """Return every frame of every Hub, on screen or docked."""
        return self._book.all()

    def docked_frames(self) -> list[Frame]:
        """Return the frames the dock bar shows a pill for."""
        return self._book.docked()

    def reassign_scenes_of(self, departed_fd: int, orphan_fd: int) -> None:
        """Transfer a departed client's framed scenes to a surviving co-owner."""
        self._book.reassign_scenes_of(departed_fd, orphan_fd)

    @property
    def departure(self) -> SceneDeparture:
        """How a scene leaves a frame: the one path for every departure."""
        return self._departure

    def frame(self, frame_id: str, hub: HubId = _NO_HUB) -> Frame | None:
        """Return the Hub-scoped addresses of all frames."""
        return self._book.frame(frame_id, hub)

    def owner_facts_for(
        self, frame_id: str, hub: HubId = _NO_HUB
    ) -> tuple[tuple[str, str], ...] | None:
        """``(hub, frame_id)``'s last-known owner facts, or ``None`` if untracked.

        Hub-scoped like :meth:`frame`: two Hubs minting the identical frame id
        never share one entry.
        """
        return self._owner_facts.rows_for(HubScopedKey(hub, frame_id))

    @staticmethod
    def scene_key(hub: HubId, scene_id: str) -> HubScopedKey:
        """Return the key naming ``hub``'s scene ``scene_id`` in every store."""
        return HubScopedKey(hub, scene_id)

    def handle_framed_scene(
        self, msg: SceneMessage, owner_fd: int, hub: HubId = _NO_HUB
    ) -> None:
        """Route a scene into its frame; an empty push removes it, husk and all."""
        key = HubScopedKey(hub, msg.id)
        if not msg.elements:
            self._departure.of_empty_push(key, msg)
            return
        self._departure.sweep.supersede(msg.frame_id, hub)
        if not self._book.admit(msg, hub, self):
            return
        frame = self._book.ensure(msg, owner_fd, hub)
        self._owner_facts.adopt(
            HubScopedKey(frame.hub, frame.frame_id), msg.frame_owner_facts
        )
        is_new = msg.id not in frame.scenes
        old_scene = frame.scenes.get(msg.id)
        frame.scenes[msg.id] = msg
        self._departure.lost.recover(hub, msg.id)
        self._settling += 1
        try:
            self._departure.from_other_frame(frame, key)
        finally:
            self._settling -= 1
        if is_new:
            self._admit_new_scene(frame, key)
        else:
            self._replace_scene_state(key, msg, old_scene)
        self._book.record_owner(key, owner_fd)
        if msg.worth_a_look:
            self._ask_for_a_look(frame, key)
        self._settle_terminals()

    def _admit_new_scene(self, frame: Frame, key: HubScopedKey) -> None:
        """Place a scene the frame did not hold; active tab only for its first."""
        scene_id = key.local
        frame.scene_order.append(scene_id)
        self._widget_state.open(key)
        if frame.active_tab is None:
            frame.active_tab = scene_id
        self._book.set_frame(key, frame.frame_id)

    def _ask_for_a_look(self, frame: Frame, key: HubScopedKey) -> None:
        """Note the ask, and have the scene's documents open at their heading."""
        self._book.note_asked(HubScopedKey(frame.hub, frame.frame_id))
        if (state := self._widget_state.get(key)) is not None:
            state.forget_arrivals()

    def resolve_scene(self, scene_id: str) -> SceneMessage | None:
        """Find a scene in its frame, or None when no frame holds it."""
        frame = self._book.frame_of_scene(scene_id)
        return frame.scenes.get(scene_id) if frame is not None else None

    def dismiss_framed_scene(
        self, frame: Frame, scene_id: str, cause: RetiredCause = "dismissed"
    ) -> bool:
        """Remove a scene from this exact ``frame``; return True if now empty."""
        dismissed = frame.scenes.pop(scene_id, None)
        if dismissed is not None:
            key = HubScopedKey(frame.hub, scene_id)
            self._stale.notify(key, self._stale.in_tree(dismissed.elements), cause)
        frame.scene_order = [s for s in frame.scene_order if s != scene_id]
        self._widget_state.discard(HubScopedKey(frame.hub, scene_id))
        self._book.forget_scene_from(scene_id, frame.frame_id, frame.hub)
        if frame.active_tab == scene_id:
            frame.active_tab = frame.scene_order[0] if frame.scene_order else None
        self._settle_terminals()
        return not frame.scenes

    def dispose_frame(self, frame_id: str, hub: HubId = _NO_HUB) -> list[str]:
        """Remove a frame and its scenes and return the stale element IDs."""
        frame = self._book.pop_frame(frame_id, hub)
        if frame is None:
            return []
        self._owner_facts.prune(HubScopedKey(frame.hub, frame_id))
        for scene_id in frame.scene_order:
            self._widget_state.discard(HubScopedKey(frame.hub, scene_id))
        self._book.forget_scenes_of_frame(frame_id, frame.hub)
        stale = self._stale.notify_frame(frame)
        self._settle_terminals()
        return stale

    def blank_widget_state(self) -> WidgetState:
        """Return a widget state for no scene yet, sharing the table records."""
        return self._widget_state.blank()

    def _settle_terminals(self) -> None:
        """Report the terminal sessions the scenes still name.

        Every way an element leaves -- scene dismissal, frame disposal, clear
        and scene replacement -- ends here, so a terminal replica is released
        exactly when no element names it. A merely docked (hidden) frame keeps
        its scenes and therefore its replicas. A move into another frame
        reports once, after the destination holds the scene, so the replica
        survives the move.
        """
        if self._settling:
            return
        walk = SceneTreeWalk()
        self._on_terminals_held(
            frozenset(
                HubScopedKey(hub, session)
                for hub in self._book.scene_hubs()
                for scene in self._book.framed_scenes_of(hub)
                for session in walk.terminal_sessions(scene.elements)
            )
        )

    def frame_ids(self) -> frozenset[str]:
        return frozenset(self._book.frames)

    def scene_ids(self) -> frozenset[str]:
        return frozenset(self._book.scene_to_frame)

    def compensate(self, evicted: Evictions) -> None:
        """Give back the display-side optimism of interactions that were lost."""
        self._compensator.compensate(evicted)

    def widget_state_for(
        self,
        scene_id: str,
        hub: HubId | None = None,  # PY-TS-14: None = a queued interaction names no Hub
        *,
        hub_token: str | None = None,  # PY-TS-14: a queued interaction's Hub, if any
    ) -> WidgetState | None:
        """Return a scene's widget state in ``hub``, or in any Hub when none is named.

        ``hub_token`` names the Hub by the token an interaction carries; it wins over
        a guess, since two Hubs can hold the same scene id.

        A caller holding only a scene id (a queued interaction the user made at
        the Display) cannot name the Hub, and guessing the stub Hub misses every
        scene a real Hub owns. Two Hubs sharing a scene id resolve to one of them,
        as :meth:`resolve_scene` does.
        """
        if hub_token is not None:
            return self._widget_state.in_hub(scene_id, hub_token)
        if hub is None:
            return self._widget_state.of_scene(scene_id)
        key = HubScopedKey(hub, scene_id)
        state = self._widget_state.get(key)
        if state is not None:
            # A renderer cannot see its frame; a stacked one must not fill it.
            state.set(f"frame{state.STACKED_SUFFIX}", self._book.is_stacked(key))
        return state

    def widget_snapshot(self, key: HubScopedKey) -> WidgetState:
        """Copy one scene's settings without sharing any mutable rendering state."""
        state = self._widget_state.get(key)
        snapshot = (state or self.blank_widget_state()).for_capture()
        snapshot.set(f"frame{snapshot.STACKED_SUFFIX}", self._book.is_stacked(key))
        return snapshot

    def all_widget_snapshots(self) -> dict[str, dict[str, WireScalar]]:
        """Return every tracked scene's curated widget-state snapshot, keyed by id."""
        return self._widget_state.snapshots()

    def frame_presentations(self) -> list[dict[str, object]]:
        """Return every frame's Display-owned facts: visibility, active tab, cascade."""
        return [frame.presentation() for frame in self._book.frames.values()]

    @property
    def widget_state_count(self) -> int:
        """Return the number of scenes holding widget state."""
        return len(self._widget_state)

    # -- scene-replacement helpers -----------------------------------------

    def _replace_scene_state(
        self, key: HubScopedKey, msg: SceneMessage, old_scene: SceneMessage | None
    ) -> None:
        """Drain stale IDs no surviving scene holds and discard their widget state."""
        if old_scene is None:
            return
        stale_ids = self._stale.dropped_by(msg, old_scene)
        self._stale.notify(key, stale_ids, "replaced")
        self._widget_state.retire_elements(key, stale_ids)
