"""FieldMerge — how same-element field sets in one update batch combine."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, cast, final

from punt_lux.wire.model.write_errors import MalformedPatchError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.ids import ElementId

__all__ = ["FieldMerge"]


@final
class FieldMerge:
    """The rule for merging a later field set into the earlier ones.

    A field replaces its earlier value. An ``append_<field>`` list adds to the
    earlier ``append_<field>`` list, so two appends in one batch both land in
    order. Setting ``<field>`` itself discards every earlier ``append_<field>``,
    since the replacement overwrites what they would have extended; an append in
    the same or a later set then starts a fresh list after it.

    A merged batch must mean what its entries applied in turn mean. A field that
    bounds others (``max_lines`` trims ``lines``) trims what is there when it is
    applied, and a merged patch applies it first, so a bound set after the fields
    it trims, or after another bound, cannot be merged and is refused.
    """

    APPEND_PREFIX: ClassVar[str] = "append_"
    # A bound, and the fields whose earlier presence makes merging it unfaithful.
    TRIMS: ClassVar[Mapping[str, tuple[str, ...]]] = {
        "max_lines": ("max_lines", "lines", "append_lines"),
    }
    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def merge(
        self,
        element_id: ElementId,
        target: dict[str, object],
        later: Mapping[str, object],
    ) -> None:
        """Merge ``later`` into ``target`` in place.

        Raises:
            MalformedPatchError: an ``append_*`` value is not a list, or a bound
                follows the fields it trims.
        """
        self._require_appends_are_lists(element_id, later)
        self._require_bounds_first(element_id, target, later)
        self._replace(target, later)
        self._append(target, later)

    def _require_appends_are_lists(
        self, element_id: ElementId, later: Mapping[str, object]
    ) -> None:
        for key, value in later.items():
            if self._is_bad_append(key, value):
                raise MalformedPatchError.of(
                    element_id, f"{key!r} must be a list, not {value!r}"
                )

    def _require_bounds_first(
        self,
        element_id: ElementId,
        target: Mapping[str, object],
        later: Mapping[str, object],
    ) -> None:
        for bound in self.TRIMS.keys() & later.keys():
            seen = self._first_present(self.TRIMS[bound], target)
            if seen is not None:
                raise MalformedPatchError.of(
                    element_id,
                    f"{bound!r} cannot follow {seen!r} in one update batch: "
                    f"send it in an update of its own",
                )

    @staticmethod
    def _first_present(
        keys: tuple[str, ...], target: Mapping[str, object]
    ) -> str | None:
        """Return the first of ``keys`` already merged, or ``None``."""
        return next((key for key in keys if key in target), None)

    def _replace(self, target: dict[str, object], later: Mapping[str, object]) -> None:
        """Set each plain field, discarding the appends it makes obsolete."""
        for key, value in later.items():
            if not self._is_append(key):
                target.pop(self.APPEND_PREFIX + key, None)
                target[key] = value

    def _append(self, target: dict[str, object], later: Mapping[str, object]) -> None:
        """Add each ``append_*`` list to the one already merged, in place."""
        for key, value in later.items():
            if self._is_append(key):
                merged = cast("list[object]", target.setdefault(key, []))
                merged.extend(cast("list[object]", value))

    def _is_bad_append(self, key: str, value: object) -> bool:
        return self._is_append(key) and not isinstance(value, list)

    def _is_append(self, key: str) -> bool:
        return key.startswith(self.APPEND_PREFIX)
