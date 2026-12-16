"""``WireHandlerList`` — decode an element's wire ``handlers`` list onto it.

Every interactive kind accepts the same wire shape: a list of
``{"event": ..., "factory": ..., "wrap": [...]}`` entries, each naming one of
the kind's events. This class owns that decoding — the list and entry shape
checks, the event-name lookup, and installing each decoded handler — so a codec
declares only its kind, its event vocabulary and its ``HandlerDecoder``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.wire.model.patch_value_error import PatchValueError

if TYPE_CHECKING:
    from punt_lux.wire.model.event_handler_host import EventHandlerHost
    from punt_lux.wire.model.event_protocol import Event
    from punt_lux.wire.model.handler_decoder import HandlerDecoder

__all__ = ["WireHandlerList"]


@final
class WireHandlerList[E: Event]:
    """The ``handlers`` wire field of one element kind."""

    _kind: str
    _event_types: Mapping[str, type[E]]
    _decoder: HandlerDecoder[E]
    __slots__ = ("_decoder", "_event_types", "_kind")

    def __new__(
        cls,
        *,
        kind: str,
        event_types: Mapping[str, type[E]],
        decoder: HandlerDecoder[E],
    ) -> Self:
        self = super().__new__(cls)
        self._kind = kind
        self._event_types = event_types
        self._decoder = decoder
        return self

    def install(self, elem: EventHandlerHost, raw: Mapping[str, object]) -> None:
        """Install every handler ``raw['handlers']`` declares; absent means none.

        Raises:
            TypeError: ``handlers`` is not a list, or an entry is not a mapping.
            ValueError: an entry names no event, or one this kind does not fire.
        """
        for index, spec in enumerate(self._entries(raw.get("handlers"))):
            elem.add_handler(
                self._event_type(spec, index), self._decoder.decode_spec(spec)
            )

    def _entries(self, raw: object) -> list[Mapping[str, object]]:
        """Return the entries of the wire list, each checked to be a mapping."""
        if raw is None:
            return []
        if not isinstance(raw, list):
            msg = f"{self._kind} 'handlers' must be a list, got {type(raw).__name__}"
            raise PatchValueError(msg)
        entries: list[Mapping[str, object]] = []
        for index, spec in enumerate(cast("list[object]", raw)):
            if not isinstance(spec, dict):
                msg = (
                    f"{self._kind} 'handlers[{index}]' must be a mapping, "
                    f"got {type(spec).__name__}"
                )
                raise PatchValueError(msg)
            entries.append(cast("Mapping[str, object]", spec))
        return entries

    def _event_type(self, spec: Mapping[str, object], index: int) -> type[E]:
        """Map an entry's ``event`` string to its typed event class."""
        name = spec.get("event")
        if not isinstance(name, str) or not name:
            msg = (
                f"{self._kind} 'handlers[{index}]' requires an 'event' string, "
                f"got {name!r}"
            )
            raise PatchValueError(msg)
        event_type = self._event_types.get(name)
        if event_type is None:
            msg = (
                f"{self._kind} 'handlers[{index}].event' = {name!r} is not "
                f"recognised (expected one of {sorted(self._event_types)})"
            )
            raise PatchValueError(msg)
        return event_type
