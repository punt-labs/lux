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
from dataclasses import dataclass
from operator import itemgetter
from typing import TYPE_CHECKING, Self, cast, final

from pydantic import (
    BaseModel,
    ConfigDict,
    ValidationError,
    ValidationInfo,
    field_validator,
)

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.display_state import (
    DisplayStateSnapshot,
    FramePresentation,
    WidgetSnapshot,
)

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.wire.model.scope import Scope

__all__ = ["DisplayStateProxy"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _FrameReport:
    """The frames of a reply to report, and the oddities worth one log line each."""

    kept: list[object]
    skipped: int
    stray_ids: int
    stray_tabs: int

    def warn(self) -> None:
        """Log the skipped malformed frames and the non-composed ids, once each."""
        if self.skipped:
            logger.warning(
                "skipped %d malformed frames of other connections in display_state",
                self.skipped,
            )
        if self.stray_ids + self.stray_tabs:
            logger.warning(
                "display_state reply held %d frame ids and %d active tabs "
                "that are not composed",
                self.stray_ids,
                self.stray_tabs,
            )


@final
class _CallerScope:
    """What of a ``display_state`` reply belongs to one caller, and how to name it.

    The reply spans every connection, each scene and frame keyed by its composed
    id. This class is the only place that decides ownership, so a connection's
    ids and faults never leak into, or fail, another caller's read.
    """

    _owner: ConnectionId
    __slots__ = ("_owner",)

    def __new__(cls, owner: ConnectionId) -> Self:
        self = super().__new__(cls)
        self._owner = owner
        return self

    @classmethod
    def of(cls, info: ValidationInfo) -> Self:
        """Return the caller named by the validation context's scope.

        Raises:
            ProgrammerError: The context carries no scope. pydantic would wrap a
                ``ValueError`` into a malformed-reply fault; a missing context is
                the caller's bug and must fail loudly.
        """
        context = info.context
        scope = (
            cast("dict[str, object]", context).get("scope")
            if isinstance(context, dict)
            else None
        )
        if scope is None:
            msg = "display_state validation context must carry the caller's scope"
            raise ProgrammerError(msg)
        return cls(cast("Scope", scope).connection_id)

    def scenes(self, raw: dict[str, object]) -> dict[str, dict[str, object]]:
        """Return the caller's scenes keyed by local id, each as a ``values`` mapping.

        Filtering to one connection before stripping the composed prefix is what
        keeps two connections that chose the same local scene name (``"chart"``)
        from overwriting each other; within one connection a duplicate local id
        is impossible, because ``ConnectionScopedId`` composes
        ``connection_id + SEPARATOR + local_id`` and partitions on the first
        separator.
        """
        return {
            local_id: {"values": values}
            for key, values in raw.items()
            if (local_id := self._local_id(key, self._owner)) is not None
        }

    def frames(self, raw: list[object]) -> _FrameReport:
        """Return the frames to report, and what was skipped or stray, for the log.

        Every connection's frames stay reported; only a malformed frame positively
        owned by another connection is skipped, so it cannot fail the caller's
        read. A malformed frame whose owner cannot be told is the caller's to see.
        """
        kept = [frame for frame in raw if self._reportable(frame, self._owner)]
        pairs = list(map(self._ids_of, raw))
        return _FrameReport(
            kept,
            len(raw) - len(kept),
            sum(map(self._is_stray, map(itemgetter(0), pairs))),
            sum(map(self._is_stray, map(itemgetter(1), pairs))),
        )

    def localized(self, frame: FramePresentation) -> FramePresentation:
        """Return ``frame`` with its own id and active tab localized to the caller."""
        # A composed local id is never blank (DES-086), so `or` safely falls
        # back to the original composed value when the caller owns neither.
        tab = frame.active_tab
        return frame.model_copy(
            update={
                "frame_id": self._local_id(frame.frame_id, self._owner)
                or frame.frame_id,
                "active_tab": self._local_id(tab, self._owner)
                if tab is not None
                else None,
            }
        )

    @staticmethod
    def is_string_keyed(raw: object) -> bool:
        """Return whether ``raw`` is a mapping whose every key is a string."""
        return isinstance(raw, dict) and all(
            isinstance(key, str) for key in cast("dict[object, object]", raw)
        )

    @classmethod
    def stray_keys(cls, raw: dict[str, object]) -> int:
        """Return how many store keys are not composed ids at all."""
        return sum(1 for key in raw if cls._composed(key) is None)

    @classmethod
    def _reportable(cls, frame: object, owner: ConnectionId) -> bool:
        """Return whether ``frame`` is well-formed, or not positively another's."""
        return cls._is_frame(frame) or not cls._is_foreign(frame, owner)

    @classmethod
    def _is_foreign(cls, frame: object, owner: ConnectionId) -> bool:
        """Return whether ``frame``'s id parses and names a connection but ``owner``."""
        frame_id = cls._frame_id(frame)
        if not isinstance(frame_id, str):
            return False
        composed = cls._composed(frame_id)
        return composed is not None and composed.connection_id != owner

    @staticmethod
    def _ids_of(frame: object) -> tuple[object, object]:
        """Return a frame mapping's frame_id and active_tab, None if absent."""
        if not isinstance(frame, dict):
            return (None, None)
        ids = cast("dict[str, object]", frame)
        return (ids.get("frame_id"), ids.get("active_tab"))

    @classmethod
    def _is_stray(cls, ident: object) -> bool:
        """Return whether ``ident`` is a string that is not a composed id."""
        return isinstance(ident, str) and cls._composed(ident) is None

    @staticmethod
    def _frame_id(frame: object) -> object:
        """Return a frame mapping's raw ``frame_id``; ``None`` for any other value."""
        if not isinstance(frame, dict):
            return None
        return cast("dict[str, object]", frame).get("frame_id")

    @staticmethod
    def _is_frame(raw: object) -> bool:
        """Return whether ``raw`` validates as a :class:`FramePresentation`."""
        try:
            FramePresentation.model_validate(raw)
        except ValidationError:
            return False
        return True

    @classmethod
    def _local_id(cls, store_key: str, owner: ConnectionId) -> str | None:
        """Return ``store_key``'s local id when ``owner`` owns it, else ``None``."""
        composed = cls._composed(store_key)
        if composed is None or composed.connection_id != owner:
            return None
        return composed.local_id

    @staticmethod
    def _composed(store_key: str) -> ConnectionScopedId | None:
        """Return ``store_key`` parsed as a composed id; ``None`` when it is not one."""
        try:
            return ConnectionScopedId.from_composed(store_key)
        except ValueError:
            return None


class _RawDisplayState(BaseModel):
    """The wire envelope of a ``display_state`` reply, narrowed to one caller.

    Validating with ``context={"scope": scope}`` hands each field to
    :class:`_CallerScope` *before* its values are checked, so no other
    connection's fault can fail this caller's read. A fault in the caller's own
    scene or frame reports only its section.
    """

    model_config = ConfigDict(frozen=True)

    scenes: dict[str, WidgetSnapshot]
    frames: list[FramePresentation]

    @field_validator("scenes", mode="before")
    @classmethod
    def _owned_scenes(cls, raw: object, info: ValidationInfo) -> object:
        """Return only the caller's scenes, as widget mappings keyed by local id."""
        caller = _CallerScope.of(info)  # before any guard: a missing scope is a bug
        if not _CallerScope.is_string_keyed(raw):
            return raw  # the field's own type check reports it
        scenes = cast("dict[str, object]", raw)
        if _CallerScope.stray_keys(scenes):
            logger.warning("display_state reply held a store key that is not composed")
        return caller.scenes(scenes)

    @field_validator("frames", mode="before")
    @classmethod
    def _reportable_frames(cls, raw: object, info: ValidationInfo) -> object:
        """Return the frames, minus another connection's malformed ones."""
        caller = _CallerScope.of(info)  # before any guard: a missing scope is a bug
        if not isinstance(raw, list):
            return raw  # the field's own type check reports it
        report = caller.frames(cast("list[object]", raw))
        report.warn()
        return report.kept

    def localized_frames(self, caller: _CallerScope) -> list[FramePresentation]:
        """Return every frame, with the caller's own frame and tab ids localized."""
        return [caller.localized(frame) for frame in self.frames]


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
            scenes=raw.scenes,
            frames=raw.localized_frames(_CallerScope(scope.connection_id)),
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
