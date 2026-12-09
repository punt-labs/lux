"""RemoteHandlerTable — which interactive buckets a scene's elements hold on the Hub.

The scene's ``remote_handlers`` wire field: ``{element_id: {event_kind: count}}``.
The Hub builds it from its authoritative elements; the Display checks it against
the tree it decoded and installs one :class:`HubHandlerStandIn` per counted
handler, so ``wrap_handlers_for_remote`` sends exactly the interactions the
Hub will handle (DES-111). Handlers never cross the wire.

Decoding refuses, by name, anything a Hub could use to make the Display hold a
bucket the element cannot fire: a table that is not a mapping, an element id
the scene does not contain or that more than one element carries, an event
kind the element does not fire, a count that is not a whole number from 1 to
:data:`MAX_HANDLERS_PER_BUCKET`, and counts that together pass
:data:`MAX_SCENE_HANDLERS`, so a small frame cannot make the Display allocate
millions of stand-in slots.
"""

from __future__ import annotations

import logging
from collections import Counter
from typing import TYPE_CHECKING, Final, Self, cast, final

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from punt_lux.wire.model.element_abc import Element

__all__ = ["MAX_HANDLERS_PER_BUCKET", "MAX_SCENE_HANDLERS", "RemoteHandlerTable"]

logger = logging.getLogger(__name__)

# A bucket rarely holds more than a few handlers; a count far above this is a
# malformed or hostile table, not a real scene.
MAX_HANDLERS_PER_BUCKET: Final = 256
# All the handlers one scene declares. A table of ten thousand one-handler
# buttons is a large real scene; this leaves six times that.
MAX_SCENE_HANDLERS: Final = 65_536


@final
class RemoteHandlerTable:
    """The per-element, per-event-kind handler counts of one scene."""

    __slots__ = ("_entries",)

    _entries: dict[str, dict[str, int]]

    def __new__(cls, entries: Mapping[str, Mapping[str, int]]) -> Self:
        self = super().__new__(cls)
        self._entries = {eid: dict(kinds) for eid, kinds in entries.items() if kinds}
        return self

    @classmethod
    def of(cls, roots: Sequence[Element]) -> Self:
        """Read the counts off the Hub's authoritative element tree.

        The counts are clamped to what :meth:`from_wire` accepts, so a scene
        the Hub took from an agent never makes the Display refuse it. A click
        sends one invocation per bucket whatever its count (DES-111), so a
        clamped count changes only what inspection reports, never what runs.
        """
        entries: dict[str, dict[str, int]] = {}
        for element in cls._walk(roots):
            counts = element.remote_handler_counts()
            if counts:
                entries[element.id] = {
                    kind: min(count, MAX_HANDLERS_PER_BUCKET)
                    for kind, count in counts.items()
                }
        return cls(cls._within_scene_cap(entries))

    @staticmethod
    def _within_scene_cap(
        entries: dict[str, dict[str, int]],
    ) -> dict[str, dict[str, int]]:
        """Count each bucket once when the scene's total passes the cap."""
        total = sum(sum(kinds.values()) for kinds in entries.values())
        if total <= MAX_SCENE_HANDLERS:
            return entries
        logger.warning(
            "scene declares %d handlers, over %d; sending one per bucket",
            total,
            MAX_SCENE_HANDLERS,
        )
        return {eid: dict.fromkeys(kinds, 1) for eid, kinds in entries.items()}

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Validate the wire table's shape; absent means no element has handlers."""
        if raw is None:
            return cls({})
        if not isinstance(raw, dict):
            msg = f"scene remote_handlers must be a mapping, got {type(raw).__name__}"
            raise ValueError(msg)
        entries: dict[str, dict[str, int]] = {}
        for element_id, kinds in cast("dict[object, object]", raw).items():
            if not isinstance(element_id, str) or not element_id:
                msg = (
                    "scene remote_handlers key must be an element id, "
                    f"got {element_id!r}"
                )
                raise ValueError(msg)
            entries[element_id] = cls._parse_kinds(element_id, kinds)
        cls._refuse_over_cap(entries)
        return cls(entries)

    @staticmethod
    def _refuse_over_cap(entries: Mapping[str, Mapping[str, int]]) -> None:
        """Refuse a table whose counts together pass the scene handler cap."""
        total = sum(sum(kinds.values()) for kinds in entries.values())
        if total > MAX_SCENE_HANDLERS:
            msg = (
                f"scene remote_handlers declares {total} handlers, over the "
                f"{MAX_SCENE_HANDLERS} a scene may hold"
            )
            raise ValueError(msg)

    def wire(self) -> dict[str, dict[str, int]]:
        """Return the table as its JSON wire value."""
        return {eid: dict(kinds) for eid, kinds in self._entries.items()}

    def install(self, roots: Sequence[Element]) -> None:
        """Replace every decoded element's handlers with the Hub's declared buckets.

        Every element loses whatever its decoder installed; an element the table
        names gets stand-ins for its declared buckets. An id the tree does not
        contain is refused before any element changes.
        """
        self._refuse_bad_ids(Counter(e.id for e in self._walk(roots) if e.id))
        for element in self._walk(roots):
            element.stand_in_for_hub_handlers(self._entries.get(element.id, {}))

    def _refuse_bad_ids(self, ids: Counter[str]) -> None:
        """Refuse table ids the tree lacks or that more than one element carries."""
        unknown = sorted(set(self._entries) - set(ids))
        if unknown:
            msg = f"scene remote_handlers names elements not in the scene: {unknown}"
            raise ValueError(msg)
        shared = sorted(eid for eid in self._entries if ids[eid] > 1)
        if shared:
            msg = f"scene remote_handlers names ids more than one element has: {shared}"
            raise ValueError(msg)

    @staticmethod
    def _parse_kinds(element_id: str, raw: object) -> dict[str, int]:
        """Validate one element's ``{event_kind: count}`` entry."""
        if not isinstance(raw, dict):
            msg = (
                f"scene remote_handlers[{element_id!r}] must be a mapping, "
                f"got {type(raw).__name__}"
            )
            raise ValueError(msg)
        kinds: dict[str, int] = {}
        for kind, count in cast("dict[object, object]", raw).items():
            if not isinstance(kind, str):
                msg = f"scene remote_handlers[{element_id!r}] has a non-str event kind"
                raise ValueError(msg)
            # ``bool`` is an ``int`` subclass; ``true`` is not a count.
            if (
                isinstance(count, bool)
                or not isinstance(count, int)
                or not 1 <= count <= MAX_HANDLERS_PER_BUCKET
            ):
                msg = (
                    f"scene remote_handlers[{element_id!r}][{kind!r}] must be a "
                    f"count from 1 to {MAX_HANDLERS_PER_BUCKET}, got {count!r}"
                )
                raise ValueError(msg)
            kinds[kind] = count
        return kinds

    @classmethod
    def _walk(cls, roots: Sequence[Element]) -> Iterator[Element]:
        """Yield every element of the tree, depth first."""
        for root in roots:
            yield root
            yield from cls._walk(root.child_elements())
