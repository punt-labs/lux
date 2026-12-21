"""What a fenced table needs from the markdown host that paints it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from imgui_bundle import rich_md

    from punt_lux.wire.model.elements.markdown_features import FencedKind

__all__ = ["TableSupport"]


class TableSupport(Protocol):
    """The host's part in drawing a fenced table."""

    def broken(self, kind: FencedKind, block_id: str) -> None:
        """Record that the ``kind`` block ``block_id`` could not be parsed."""
        ...

    def guarding(self) -> AbstractContextManager[None]:
        """Return a guard that keeps a fault in drawing out of rich_md."""
        ...

    def bold_face(self) -> rich_md.SizedFont:
        """Return the face rich_md draws bold text in."""
        ...
