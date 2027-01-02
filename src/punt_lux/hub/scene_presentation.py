"""Hub-owned registry of scene presentation values."""

from __future__ import annotations

from dataclasses import replace
from operator import attrgetter
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_ending_conflict import FrameEndingConflictError
from punt_lux.wire.model import scene_presentation
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.model.id_separator import ID_SEPARATOR

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.frame_ending import FrameEnding
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scope import Scope

__all__ = ["ScenePresentationRegistry"]


@final
class ScenePresentationRegistry:
    """``SceneId → ScenePresentation`` — where and how each scene was shown.

    ``presentation_for`` is total: an unrecorded scene falls back to a
    presentation framed by its own id, so a resend of a never-explicitly-framed
    scene lands where it always did. Kept until blanked away or re-shown.
    """

    _presentations: dict[SceneId, scene_presentation.ScenePresentation]
    # Shows that asked for a look and have not reached the Display yet.
    _asking: dict[SceneId, scene_presentation.ScenePresentation]
    __slots__ = ("_asking", "_presentations")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._presentations = {}
        self._asking = {}
        return self

    def record(
        self, scene_id: SceneId, presentation: scene_presentation.ScenePresentation
    ) -> None:
        """Remember how a scene was shown, for a later whole-scene resend.

        Dict order is each frame's entry order, the rule the Display's
        ``Frame.scene_order`` follows too: a scene moved into a frame joins its
        end, a re-show in place keeps its seat. Overwriting a key keeps its slot,
        so a move drops the old entry first.

        An ask for a look is held apart until delivered, so a later repaint of
        this scene does not repeat it.
        """
        if presentation.worth_a_look or scene_id in self._asking:
            self._asking[scene_id] = replace(presentation, worth_a_look=True)
            presentation = replace(presentation, worth_a_look=False)
        held = self._presentations.get(scene_id, presentation)
        if held.frame_id != presentation.frame_id:
            del self._presentations[scene_id]
        self._presentations[scene_id] = presentation
        if presentation.frame_title:
            self._retitle(presentation.frame_id, presentation.frame_title)

    def _retitle(self, frame_id: str, title: str) -> None:
        """Keep the last supplied heading on every scene for reads and resends."""
        for sid, held in self._presentations.items():
            if held.frame_id != frame_id or held.frame_title == title:
                continue
            self._presentations[sid] = replace(held, frame_title=title)

    def framed_from(
        self,
        presentation: scene_presentation.ScenePresentation,
        scope: Scope,
        publisher: ClientIdentity | None,
        holds_roots: Callable[[SceneId], bool],
    ) -> scene_presentation.ScenePresentation:
        """Preserve origin for a lifetime, trusting saved facts only on Hub replay."""
        held = next(iter(self._live(presentation.frame_id, holds_roots)), None)
        if held is not None:
            return replace(
                presentation,
                origin=held.origin,
                provenance=held.provenance,
                launch_seat=held.launch_seat,
                frame_title=presentation.frame_title or held.frame_title,
            )
        if scope.provenance == "on_behalf_of" and presentation.provenance is not None:
            return presentation
        source = (
            FrameProvenance.published_by(publisher, passive=False)
            if publisher
            else FrameProvenance.unidentified(scope)
        )
        return replace(presentation, origin=scope.frame_origin, provenance=source)

    def _live(
        self, frame_id: str, holds_roots: Callable[[SceneId], bool]
    ) -> Iterable[scene_presentation.ScenePresentation]:
        return (
            entry
            for scene_id, entry in self._presentations.items()
            if entry.frame_id == frame_id and holds_roots(scene_id)
        )

    def forget(self, scene_id: SceneId) -> None:
        """Drop a scene's presentation; a no-op if it was never recorded."""
        self._presentations.pop(scene_id, None)
        self._asking.pop(scene_id, None)

    def delivered(
        self, scene_id: SceneId, sent: scene_presentation.ScenePresentation
    ) -> None:
        """Note that ``sent`` reached the Display; its ask is not made again.

        A show that asked again since ``sent`` was read keeps its ask.
        """
        if self._asking.get(scene_id) is sent:
            del self._asking[scene_id]

    def presentation_for(
        self, scene_id: SceneId
    ) -> scene_presentation.ScenePresentation:
        """Return the scene's recorded presentation, or a self-framed default."""
        return self._asking.get(scene_id) or self.recorded(scene_id)

    def recorded(self, scene_id: SceneId) -> scene_presentation.ScenePresentation:
        """Read persistent facts independently of a one-shot notification in flight."""
        return self._presentations.get(
            scene_id
        ) or scene_presentation.ScenePresentation(frame_id=str(scene_id))

    def scenes_in_frame(self, frame_id: str) -> list[SceneId]:
        """Return every recorded scene shown in ``frame_id``, oldest entrant first."""
        here = filter(lambda e: e[1].frame_id == frame_id, self._presentations.items())
        return [scene_id for scene_id, _ in here]

    def scenes_by_frame(self, frame_ids: Iterable[str]) -> dict[str, list[SceneId]]:
        """Return the recorded scenes of each of ``frame_ids``, in one pass.

        Every requested frame has a key, empty when no scene is recorded in it.
        """
        grouped: dict[str, list[SceneId]] = {frame_id: [] for frame_id in frame_ids}
        for scene_id, held in self._presentations.items():
            if held.frame_id in grouped:
                grouped[held.frame_id].append(scene_id)
        return grouped

    def require_ending(
        self,
        presentation: scene_presentation.ScenePresentation,
        holds_roots: Callable[[SceneId], bool],
    ) -> None:
        """Raise unless ``presentation`` declares the ending its frame already holds.

        One frame has one lifetime and one close-button action, fixed by its first
        show and unchangeable while the frame holds any scene, the offering scene's
        own earlier entry included. A scene moving between frames is checked
        against the frame it enters. A scene with no roots (cleared, its entry
        kept only until the Display is told) no longer fixes the declaration.

        Raises:
            FrameEndingConflictError: the frame holds a different declaration.
        """
        for held in self._live(presentation.frame_id, holds_roots):
            if held.ending != presentation.ending:
                raise FrameEndingConflictError.of(
                    presentation.frame_id, held.ending, presentation.ending
                )

    def ending_of(
        self, frame_id: str, holds_roots: Callable[[SceneId], bool]
    ) -> FrameEnding:
        """Return the ending ``frame_id`` holds; every scene with roots shares it.

        Raises:
            LookupError: no scene of the frame holds roots.
        """
        for held in self._live(frame_id, holds_roots):
            return held.ending
        raise LookupError(frame_id)

    def owned_frame_ids(
        self, connection: ConnectionId, holds_roots: Callable[[SceneId], bool]
    ) -> tuple[str, ...]:
        """Return the ``owned`` frames ``connection`` created that still hold content.

        A frame id is scoped to the connection that showed into it (DES-086), so
        its prefix names its one owner. A frame whose every scene was cleared
        holds nothing for a departure to remove.
        """
        prefix = f"{connection}{ID_SEPARATOR}"
        return tuple(
            dict.fromkeys(
                held.frame_id
                for scene_id, held in self._presentations.items()
                if held.ending.lifetime == "owned"
                and held.frame_id.startswith(prefix)
                and holds_roots(scene_id)
            )
        )

    def frame_id_for_local(
        self, local_id: str, *, connection: ConnectionId
    ) -> str | None:
        """Return ``connection``'s own frame id named ``local_id``, or None."""
        scoped_id = ConnectionScopedId.compose(connection, local_id)
        frame_ids = map(attrgetter("frame_id"), self._presentations.values())
        return scoped_id if scoped_id in frame_ids else None
