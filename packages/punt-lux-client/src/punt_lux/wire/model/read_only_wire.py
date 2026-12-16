"""BoundedWireList — the read-only JSON view of a long run of flat objects."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, ClassVar, NoReturn, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = ["BoundedWireList", "FrozenWireEntry"]

_NO_FIELDS: Mapping[str, str] = MappingProxyType({})


def _refuse(self: object, *args: object, **kwargs: object) -> NoReturn:
    """Refuse any change: the wire view is shared by every reader."""
    _ = args, kwargs
    msg = f"{type(self).__name__} is a read-only view of the element's wire form"
    raise TypeError(msg)


class FrozenWireEntry(dict[str, str]):
    """One flat JSON object of a wire list, shared and not to be changed."""

    __slots__ = ()
    # ``object.__init__`` ignores its arguments, so a repeated ``__init__`` call
    # cannot refill the entry the way ``dict.__init__`` would.
    __setitem__ = _refuse
    __delitem__ = _refuse
    __ior__ = _refuse
    clear = _refuse
    pop = _refuse
    popitem = _refuse
    setdefault = _refuse
    update = _refuse

    def __new__(cls, items: Mapping[str, str] = _NO_FIELDS) -> Self:
        self = super().__new__(cls)
        super(FrozenWireEntry, self).__init__(items)
        return self

    def __reduce__(self) -> tuple[type[Self], tuple[dict[str, str]]]:
        return (type(self), (dict(self),))

    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        _ = memo
        return self


class BoundedWireList(list[FrozenWireEntry]):
    """A read-only JSON list of flat objects whose nesting is known without walking.

    ``levels`` counts the brackets the list and its entries open together (the
    list, then each flat object). A container's nesting check reads it instead of
    visiting every entry, so a long log nested in any container costs the same to
    check as a short one. The list and its entries refuse every change, because
    one instance is handed to every caller of the element's ``to_dict``.
    """

    levels: ClassVar[int] = 2
    __slots__ = ()
    __setitem__ = _refuse
    __delitem__ = _refuse
    __iadd__ = _refuse
    __imul__ = _refuse
    append = _refuse
    clear = _refuse
    extend = _refuse
    insert = _refuse
    pop = _refuse
    remove = _refuse
    reverse = _refuse
    sort = _refuse

    def __new__(cls, items: Iterable[FrozenWireEntry] = ()) -> Self:
        self = super().__new__(cls)
        super(BoundedWireList, self).__init__(items)
        return self

    def __reduce__(self) -> tuple[type[Self], tuple[list[FrozenWireEntry]]]:
        return (type(self), (list(self),))

    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        _ = memo
        return self


# ``object.__init__`` ignores its arguments, so a repeated ``__init__`` call on a
# shared view cannot refill it the way ``list.__init__`` / ``dict.__init__`` would.
# Set from outside the class bodies so type checkers keep the ``__new__`` signature.
for _view in (FrozenWireEntry, BoundedWireList):
    type.__setattr__(_view, "__init__", object.__init__)
