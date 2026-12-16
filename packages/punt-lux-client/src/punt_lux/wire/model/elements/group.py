"""GroupElement — the first container on the Element ABC path.

A display-only layout container: it owns an ordered tuple of ABC child
elements and arranges them in a ``rows`` or ``columns`` stack. It is
``Dialog`` minus the interactive machinery, plus a ``layout``
discriminator — no model, no dismiss verb, no observer cascade of its
own. The render template drives its ImGui adapter's ``begin``/``end``
(the layout choice lives in the renderer); ``paint`` is a no-op because a
container's only body is its children.

A group renders only a ``rows`` or ``columns`` stack; the decoder rejects
any other layout (and the removed ``pages`` / ``page_source`` wire fields)
at the boundary (see :mod:`group_codec`).

The codec body lives in ``group_codec.py`` (``JsonGroupEncoder`` /
``JsonGroupDecoder``); ``to_dict`` / ``from_dict`` remain here as thin
delegators so the runtime-checkable ``wire.model.element.Element`` Protocol
stays satisfied, mirroring the ``Dialog`` split precedent (PY-OO-2).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal, Self, cast

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.container_dispatch import dispatch
from punt_lux.wire.model.elements.group_codec import JsonGroupDecoder, JsonGroupEncoder
from punt_lux.wire.model.renderer import ColumnsRenderer
from punt_lux.wire.model.validation import ValidationError

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from punt_lux.wire.model.renderer import Emit, Renderer, RendererFactory

__all__ = ["GroupElement"]

type Layout = Literal["rows", "columns"]


class GroupElement(Element):
    """Arrange child elements in a stack.

    An ABC ``GroupElement`` holds only ABC children — the render template
    calls ``child.render()``, which only ABC elements provide. The wire
    decoder validates the layout is a stack (rows / columns) and recurses
    each child through the tier decoder, which rejects an unknown kind.

    PY-TS-14: ``tooltip`` stays ``str | None`` — absence is the documented
    contract for an optional tooltip.
    """

    # A columns group is one table per row of at most this many columns: ImGui
    # aborts a table of 512 or more, and each column is 1/N of the window. A
    # submission with more children is refused by ``validate``; a Display that
    # receives more paints them as successive rows.
    COLUMN_LIMIT: ClassVar[int] = 32

    _id: str
    _layout: Layout
    _children_tuple: tuple[Element, ...]
    _tooltip: str | None
    _kind: Literal["group"]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        layout: Layout = "rows",
        children: Iterable[Element] = (),
        tooltip: str | None = None,
    ) -> Self:
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._layout = layout
        self._children_tuple = tuple(children)
        self._tooltip = tooltip
        self._kind = "group"
        return self

    # -- read-only accessors (the wire-facing surface) ----------------------

    @property
    def id(self) -> str:
        """Return the group's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["group"]:
        """Return the wire discriminator — always ``"group"``."""
        return self._kind

    @property
    def layout(self) -> Layout:
        """Return how the group arranges its children."""
        return self._layout

    @property
    def children(self) -> tuple[Element, ...]:
        """Return the group's always-visible children (read-only view)."""
        return self._children_tuple

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or ``None`` for no tooltip."""
        return self._tooltip

    def validate(self) -> tuple[ValidationError, ...]:
        """Return an error when a columns group holds more children than one row."""
        count = len(self._children_tuple)
        if self._layout != "columns" or count <= self.COLUMN_LIMIT:
            return ()
        message = (
            f"group {self._id!r}: a columns layout takes at most "
            f"{self.COLUMN_LIMIT} children; got {count} children"
        )
        return (
            ValidationError(
                element_id=self._id, element_kind=self._kind, message=message
            ),
        )

    # remove_child (physical removal) and the validation-walk bridge come from
    # the Element ABC, which stores the tuple this group populates in ``__new__``.

    def _render_children(self, renderer: Renderer) -> None:
        """Paint children; a columns group hands each to its renderer's next cell.

        A rows group stacks with the default recursion. A columns group places
        children left-to-right, one per column, and a child whose expansion
        paints several items must grow DOWN within its column rather than spread
        the row — so the renderer paints each child in its own cell. The domain
        class drives the loop; the ``ColumnsRenderer`` owns the ImGui (PY-IC-8),
        and a plain ``Renderer`` is rejected here at the boundary, not deep in the
        loop with an opaque ``AttributeError``.
        """
        if self._layout != "columns":
            super()._render_children(renderer)
            return
        if not isinstance(renderer, ColumnsRenderer):
            msg = (
                f"group {self._id!r} columns layout requires a ColumnsRenderer "
                f"(paint_child), got {type(renderer).__name__}"
            )
            raise TypeError(msg)
        for child in self._children():
            renderer.paint_child(child)

    # -- codec delegators ---------------------------------------------------

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonGroupEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a GroupElement from a JSON-decoded mapping.

        Recurses children through the shared container dispatcher (the
        agent-side ``element_from_dict``), so a subtree decodes to ABC
        children exactly as the tier factory would. The decoder validates the
        layout at the boundary and rejects the removed ``paged`` layout
        (PY-EH-1); an unknown child ``kind`` raises in the child recursion.
        """
        decoder = JsonGroupDecoder(
            decode_element=dispatch.from_dict,
            element_cls=cls,
        )
        return cast("Self", decoder.decode(d))

    # -- introspection (Inspectable) ---------------------------------------

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state, including defaulted fields."""
        return {
            "layout": self._layout,
            "children": [child.id for child in self._children_tuple],
            "tooltip": self._tooltip,
        }
