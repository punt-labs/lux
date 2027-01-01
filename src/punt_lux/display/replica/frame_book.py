"""Index frames by Hub and frame ID so identical IDs do not collide.

Scene placement is a composed :class:`SceneIndex`, not this class's own state.
"""

from __future__ import annotations

from dataclasses import replace
from itertools import chain, count
from types import MappingProxyType
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.frame import Frame
from punt_lux.display.replica.frame_visibility import FrameVisibility
from punt_lux.display.replica.scene_index import SceneIndex
from punt_lux.display.replica.window_hints import NO_FLAGS
from punt_lux.wire.model.identity import HubId, HubScopedKey, HubScopedStore
from punt_lux.wire.model.publication_id import is_publication

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping

    from punt_lux.display.replica.frame_disposer import FrameDisposer
    from punt_lux.wire.model import SceneMessage
    from punt_lux.wire.model.frame_generation import FrameGeneration

__all__ = ["FrameBook"]

# A content write's own-Hub default; production always resolves the real HubId.
_NO_HUB = HubId.stub()


@final
class FrameBook:
    """Own Hub-scoped frames and delegate scene placement to a separate index.

    Scene placement is delegated to a composed :class:`SceneIndex`.
    """

    _frames: HubScopedStore[Frame]
    _on_raised: Callable[[HubScopedKey], None]
    _scene_index: SceneIndex
    _closed: list[HubScopedKey]
    _purged: dict[HubScopedKey, tuple[FrameGeneration, FrameVisibility]]
    _asked: list[HubScopedKey]  # frames a show asked the person to look at
    __slots__ = (
        "_asked",
        "_closed",
        "_frames",
        "_on_raised",
        "_purged",
        "_scene_index",
    )

    def __new__(
        cls,
        on_raised: Callable[[HubScopedKey], None] = lambda _key: None,
    ) -> Self:
        """Build an empty book; ``on_raised`` hears each frame brought forward."""
        self = super().__new__(cls)
        self._frames = HubScopedStore()
        self._on_raised = on_raised
        self._scene_index = SceneIndex()
        self._closed = []
        self._purged = {}
        self._asked = []
        return self

    @property
    def frames(self) -> Mapping[str, Frame]:
        """Return a read-only flattened snapshot where the last frame wins a collision.

        Use :meth:`frame` for a collision-safe write path.
        """
        return MappingProxyType(self._frames.flatten())

    def frame(self, frame_id: str, hub: HubId = _NO_HUB) -> Frame | None:
        """Return Hub-scoped frame addresses, or ``None`` when absent."""
        return self._frames.get(HubScopedKey(hub, frame_id))

    @property
    def scene_to_frame(self) -> Mapping[str, str]:
        return self._scene_index.scene_to_frame

    @property
    def scene_to_owner(self) -> Mapping[str, int]:
        return self._scene_index.scene_to_owner

    def frame_of_scene(self, scene_id: str) -> Frame | None:
        """Find the scene frame in the flattened best-effort view."""
        frame_id = self._scene_index.scene_to_frame.get(scene_id)
        return self._frames.flatten().get(frame_id) if frame_id is not None else None

    def frame_of_hub_scene(self, key: HubScopedKey) -> Frame | None:
        """Find the scene frame within its owning Hub only."""
        frame_id = self._scene_index.frame_id_of(key)
        if frame_id is None:
            return None
        return self._frames.get(HubScopedKey(key.hub, frame_id))

    def is_stacked(self, key: HubScopedKey) -> bool:
        """Return whether the scene shares a stack-layout frame with others."""
        frame = self.frame_of_hub_scene(key)
        if frame is None:
            return False
        return len(frame.scenes) > 1 and frame.hints.layout == "stack"

    def scene_to_frame_for_hub(self, hub: HubId) -> Iterator[tuple[str, str]]:
        return self._scene_index.for_hub(hub)

    def scene_hubs(self) -> frozenset[HubId]:
        return self._scene_index.hubs()

    def framed_scenes(self) -> Iterator[SceneMessage]:
        """Yield every scene held by any frame."""
        return chain.from_iterable(f.scenes.values() for f in self._frames.values())

    def framed_scenes_of(self, hub: HubId) -> Iterator[SceneMessage]:
        """Yield every scene held by a frame of ``hub``."""
        return chain.from_iterable(
            f.scenes.values() for f in self._frames.values() if f.hub == hub
        )

    def on_screen(self) -> list[Frame]:
        """Return the frames that are painted, in insertion order."""
        return [f for f in self._frames.values() if f.is_on_screen]

    def all(self) -> list[Frame]:
        """Return every frame, from every Hub, on screen or docked."""
        return list(self._frames.values())

    def docked(self) -> list[Frame]:
        """Return the frames the dock bar shows a pill for."""
        return [f for f in self._frames.values() if f.is_docked]

    def admit(self, msg: SceneMessage, hub: HubId, disposer: FrameDisposer) -> bool:
        """Retire a showing even when the Hub coalesced its blank with a reopen."""
        frame = self.frame(msg.frame_id, hub)
        if frame is None or not frame.scene_order:
            return True
        held = frame.scenes[frame.scene_order[0]].frame_generation
        if held.supersedes(msg.frame_generation):
            return False
        if msg.frame_generation.supersedes(held):
            disposer.dispose_frame(frame.frame_id, hub)
            self.note_closed(frame.key)
        return True

    def purging(self, frame: Frame, scene_id: str) -> None:
        """Keep the last scene's placement until the layout observes the loss."""
        if frame.scene_order == [scene_id]:
            generation = frame.scenes[scene_id].frame_generation
            self._purged[frame.key] = generation, frame.visibility

    def _visibility(self, key: HubScopedKey, msg: SceneMessage) -> FrameVisibility:
        """Restore visibility when a purged frame returns before the next paint."""
        previous = self._purged.pop(key, None)
        if previous:
            generation, visibility = previous
            if not msg.frame_generation.supersedes(generation):
                return visibility
            self.note_closed(key)
        if is_publication(key.local):
            return FrameVisibility.DOCKED
        return FrameVisibility.ON_SCREEN

    def ensure(self, msg: SceneMessage, owner_fd: int, hub: HubId = _NO_HUB) -> Frame:
        """Create or refresh the scene's frame under its owning Hub."""
        frame = self._frames.get(HubScopedKey(hub, msg.frame_id))
        if frame is None:
            return self._born(msg, owner_fd, hub)
        frame.owner_fds.add(owner_fd)
        self._adopt_presentation(frame, msg)
        return frame

    def _born(self, msg: SceneMessage, owner_fd: int, hub: HubId) -> Frame:
        """Build and hold a frame for a scene naming one that does not exist yet."""
        frame_id = msg.frame_id
        frame = Frame(
            hub=hub,
            frame_id=frame_id,
            title=msg.frame_title or msg.title or frame_id,
            owner_fds={owner_fd},
            scenes={},
            scene_order=[],
            visibility=self._visibility(HubScopedKey(hub, frame_id), msg),
            cascade_index=self._next_cascade_index(),
            initial_size=msg.frame_size,
            flags=self._declared_flags(msg),
            layout=msg.frame_layout or "tab",
            scope_label=msg.frame_scope_label,
            end_action=msg.frame_end_action,
            generation=msg.frame_generation,
            origin=msg.frame_origin,
        )
        self._frames.put(HubScopedKey(hub, frame_id), frame)
        return frame

    @staticmethod
    def _declared_flags(msg: SceneMessage) -> Mapping[str, bool]:
        """Return the flags the scene declares, none when it declares none."""
        return msg.frame_flags or NO_FLAGS

    @staticmethod
    def _adopt_presentation(frame: Frame, msg: SceneMessage) -> None:
        """Apply supplied frame presentation fields without resetting omitted ones."""
        frame.heading.adopt(msg.frame_title, msg.frame_scope_label)
        if msg.frame_flags is not None:
            frame.hints = replace(frame.hints, flags=msg.frame_flags)
        if msg.frame_layout is not None:
            frame.hints = replace(frame.hints, layout=msg.frame_layout)
        frame.end_button.adopt(msg.frame_end_action, msg.frame_generation)

    def hub_count(self) -> int:
        return self._frames.hub_count()

    def __len__(self) -> int:
        return len(self._frames)

    def minimize(self, frame_id: str) -> None:
        """Dock a named frame if it exists in the flattened view.

        No-op if it is gone -- a visibility gesture, so this resolves through the
        flattened view like :attr:`frames`.
        """
        frame = self._frames.flatten().get(frame_id)
        if frame is not None:
            frame.minimize()

    def restore(self, frame_id: str, hub: HubId = _NO_HUB) -> bool:
        """Bring an existing frame forward and announce it, within the named Hub.

        A named Hub scopes the lookup to its own frames, so a callback item never
        reopens another Hub's identically-named frame; ``_NO_HUB`` keeps the flattened
        best-effort view for callers without a Hub identity.
        """
        frame = (
            self._frames.get(HubScopedKey(hub, frame_id))
            if hub != _NO_HUB
            else self._frames.flatten().get(frame_id)
        )
        if frame is None:
            return False
        frame.restore()
        self._on_raised(HubScopedKey(frame.hub, frame.frame_id))
        return True

    def note_closed(self, key: HubScopedKey) -> None:
        """Record that ``key``'s frame was closed, not merely lost."""
        self._closed.append(key)

    def take_closed(self) -> tuple[HubScopedKey, ...]:
        """Return the frames closed since last asked, then forget them."""
        self._purged.clear()
        closed, self._closed = tuple(self._closed), []
        return closed

    def note_asked(self, key: HubScopedKey) -> None:
        """Record that a show asked the person to look at ``key``'s frame."""
        self._asked.append(key)

    def take_asked(self) -> tuple[HubScopedKey, ...]:
        """Return the frames asked about since last time, then forget them."""
        asked, self._asked = tuple(self._asked), []
        return asked

    def reassign_scenes_of(self, departed_fd: int, orphan_fd: int) -> None:
        """Transfer framed scenes to a surviving co-owner or the orphan descriptor.

        Scenes persist; never dismissed. Each frame's own Hub scopes its reassignment,
        so a second Hub's identically-named scene is never a candidate.
        """
        for frame in self._frames.values():
            frame.owner_fds.discard(departed_fd)
            heir = next(iter(frame.owner_fds), orphan_fd)
            scenes = frozenset(frame.scene_order)
            self._scene_index.reassign_owner(frame.hub, departed_fd, heir, scenes)

    def set_frame(self, key: HubScopedKey, frame_id: str) -> None:
        """Record which Hub-scoped scene now holds ``frame_id``."""
        self._scene_index.set_frame(key, frame_id)

    def record_owner(self, key: HubScopedKey, owner_fd: int) -> None:
        """Record the owning client fd for a Hub-scoped framed scene."""
        self._scene_index.record_owner(key, owner_fd)

    def forget_scene(self, scene_id: str) -> None:
        """Drop a scene's frame and owner mappings, across every Hub."""
        self._scene_index.forget_scene(scene_id)

    def forget_scene_from(
        self, scene_id: str, frame_id: str, hub: HubId = _NO_HUB
    ) -> None:
        """Drop the placement for precisely this Hub and scene."""
        self._scene_index.forget_scene_from(scene_id, frame_id, hub)

    def forget_scenes_of_frame(self, frame_id: str, hub: HubId = _NO_HUB) -> None:
        """Drop this Hub's placements for the frame without touching other Hubs."""
        self._scene_index.forget_scenes_of_frame(frame_id, hub)

    def pop_frame(self, frame_id: str, hub: HubId = _NO_HUB) -> Frame | None:
        """Remove and return a frame."""
        return self._frames.remove(HubScopedKey(hub, frame_id))

    def _next_cascade_index(self) -> int:
        """Return the smallest cascade index no live frame is using."""
        used = {f.cascade_index for f in self._frames.values()}
        return next(i for i in count() if i not in used)
