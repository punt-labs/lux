"""Project readable element state without serializing handlers or private inputs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.plot import PlotElement
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.elements.tree import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode
from punt_lux.wire.model.id_separator import ID_SEPARATOR
from punt_lux.wire.model.publication_id import is_publication
from punt_lux.wire.operations.query_inspection import InspectedElement
from punt_lux.wire.operations.room_frames import RoomScene

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.wire.model import Element
    from punt_lux.wire.model.element import Element as Root
    from punt_lux.wire.model.ids import SceneId


# Only reviewed properties travel to another client. In particular, a button's
# publish payload, a terminal session, image sources and text input stay private.
_PUBLIC = {
    "button": "label width height disabled small arrow",
    "checkbox": "label value",
    "collapsing_header": "label open",
    "color_picker": "label value alpha picker",
    "combo": "label items selected",
    "dialog": "title visible",
    "draw": "width height bg_color align",
    "group": "layout",
    "image": "alt width height format",
    "input_number": "label min max step format integer",
    "input_text": "label hint",
    "log": "line_count follow max_lines",
    "markdown": "content",
    "modal": "title open",
    "progress": "label fraction",
    "radio": "label items selected",
    "selectable": "label selected",
    "separator": "",
    "slider": "label value min max format integer",
    "spinner": "label radius color",
    "tab_bar": "tabs active_tab",
    "terminal": "height",
    "text": "content color wrap bold",
    "window": "title flags",
}


@dataclass(frozen=True, slots=True)
class _PublicElement:
    """A detached tree; expand immutable datasets only after releasing the lock."""

    _id: str
    _kind: str
    _properties: Callable[[], dict[str, object]]
    _children: tuple[_PublicElement, ...]

    def read(self) -> InspectedElement:
        return InspectedElement(
            id=self._id,
            kind=self._kind,
            resolved_props=self._properties(),
            children=[c.read() for c in self._children],
        )


@final
@dataclass(frozen=True, slots=True)
class PublicScene:
    """Copy public values while the Hub holds its scene store lock."""

    _name: str
    _roots: tuple[_PublicElement, ...]

    @classmethod
    def from_roots(cls, sid: SceneId, roots: Sequence[Root]) -> Self:
        """Use the publisher's local scene name within the containing frame."""
        return cls(
            cls.name(sid, roots),
            tuple(cls._element(cast("Element", root)) for root in roots),
        )

    @staticmethod
    def name(sid: SceneId, roots: Sequence[Root]) -> str:
        """Keep report receipt keys and terminal origins out of public scene IDs."""
        if is_publication(str(sid)):
            return "report"
        local = str(sid).rpartition(ID_SEPARATOR)[2]
        if local.startswith("terminal-"):
            for root in roots:
                if (
                    isinstance(root, TerminalElement)
                    and local == f"terminal-{root.session}"
                ):
                    return "Terminal"
        return local

    def read(self) -> RoomScene:
        """Expand the snapshot without touching live elements."""
        return RoomScene(
            scene_id=self._name, elements=[root.read() for root in self._roots]
        )

    @classmethod
    def _element(cls, element: Element) -> _PublicElement:
        return _PublicElement(
            element.id,
            element.kind,
            cls._properties(element),
            tuple(
                cls._element(cast("Element", child))
                for child in element.child_elements()
            ),
        )

    @classmethod
    def _properties(cls, element: Element) -> Callable[[], dict[str, object]]:
        if isinstance(element, TableElement):
            return cls._table(element)
        if isinstance(element, TreeElement):
            return cls._tree(element)
        if isinstance(element, PlotElement):
            series = element.series
            axes = {
                **element.view.to_dict(),
                "title": element.title,
                "x_label": element.x_label,
                "y_label": element.y_label,
                "tooltip": element.tooltip,
            }
            return lambda: {**axes, "series": [line.to_dict() for line in series]}
        props: dict[str, object] = {}
        if element.kind in _PUBLIC:
            resolved = element.resolved_props()
            keys = [*_PUBLIC[element.kind].split(), "tooltip"]
            props = {key: resolved[key] for key in keys if key in resolved}
        if isinstance(element, LogElement):
            lines = element.lines
            return lambda: {**props, "lines": [line.to_dict() for line in lines]}
        return lambda: props

    @classmethod
    def _table(cls, table: TableElement) -> Callable[[], dict[str, object]]:
        rows = table.rows
        selected = table.selected_row_ids
        styles = table.style.cell_styles
        props = {
            "columns": list(table.columns),
            "row_count": len(rows),
            "key_column": table.key_column,
            "column_align": list(table.style.column_align),
            "column_colors": list(table.style.column_colors),
            "flags": table.flags.to_wire(),
            "selection_mode": table.selection_mode,
            "anchor_row_id": table.anchor_row_id,
            "scroll_reserve_lines": table.scroll_reserve_lines,
            "tooltip": table.tooltip,
        }
        return lambda: {
            **props,
            "selected_row_ids": sorted(selected),
            "cell_styles": [style.to_wire() for style in styles],
            "rows": [[cls._cell(v) for v in row] for row in rows],
        }

    @staticmethod
    def _tree(tree: TreeElement) -> Callable[[], dict[str, object]]:
        nodes = tree.nodes
        selected = tree.selected_node_ids
        props = {
            "label": tree.label,
            "flat": tree.flat,
            "filter": tree.filter,
            "anchor_node_id": tree.anchor_node_id,
            "selection_mode": tree.selection_mode,
            "tooltip": tree.tooltip,
        }
        return lambda: {
            **props,
            "nodes": [TreeNode.resolved_dict(node) for node in nodes],
            "selected_node_ids": sorted(selected),
        }

    @staticmethod
    def _cell(value: object) -> object:
        return value if isinstance(value, str | float | int) else None
