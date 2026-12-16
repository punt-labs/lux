"""SetterPriority -- which keys of a patch a kind's setters must run first.

A kind whose setters depend on one another names the keys that must run first; every
other key follows in the caller's order. The rule lives here, with the check that a
kind names only keys it has a setter for, so ``Element`` carries the tuple as data and
neither the ordering nor its validation as behavior.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

__all__ = ["SetterPriority"]


@final
class SetterPriority:
    """The keys a kind's patch setters run first, in this order."""

    _keys: tuple[str, ...]
    __slots__ = ("_keys",)

    def __new__(cls, keys: tuple[str, ...]) -> Self:
        duplicated = sorted({k for k in keys if keys.count(k) > 1})
        if duplicated:
            msg = f"a setter priority names {duplicated} more than once"
            raise ValueError(msg)
        self = super().__new__(cls)
        self._keys = keys
        return self

    @property
    def keys(self) -> tuple[str, ...]:
        """The keys that run first, in the order they run."""
        return self._keys

    def require_setters(self, kind: type) -> None:
        """Refuse a kind that names a key it has no ``_set_<key>`` for.

        ``arrange`` skips a priority key the patch lacks, so a misspelt one would be
        ignored for ever and the ordering it was written to guarantee would silently
        be lost.
        """
        unset = [
            k for k in self._keys if not callable(getattr(kind, f"_set_{k}", None))
        ]
        if unset:
            msg = f"{kind.__name__}._SETTER_PRIORITY names {unset} with no _set_<key>"
            raise TypeError(msg)

    def arrange(self, patch: Mapping[str, object]) -> dict[str, object]:
        """Return the patch's own items, the priority keys first.

        A reorder only: the keys and values are the patch's, so a kind cannot change
        what the judge approved. The judge saw ``patch`` itself, before this.
        """
        first = {k: patch[k] for k in self._keys if k in patch}
        return first | {k: v for k, v in patch.items() if k not in first}

    @staticmethod
    def find_setter(element: object, key: str) -> Callable[[object], None] | None:
        """Return ``element``'s callable ``_set_<key>``, or ``None`` if it has none.

        ``None`` is the answer, not a failure: the one rule for whether a patch key
        names a field the element lets a patch change (an unknown field, or one it
        does not, such as ``id``, has no callable setter).
        """
        setter = getattr(element, f"_set_{key}", None)
        if not callable(setter):
            return None
        return cast("Callable[[object], None]", setter)

    def bind(
        self, element: object, patch: Mapping[str, object]
    ) -> tuple[tuple[Callable[[object], None], object], ...]:
        """Return each ``(setter, value)`` of ``patch`` in running order.

        A key with no setter on ``element`` (see ``find_setter``) is refused with a
        ``ValueError`` naming it, before any setter runs.
        """
        bound: list[tuple[Callable[[object], None], object]] = []
        for key, value in self.arrange(patch).items():
            setter = self.find_setter(element, key)
            if setter is None:
                msg = f"{type(element).__name__} has no patchable field {key!r}"
                raise ValueError(msg)
            bound.append((setter, value))
        return tuple(bound)
