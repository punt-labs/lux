"""BoundedWireList and FrozenWireEntry — the shared, read-only wire view."""

from __future__ import annotations

import copy
from collections.abc import Callable

import pytest

from punt_lux.wire.model.read_only_wire import BoundedWireList, FrozenWireEntry


def _wire() -> BoundedWireList:
    return BoundedWireList([FrozenWireEntry({"text": "a", "level": "info"})])


_LIST_CHANGES: list[Callable[[BoundedWireList], object]] = [
    lambda w: w.append(FrozenWireEntry()),
    lambda w: w.extend([]),
    lambda w: w.insert(0, FrozenWireEntry()),
    lambda w: w.pop(),
    lambda w: w.clear(),
    lambda w: w.__setitem__(0, FrozenWireEntry()),
    lambda w: w.__delitem__(0),
    lambda w: w.__iadd__([]),
]


def test_the_list_refuses_every_change() -> None:
    for change in _LIST_CHANGES:
        with pytest.raises(TypeError):
            change(_wire())


def test_an_entry_refuses_every_change() -> None:
    entry = _wire()[0]
    changes: list[Callable[[], object]] = [
        lambda: entry.__setitem__("text", "x"),
        lambda: entry.update(text="x"),
        lambda: entry.pop("text"),
        entry.clear,
    ]
    for change in changes:
        with pytest.raises(TypeError):
            change()


def test_the_view_copies_as_itself() -> None:
    wire = _wire()
    assert copy.deepcopy(wire) is wire
    assert copy.copy(wire) == wire


def test_calling_init_again_does_not_empty_the_list() -> None:
    wire = _wire()
    BoundedWireList.__init__(wire, [])
    assert len(wire) == 1


def test_calling_init_again_does_not_empty_an_entry() -> None:
    entry = _wire()[0]
    FrozenWireEntry.__init__(entry)
    assert dict(entry) == {"text": "a", "level": "info"}
