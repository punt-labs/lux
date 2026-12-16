"""FieldMerge — how same-element field sets in one update batch combine."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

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
    """

    APPEND_PREFIX: ClassVar[str] = "append_"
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
            MalformedPatchError: two ``append_*`` values meet and one is not a list.
        """
        self._replace(target, later)
        self._append(element_id, target, later)

    def _replace(self, target: dict[str, object], later: Mapping[str, object]) -> None:
        """Set each plain field, discarding the appends it makes obsolete."""
        for key, value in later.items():
            if not self._is_append(key):
                target.pop(self.APPEND_PREFIX + key, None)
                target[key] = value

    def _append(
        self,
        element_id: ElementId,
        target: dict[str, object],
        later: Mapping[str, object],
    ) -> None:
        """Add each ``append_*`` list after the one already merged."""
        for key, value in later.items():
            if self._is_append(key):
                target[key] = self._appended(element_id, key, target, value)

    def _is_append(self, key: str) -> bool:
        return key.startswith(self.APPEND_PREFIX)

    def _appended(
        self,
        element_id: ElementId,
        key: str,
        target: Mapping[str, object],
        value: object,
    ) -> object:
        """Return ``key``'s merged value: ``value`` after any earlier appends."""
        if key not in target:
            return value
        return self._concatenated(element_id, key, target[key], value)

    @staticmethod
    def _concatenated(
        element_id: ElementId, key: str, earlier: object, value: object
    ) -> list[object]:
        """Return ``earlier`` then ``value``; both must be lists."""
        if isinstance(earlier, list) and isinstance(value, list):
            return [*earlier, *value]
        raise MalformedPatchError.of(
            element_id, f"{key!r} must be a list in every patch entry that sets it"
        )
