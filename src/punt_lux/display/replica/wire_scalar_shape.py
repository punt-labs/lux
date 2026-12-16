"""WireScalarShape — which stored widget values cross the wire to a reader."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar, cast, final

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

__all__ = ["WireScalarShape"]

logger = logging.getLogger(__name__)

type WireScalar = str | float | bool | tuple[str, ...] | tuple[float, ...]


@final
class WireScalarShape:
    """The shape a stored widget value must have to appear in a state snapshot.

    Mirrors the Hub's ``WireScalar``: a string, number or flag, a tuple of
    strings, a tuple of numbers (a color picker's RGBA), or the row-selection
    ``frozenset`` of strings, which narrows to a sorted tuple. ``None``, a
    mapping and a nested sequence are not wire scalars: the Hub rejects the
    whole reply that carries one.
    """

    _ATOMS: ClassVar[tuple[type, ...]] = (str, bool, int, float)

    __slots__ = ()

    @classmethod
    def accepts(cls, value: object) -> bool:
        """Return whether ``value`` is a wire scalar or narrows to one."""
        if isinstance(value, cls._ATOMS):
            return True
        if isinstance(value, frozenset):
            return cls._all_strings(cast("frozenset[object]", value))
        if isinstance(value, tuple | list):
            items: tuple[object, ...] = tuple(cast("list[object]", value))
            return cls._all_strings(items) or cls._all_numbers(items)
        return False

    @classmethod
    def accepted(
        cls, slots: Iterable[tuple[str, object]], suffix_of: Callable[[str], str]
    ) -> dict[str, WireScalar]:
        """Return the slots whose value is a wire scalar, narrowed.

        Each dropped slot is logged at WARNING under ``suffix_of(key)``, the kind
        of slot, which is what names the writer of the malformed value.
        """
        kept: dict[str, WireScalar] = {}
        for key, value in slots:
            if cls.accepts(value):
                kept[key] = cls.narrowed(value)
            else:
                logger.warning("dropped a non-wire widget slot: %s", suffix_of(key))
        return kept

    @classmethod
    def narrowed(cls, value: object) -> WireScalar:
        """Return ``value`` in its wire shape; the caller checked :meth:`accepts`."""
        if isinstance(value, frozenset):
            return tuple(sorted(cast("frozenset[str]", value)))
        return cast("WireScalar", value)

    @staticmethod
    def _all_strings(items: frozenset[object] | tuple[object, ...]) -> bool:
        return all(isinstance(item, str) for item in items)

    @staticmethod
    def _all_numbers(items: tuple[object, ...]) -> bool:
        return all(
            isinstance(item, int | float) and not isinstance(item, bool)
            for item in items
        )
