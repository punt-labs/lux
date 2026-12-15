"""JsonGroupDecoder + JsonGroupEncoder — wire codec for the ABC GroupElement.

A ``group`` renders only a ``rows`` or ``columns`` stack. The decoder
validates the layout at the boundary (PY-EH-1) and rejects the removed
``paged`` layout and its ``pages`` / ``page_source`` wire fields with a
named error. Child recursion is injected (the tier's ``element_from_dict``)
so a nested group decodes exactly as the top-level factory would.

A ``SplitPaneElement`` (a rows group of a top and a bottom pane split by a
draggable divider) encodes as a ``group`` with a ``split_ratio`` field, the
initial top-height fraction, so the split survives the Hub→Display JSON wire
(DES-111). The decoder rebuilds the split only for a ``rows`` group of exactly
two children and a ratio strictly between 0 and 1, and refuses anything else.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, Self, cast

from punt_lux.wire.model.elements.container_dispatch import dispatch
from punt_lux.wire.model.elements.element_wire import ElementWireContext

if TYPE_CHECKING:
    from punt_lux.wire.model.element_abc import Element
    from punt_lux.wire.model.elements.group import GroupElement, Layout

__all__ = ["JsonGroupDecoder", "JsonGroupEncoder"]

# Injected child decoder: the tier's ``element_from_dict`` bound method.
# It takes a wire dict and returns the decoded element. ``Any`` return
# matches the factory's heterogeneous element union.
type DecodeElement = Callable[[dict[str, Any]], object]

# The two layouts a group renders. The removed ``paged`` layout is rejected.
_STACK_LAYOUTS = frozenset({"rows", "columns"})

# A columns group is one equal-width table column per child, and ImGui aborts a
# table of 512 or more columns. 32 sits far below that and far above any layout
# that stays readable: each column gets 1/32 of the window width.
_MAX_COLUMNS = 32


class JsonGroupDecoder:
    """Decode a wire dict to a fully-constructed ABC ``GroupElement``.

    Constructed with the tier's child decoder and the concrete element
    class. ``decode`` validates the layout and rejects the removed ``paged``
    layout at the boundary (PY-EH-1).
    """

    _decode_element: DecodeElement
    _cls: type[GroupElement]

    def __new__(
        cls,
        *,
        decode_element: DecodeElement,
        element_cls: type[GroupElement],
    ) -> Self:
        self = super().__new__(cls)
        self._decode_element = decode_element
        self._cls = element_cls
        return self

    def decode(self, raw: Mapping[str, object]) -> GroupElement:
        """Construct a GroupElement, recursing children through the tier decoder.

        Validates the layout at the boundary and rejects the removed ``paged``
        layout and its ``pages`` / ``page_source`` wire fields with a named
        error (PY-EH-1), before any child is decoded.
        """
        ctx = ElementWireContext.for_kind("group")
        group_id = ctx.require_id(raw)
        layout = ctx.optional_str(raw, "layout", default="rows")
        self._reject_removed_paged(group_id, layout, raw)
        children = ctx.decode_children(
            group_id, self._as_list(raw.get("children")), self._decode
        )
        self._reject_too_many_columns(group_id, layout, len(children))
        split_ratio = ctx.optional_nullable_number(raw, "split_ratio")
        tooltip = ctx.optional_nullable_str(raw, "tooltip")
        if split_ratio is not None:
            if tooltip is not None:
                msg = f"group {group_id!r}: a split pane takes no tooltip"
                raise ValueError(msg)
            return self._split_pane(group_id, layout, children, split_ratio)
        return self._cls(
            id=group_id,
            layout=cast("Layout", layout),
            children=children,
            tooltip=tooltip,
        )

    def _split_pane(
        self, group_id: str, layout: str, children: tuple[Element, ...], ratio: float
    ) -> GroupElement:
        """Rebuild a split pane, refusing a split that is not two stacked panes."""
        if layout != "rows" or len(children) != 2 or not 0.0 < ratio < 1.0:
            msg = (
                f"group {group_id!r}: split_ratio needs layout 'rows', exactly two "
                f"children and a ratio between 0 and 1; got layout {layout!r}, "
                f"{len(children)} children, ratio {ratio!r}"
            )
            raise ValueError(msg)
        top, bottom = children
        return self._build_split(group_id, top, bottom, ratio)

    def _build_split(
        self, group_id: str, top: Element, bottom: Element, ratio: float
    ) -> GroupElement:
        """Refuse the split: only the registry's group decoder rebuilds one.

        ``JsonSplitPaneGroupDecoder`` overrides this. The split pane module
        imports the group module, which imports this one, so the split class
        is out of reach here.
        """
        _ = (top, bottom, ratio)
        msg = (
            f"group {group_id!r} carries a split_ratio; decode it through the "
            "element registry, whose group decoder rebuilds a split pane"
        )
        raise ValueError(msg)

    @staticmethod
    def _reject_too_many_columns(group_id: str, layout: str, count: int) -> None:
        """Raise if a columns group has more children than the table can hold."""
        if layout == "columns" and count > _MAX_COLUMNS:
            msg = (
                f"group {group_id!r}: a columns layout takes at most "
                f"{_MAX_COLUMNS} children (one table column each); got {count} "
                "children"
            )
            raise ValueError(msg)

    @staticmethod
    def _reject_removed_paged(
        group_id: str, layout: str, raw: Mapping[str, object]
    ) -> None:
        """Raise if ``raw`` uses the removed paged layout or its wire fields."""
        if layout not in _STACK_LAYOUTS:
            msg = (
                f"group {group_id!r}: unknown layout {layout!r}; expected "
                f"'rows' or 'columns' (the 'paged' layout was removed)"
            )
            raise ValueError(msg)
        for field in ("pages", "page_source"):
            if field in raw:
                # Reject on PRESENCE, not truthiness: an empty ``{"pages": []}``
                # or ``{"page_source": ""}`` still names the removed paged layout
                # and must not decode as a plain stack group.
                msg = (
                    f"group {group_id!r}: {field!r} is no longer supported "
                    f"(the 'paged' layout was removed)"
                )
                raise ValueError(msg)

    def _decode(self, raw_child: object) -> Element:
        """Decode one wire child through the injected tier decoder."""
        child = cast("dict[str, Any]", raw_child)
        return cast("Element", self._decode_element(child))

    @staticmethod
    def _as_list(raw: object) -> list[object]:
        """Return ``raw`` as a list; ``[]`` when absent, raising a present non-list.

        Mirrors the window/modal codecs: an absent ``children`` is an empty group,
        but a present non-list (``"children": 5``) is a malformed wire tree and
        fails loud rather than silently dropping the subtree.
        """
        if raw is None:
            return []
        if not isinstance(raw, list):
            msg = f"group children must be a list, got {type(raw).__name__}"
            raise TypeError(msg)
        return cast("list[object]", raw)


class JsonGroupEncoder:
    """Encode an ABC ``GroupElement`` to its JSON-compatible wire dict.

    Stateless. Emits ``layout`` and ``children`` always, ``tooltip`` only
    when set — a group carries no other wire fields.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: GroupElement) -> dict[str, object]:
        """Serialize a GroupElement to a JSON-compatible dict."""
        recurse = dispatch.to_dict
        payload: dict[str, object] = {
            "kind": "group",
            "id": elem.id,
            "layout": elem.layout,
            "children": [recurse(child) for child in elem.children],
        }
        if elem.tooltip is not None:
            payload["tooltip"] = elem.tooltip
        return payload
