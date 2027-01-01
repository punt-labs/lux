"""Project readable element state without serializing handlers or private inputs."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.operations.query_inspection import InspectedElement
from punt_lux.wire.operations.room_frames import RoomScene

if TYPE_CHECKING:
    from collections.abc import Sequence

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
    "plot": "title x_label y_label series",
    "progress": "label fraction",
    "radio": "label items selected",
    "selectable": "label selected",
    "separator": "",
    "slider": "label value min max format integer",
    "spinner": "label radius color",
    "tab_bar": "tabs active_tab",
    "table": "columns row_count flags key_column column_align column_colors",
    "terminal": "height",
    "text": "content color wrap bold",
    "tree": "label flat nodes selected_node_ids selection_mode",
    "window": "title flags",
}


@final
class PublicScene:
    """Copy public values while the Hub holds its scene store lock."""

    @classmethod
    def read(cls, sid: SceneId, roots: Sequence[Root]) -> RoomScene:
        """Use the publisher's local scene name within the containing frame."""
        return RoomScene(
            scene_id=ConnectionScopedId.from_composed(str(sid)).local_id,
            elements=[cls._element(cast("Element", root)) for root in roots],
        )

    @classmethod
    def _element(cls, element: Element) -> InspectedElement:
        props: dict[str, object] = {}
        if element.kind in _PUBLIC:
            resolved = element.resolved_props()
            keys = [*_PUBLIC[element.kind].split(), "tooltip"]
            props = {key: resolved[key] for key in keys if key in resolved}
        if isinstance(element, TableElement):
            props["rows"] = [[cls._cell(v) for v in row] for row in element.rows]
        if isinstance(element, LogElement):
            props["lines"] = [line.to_dict() for line in element.lines]
        return InspectedElement(
            id=element.id,
            kind=element.kind,
            resolved_props=props,
            children=[
                cls._element(cast("Element", child))
                for child in element.child_elements()
            ],
        )

    @staticmethod
    def _cell(value: object) -> object:
        return value if isinstance(value, str | float | int) else None
