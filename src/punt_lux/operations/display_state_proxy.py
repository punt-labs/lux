"""DisplayStateProxy — the Display's own widget/frame state, scoped to the caller.

Structurally identical in shape to ``DisplayFactProxy``: one proxied round trip
over ``DisplayLink.query``, narrowed to a typed result or an ``OpError`` —
never installed as Hub state. The wire reply's scenes arrive as bare scalar
mappings, not the ``{"values": ...}`` shape :class:`WidgetSnapshot` wants, so
this proxy validates the caller's own scenes against that wire shape here, at
the decode boundary it owns, before ``DisplayStateSnapshot`` is assembled.

The display holds every connection's scenes and frames in one flat reply — its
one client is the Hub, not an end caller, so it has no notion of "whose scene
is this." A caller's read holds only the scenes and frames whose key or
``frame_id`` composes to its own connection (DES-086, DES-092). Everything else
is dropped before validation: another connection's entries, entries with no
identifiable owner, and non-string scene keys. The ownerless ones are logged as
a count, never as ids. So no entry the caller does not own can leak into, or
fail, its read: only a malformed section (the Display's fault) or the caller's
own entry can. One agent's widget values (a color picker's chosen color, a text
field's typed content) can never reach another's.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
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
    from collections.abc import Callable

    from pydantic_core import ErrorDetails

    from punt_lux.operations.display_port import DisplayPort
    from punt_lux.operations.room_access import RoomAccess
    from punt_lux.wire.model.scope import Scope

__all__ = ["DisplayStateProxy"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class _Narrowed:
    """What of a reply section the caller owns, and how many entries had no owner."""

    # A dict of scenes or a list of frames, handed to pydantic before its own
    # validation, so the precise type is only known to the field.
    kept: object
    ownerless: int
    hidden_tabs: int = 0

    def warn(self, noun: str) -> None:
        """Log the counts of entries with no owner and of tabs hidden, once each."""
        if self.ownerless:
            logger.warning(
                "display_state reply held %d %s with no identifiable owner",
                self.ownerless,
                noun,
            )
        if self.hidden_tabs:
            logger.warning(
                "display_state reply held %d active tabs the caller does not own",
                self.hidden_tabs,
            )


@final
class _CallerScope:
    """What of a ``display_state`` reply belongs to one caller, and how to name it.

    The reply spans every connection, each scene and frame keyed by its composed
    id. This class is the only place that decides ownership: a caller reads the
    scenes and frames that compose to its own connection, under their local ids.
    Another connection's entries and entries with no identifiable owner are
    dropped, so neither can fail the read.
    """

    _scope: Scope
    _rooms: RoomAccess | None
    __slots__ = ("_rooms", "_scope")

    def __new__(cls, scope: Scope, rooms: RoomAccess | None = None) -> Self:
        self = super().__new__(cls)
        self._scope = scope
        self._rooms = rooms
        return self

    @classmethod
    def of(cls, info: ValidationInfo) -> Self:
        """Return the caller named by the validation context's scope.

        Raises:
            ProgrammerError: The context carries no scope. pydantic would wrap a
                ``ValueError`` into a malformed-reply fault; a missing context is
                the caller's bug and must fail loudly.
        """
        context = (
            cast("dict[str, object]", info.context)
            if isinstance(info.context, dict)
            else {}
        )
        scope = context.get("scope")
        if scope is None:
            msg = "display_state validation context must carry the caller's scope"
            raise ProgrammerError(msg)
        return cls(
            cast("Scope", scope), cast("RoomAccess | None", context.get("rooms"))
        )

    def _visible(self, composed: ConnectionScopedId, *, frame: bool = False) -> bool:
        if composed.connection_id != self._scope.connection_id:
            return False
        if self._rooms is None:
            return True
        key = ConnectionScopedId.compose(composed.connection_id, composed.local_id)
        return (
            self._rooms.contains(self._scope, key)
            if frame
            else self._rooms.readable(self._scope, key)
        )

    def scenes(self, raw: dict[object, object]) -> _Narrowed:
        """Return the caller's scenes and the count of ownerless keys.

        The scenes are keyed by local id, each as a ``values`` mapping.

        Filtering to one connection before stripping the composed prefix is what
        keeps two connections that chose the same local scene name (``"chart"``)
        from overwriting each other; within one connection a duplicate local id
        is impossible, because ``ConnectionScopedId`` composes
        ``connection_id + SEPARATOR + local_id`` and partitions on the first
        separator.
        """
        kept: dict[str, dict[str, object]] = {}
        ownerless = 0
        for key, values in raw.items():
            composed = self._composed(key)
            if composed is None:
                ownerless += 1
            elif self._visible(composed):
                kept[composed.local_id] = {"values": values}
        return _Narrowed(kept, ownerless)

    def frames(self, raw: Sequence[object]) -> _Narrowed:
        """Return the caller's frames in reply order, and what was not its own.

        Counts the ownerless frames, and the active tabs of kept frames that name
        a scene the caller does not own; ``localized`` hides those tabs.
        """
        kept: list[object] = []
        ownerless = hidden_tabs = 0
        for frame in raw:
            composed = self._composed(self._frame_id(frame))
            if composed is None:
                ownerless += 1
            elif self._visible(composed, frame=True):
                kept.append(frame)
                hidden_tabs += self._hides_tab(frame)
        return _Narrowed(kept, ownerless, hidden_tabs)

    def localized(self, frame: FramePresentation) -> FramePresentation:
        """Return ``frame`` with its own id and active tab localized to the caller."""
        # The frame is the caller's own, so its id always localizes; a composed
        # local id is never blank (DES-086), so `or` only guards the type.
        tab = frame.active_tab
        return frame.model_copy(
            update={
                "frame_id": self._local_id(frame.frame_id, frame=True)
                or frame.frame_id,
                "active_tab": self._local_id(tab) if tab is not None else None,
            }
        )

    def _local_id(self, store_key: str, *, frame: bool = False) -> str | None:
        """Return ``store_key``'s local id when the caller owns it, else ``None``."""
        composed = self._composed(store_key)
        if composed is None or not self._visible(composed, frame=frame):
            return None
        return composed.local_id

    def _hides_tab(self, frame: object) -> bool:
        """Return whether ``frame`` names an active tab the caller does not own."""
        tab = self._field(frame, "active_tab")
        return isinstance(tab, str) and self._local_id(tab) is None

    @classmethod
    def _frame_id(cls, frame: object) -> object:
        """Return a frame mapping's raw ``frame_id``; ``None`` for any other value."""
        return cls._field(frame, "frame_id")

    @staticmethod
    def _field(frame: object, name: str) -> object:
        """Return a frame mapping's raw ``name`` field; ``None`` for any other value."""
        if not isinstance(frame, dict):
            return None
        return cast("dict[str, object]", frame).get(name)

    @staticmethod
    def _composed(store_key: object) -> ConnectionScopedId | None:
        """Return ``store_key`` parsed as a composed id; ``None`` when it is not one."""
        if not isinstance(store_key, str):
            return None
        try:
            return ConnectionScopedId.from_composed(store_key)
        except ValueError:
            return None


@final
class _ReplyFault:
    """Whose fault a failed validation of a ``display_state`` reply is.

    Entries the caller does not own were dropped before validation, so an error
    inside a section's entry is the caller's own. An error on the section itself
    (missing, ``None``, or the wrong container) is the Display's.
    """

    _locations: tuple[tuple[int | str, ...], ...]
    _first: ErrorDetails
    __slots__ = ("_first", "_locations")

    def __new__(cls, exc: ValidationError) -> Self:
        self = super().__new__(cls)
        errors = exc.errors()
        self._first = errors[0]
        self._locations = tuple(error["loc"] for error in errors)
        return self

    def log(self) -> None:
        """Log the first error's type and location depth, never a location."""
        logger.warning(
            "malformed display_state reply: first error %s, %d errors, loc depth %d",
            self._first["type"],
            len(self._locations),
            len(self._first["loc"]),
        )

    def reason(self) -> str:
        """Return the fault naming only the section(s), never an id or a value."""
        display = self._sections(lambda loc: len(loc) <= 1)
        own = self._sections(lambda loc: len(loc) > 1)
        if display:
            reason = f"the Display sent a malformed {display}"
            return f"malformed display_state reply: {reason}{'; ' + own if own else ''}"
        return f"malformed display_state reply: {own}"

    def _sections(self, wanted: Callable[[tuple[int | str, ...]], bool]) -> str:
        """Return the distinct sections of the wanted errors, ``and``-joined."""
        names = dict.fromkeys(
            str(loc[0]) if loc else "reply" for loc in self._locations if wanted(loc)
        )
        return " and ".join(names)


class _RawDisplayState(BaseModel):
    """The wire envelope of a ``display_state`` reply, narrowed to one caller.

    Validating with ``context={"scope": scope}`` hands each field to
    :class:`_CallerScope` *before* its values are checked, so only entries the
    caller owns are validated: no entry it does not own can fail the read; only a
    malformed section (the Display's fault) or the caller's own entry can.
    """

    model_config = ConfigDict(frozen=True)

    scenes: dict[str, WidgetSnapshot]
    frames: list[FramePresentation]

    @field_validator("scenes", mode="before")
    @classmethod
    def _owned_scenes(cls, raw: object, info: ValidationInfo) -> object:
        """Return only the caller's scenes, as widget mappings keyed by local id."""
        caller = _CallerScope.of(info)  # before any guard: a missing scope is a bug
        if not isinstance(raw, dict):
            return raw  # the field's own type check reports it
        narrowed = caller.scenes(cast("dict[object, object]", raw))
        narrowed.warn("scenes")
        return narrowed.kept

    @field_validator("frames", mode="before")
    @classmethod
    def _owned_frames(cls, raw: object, info: ValidationInfo) -> object:
        """Return only the caller's frames."""
        caller = _CallerScope.of(info)  # before any guard: a missing scope is a bug
        if not isinstance(raw, list | tuple):
            return raw  # the field's own type check reports it
        narrowed = caller.frames(cast("Sequence[object]", raw))
        narrowed.warn("frames")
        return narrowed.kept

    def localized_frames(self, caller: _CallerScope) -> list[FramePresentation]:
        """Return the validated frames, the caller's own ids and tabs localized."""
        return [caller.localized(frame) for frame in self.frames]


@final
class DisplayStateProxy:
    """Proxy the Display's own widget/frame state, scoped to the caller's own scenes."""

    _port: DisplayPort
    _rooms: RoomAccess | None
    __slots__ = ("_port", "_rooms")

    def __new__(cls, port: DisplayPort, rooms: RoomAccess | None = None) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._port = port
        return self

    def snapshot(self, scope: Scope) -> DisplayStateSnapshot | OpError:
        """Return ``scope``'s own widget/frame state, scene ids normalized."""
        ticket = self._rooms.begin(scope) if self._rooms else None
        if isinstance(ticket, OpError):
            return ticket
        payload = self._port.query("display_state", {}).resolve()
        if ticket:
            return ticket.commit(
                ticket.request_id, lambda: self._decode(scope, payload)
            )
        return self._decode(scope, payload)

    def _decode(self, scope: Scope, payload: object) -> DisplayStateSnapshot | OpError:
        if isinstance(payload, OpError):
            return payload
        try:
            raw = _RawDisplayState.model_validate(
                payload, context={"scope": scope, "rooms": self._rooms}
            )
        except ValidationError as exc:
            return self._malformed(exc)
        return DisplayStateSnapshot(
            scenes=raw.scenes,
            frames=raw.localized_frames(_CallerScope(scope, self._rooms)),
        )

    @staticmethod
    def _malformed(exc: ValidationError) -> OpError:
        """Return a fault naming the section(s) only, never a scene, widget or id.

        Only the caller's own entries are validated, so a fault inside one is its
        own; a fault on a section itself is the Display's, and says so.
        """
        fault = _ReplyFault(exc)
        fault.log()
        return OpError(code="fault", reason=fault.reason())
