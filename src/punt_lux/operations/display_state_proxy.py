"""DisplayStateProxy — the Display's own widget/frame state, scoped to the caller.

Structurally identical in shape to ``DisplayFactProxy``: one proxied round trip
over ``DisplayLink.query``, narrowed to a typed result or an ``OpError`` —
never installed as Hub state. The wire reply's scenes arrive as bare scalar
mappings, not the ``{"values": ...}`` shape :class:`WidgetSnapshot` wants, so
this proxy validates the caller's own scenes against that wire shape here, at
the decode boundary it owns, before ``DisplayStateSnapshot`` is assembled.

The display holds every connection's scenes in one flat reply — its one client
is the Hub, not an end caller, so it has no notion of "whose scene is this."
This proxy is the only place that narrows the reply to the caller's own
connection before a composed id is stripped to its local one, so one agent's
widget values (a color picker's chosen color, a text field's typed content)
can never leak into another's read.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, cast, final

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    ValidationInfo,
    field_validator,
)

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.display_state import (
    DisplayStateSnapshot,
    FramePresentation,
    WidgetSnapshot,
)

if TYPE_CHECKING:
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.wire.model.scope import Scope

__all__ = ["DisplayStateProxy"]

logger = logging.getLogger(__name__)


class _RawDisplayState(BaseModel):
    """The wire envelope of a ``display_state`` reply, narrowed to one caller.

    The reply spans every connection the Hub has ever pushed to the display, each
    scene keyed by its composed id. Validating with ``context={"scope": scope}``
    drops every scene the caller does not own *before* any value is checked, so
    another connection's malformed scene can never fail this caller's read, and
    a fault in the caller's own scene reports only the ``scenes`` section.
    """

    model_config = ConfigDict(frozen=True)

    scenes: dict[str, WidgetSnapshot]
    frames: list[FramePresentation]

    @field_validator("scenes", mode="before")
    @classmethod
    def _owned_scenes(cls, raw: object, info: ValidationInfo) -> object:
        """Return only the caller's scenes, keyed by local id, as widget mappings.

        Filtering to one connection before stripping the composed prefix is what
        keeps two connections that chose the same local scene name (``"chart"``)
        from overwriting each other; within one connection a duplicate local id
        is impossible, because ``ConnectionScopedId`` composes
        ``connection_id + SEPARATOR + local_id`` and partitions on the first
        separator.
        """
        if not isinstance(raw, dict):
            return raw  # the field's own type check reports it
        scope = cast("Scope", cast("dict[str, object]", info.context)["scope"])
        return cls._widget_mappings(cast("dict[str, object]", raw), scope)

    @classmethod
    def _widget_mappings(
        cls, scenes: dict[str, object], scope: Scope
    ) -> dict[str, dict[str, object]]:
        """Return ``scope``'s scenes keyed by local id, each as a ``values`` mapping."""
        return {
            local_id: {"values": values}
            for scene_id, values in scenes.items()
            if (local_id := cls._local_id_if_owned(scene_id, scope)) is not None
        }

    def localized_frames(self, scope: Scope) -> list[FramePresentation]:
        """Return every frame, with the caller's own frame and tab ids localized."""
        return [self._localized(frame, scope) for frame in self.frames]

    @classmethod
    def _localized(cls, frame: FramePresentation, scope: Scope) -> FramePresentation:
        """Return ``frame`` with its own id and active tab localized to ``scope``."""
        # A composed local id is never blank (DES-086), so `or` safely falls
        # back to the original composed value when this caller owns neither.
        by, tab = cls._local_id_if_owned, frame.active_tab
        return frame.model_copy(
            update={
                "frame_id": by(frame.frame_id, scope) or frame.frame_id,
                "active_tab": by(tab, scope) if tab is not None else None,
            }
        )

    @staticmethod
    def _local_id_if_owned(scene_id: str, scope: Scope) -> str | None:
        """Return ``scene_id``'s local id when ``scope`` owns it, else ``None``."""
        try:
            composed = ConnectionScopedId.from_composed(scene_id)
        except ValueError:
            logger.warning("non-composed store key at display_state: %r", scene_id)
            return None
        if composed.connection_id != scope.connection_id:
            return None
        return composed.local_id


@final
class DisplayStateProxy:
    """Proxy the Display's own widget/frame state, scoped to the caller's own scenes."""

    _port: DisplayPort
    __slots__ = ("_port",)

    def __new__(cls, port: DisplayPort) -> Self:
        self = super().__new__(cls)
        self._port = port
        return self

    def snapshot(self, scope: Scope) -> DisplayStateSnapshot | OpError:
        """Return ``scope``'s own widget/frame state, scene ids normalized."""
        payload = self._port.query("display_state", {}).resolve()
        if isinstance(payload, OpError):
            return payload
        try:
            raw = _RawDisplayState.model_validate(payload, context={"scope": scope})
        except ValidationError as exc:
            return self._malformed(exc)
        return DisplayStateSnapshot(
            scenes=raw.scenes, frames=raw.localized_frames(scope)
        )

    @staticmethod
    def _malformed(exc: ValidationError) -> OpError:
        """Return a fault naming the reply section only, never a scene or widget.

        The reply spans every connection, so the failing location may belong to
        another caller; the section (``scenes`` or ``frames``) is all that is
        safe to return. A scene fault is always the caller's own, because every
        other scene was dropped before validation.
        """
        errors = exc.errors()
        loc = errors[0]["loc"]
        section = str(loc[0]) if loc else "reply"
        logger.warning(
            "malformed display_state reply in %s: first error %s, %d errors, "
            "loc depth %d",
            section,
            errors[0]["type"],
            len(errors),
            len(loc),
        )
        return OpError(code="fault", reason=f"malformed display_state reply: {section}")
