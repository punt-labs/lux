"""SceneSubmission — a scene offered for installation: its roots, name, frame, life.

What every install takes, whether the tree came off the wire or the Hub built it
itself. The four values are decided together and used together — the request that
names a scene names its elements, the frame they go in, and the deadline they
live under — so they travel as one value and the gate can accept or reject the
whole of it.

The frame is a :class:`~punt_lux.hub.scene_presentation.ScenePresentation`,
which this composes: the presentation is the frame's own id, title, and size,
while a submission is the whole offering.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.element import Element as DomainElement
    from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId
    from punt_lux.wire.model.scene_presentation import ScenePresentation

__all__ = ["SceneSubmission"]


@dataclass(frozen=True, slots=True)
class SceneSubmission:
    """Element roots offered as one scene, with the frame and lifetime to show them."""

    elements: Sequence[DomainElement]
    scene_id: SceneId
    presentation: ScenePresentation
    # Absence is the contract: a frame with no deadline never expires, and a
    # re-show that names none clears whatever deadline the last one armed.
    ttl_seconds: float | None
    # Absent when the owner asked no outcome of this show.
    request: ShowRequestId | None = None
    # Absent for a show and for an owner that numbers nothing.
    push: PushNumber | None = None

    @classmethod
    def of(
        cls,
        elements: Sequence[DomainElement],
        scene_id: str,
        presentation: ScenePresentation,
        ttl_seconds: float | None,
        request: ShowRequestId | None = None,
    ) -> Self:
        """Offer the scene a surface named as a string — every wire scene id."""
        return cls(elements, SceneId(scene_id), presentation, ttl_seconds, request)

    def pushed(self, number: PushNumber | None) -> Self:
        """Return this submission numbered as the owner's push ``number``."""
        return replace(self, push=number)

    @property
    def name(self) -> str:
        """The scene id as the surfaces spell it, for a result a caller reads."""
        return str(self.scene_id)

    def scoped(self, owner: ConnectionId) -> Self:
        """Return this submission with its scene and frame ids namespaced to `owner`.

        Composing each id independently from the same raw value, against the
        same owner, preserves the default ``frame_id == scene_id`` invariant
        for free (DES-086). Raises ``ValueError`` for an id that cannot be
        composed; the caller turns that into an ``OpError`` at the boundary.
        """
        return replace(
            self,
            scene_id=SceneId(ConnectionScopedId.compose(owner, str(self.scene_id))),
            presentation=self.presentation.scoped(owner),
        )
