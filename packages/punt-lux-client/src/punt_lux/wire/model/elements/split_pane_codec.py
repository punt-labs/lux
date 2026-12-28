"""The registry's group codec, split panes included.

A split pane crosses the wire as a ``kind="group"`` dict with a ``split_ratio``
(DES-111). The base ``JsonGroupDecoder`` validates that split but cannot build
it: the split pane module imports the group module, which imports the group
codec. ``JsonSplitPaneGroupDecoder`` sits above both and builds the
``SplitPaneElement``. ``JsonSplitPaneGroupEncoder`` encodes through the
element's own ``to_dict``, which a split pane extends with its ratio. The
element registry registers both for ``kind="group"``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.elements.group_codec import JsonGroupDecoder
from punt_lux.wire.model.elements.split_pane import SplitPaneElement

if TYPE_CHECKING:
    from punt_lux.wire.model.element_abc import Element
    from punt_lux.wire.model.elements.group import GroupElement, Layout

__all__ = ["JsonSplitPaneGroupDecoder", "JsonSplitPaneGroupEncoder"]


class JsonSplitPaneGroupDecoder(JsonGroupDecoder):
    """Decode a group, rebuilding a validated split as a ``SplitPaneElement``."""

    def _build_split(
        self,
        group_id: str,
        children: tuple[Element, ...],
        ratio: float,
        layout: Layout,
    ) -> GroupElement:
        """Build the split pane the base decoder validated."""
        first, second = children
        return SplitPaneElement(
            id=group_id, top=first, bottom=second, default_ratio=ratio, layout=layout
        )


class JsonSplitPaneGroupEncoder:
    """Encode a group through its own ``to_dict``, so a split keeps its ratio."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: GroupElement) -> dict[str, object]:
        """Serialize a group or split pane to its JSON wire dict."""
        return elem.to_dict()
