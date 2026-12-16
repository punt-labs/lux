"""FixedWireDepth — an element whose wire form never nests past a known depth."""

from __future__ import annotations

from typing import ClassVar, Protocol, runtime_checkable

__all__ = ["FixedWireDepth"]


@runtime_checkable
class FixedWireDepth(Protocol):
    """An element whose JSON nesting is fixed by its shape, not by its content.

    A log's wire form is an object holding a list of flat objects: three brackets
    deep however many lines it holds. The Hub's nesting cap takes the declared
    depth instead of serializing and walking every line on every write.
    """

    FIXED_WIRE_DEPTH: ClassVar[int]


class BoundedWireList(list[dict[str, str]]):
    """A JSON list of flat objects whose nesting is known without walking it.

    ``levels`` counts the brackets the list and its entries open together (the
    list, then each flat object). A container's nesting check reads it instead of
    visiting every entry, so a long log nested in any container costs the same to
    check as a short one.
    """

    levels: ClassVar[int] = 2
