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
