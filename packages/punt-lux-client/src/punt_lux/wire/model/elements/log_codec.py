"""JsonLogDecoder + JsonLogEncoder — wire codec for ``LogElement``.

``to_dict`` / ``from_dict`` on ``LogElement`` delegate here so the
runtime-checkable ``wire.model.element.Element`` Protocol stays satisfied. The
decoder is built once per tier with that tier's ``renderer_factory`` + ``emit``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.log_lines import LogLines

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.log import LogElement
    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["DEFAULT_MAX_LINES", "JsonLogDecoder", "JsonLogEncoder"]

DEFAULT_MAX_LINES = 50000


class JsonLogDecoder:
    """Decode a wire dict to a fully-constructed ``LogElement``."""

    _rf: RendererFactory
    _emit: Emit
    _cls: type[LogElement]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory,
        emit: Emit,
        element_cls: type[LogElement],
    ) -> Self:
        self = super().__new__(cls)
        self._rf = renderer_factory
        self._emit = emit
        self._cls = element_cls
        return self

    def decode(self, raw: Mapping[str, object]) -> LogElement:
        """Construct a LogElement from a JSON-decoded mapping."""
        ctx = ElementWireContext.for_kind("log")
        return self._cls(
            renderer_factory=self._rf,
            emit=self._emit,
            id=ctx.require_id(raw),
            lines=LogLines.from_wire(raw.get("lines", []), "lines"),
            follow=ctx.optional_bool(raw, "follow", default=True),
            max_lines=ctx.optional_int_with_default(
                raw, "max_lines", default=DEFAULT_MAX_LINES
            ),
            tooltip=ctx.optional_nullable_str(raw, "tooltip"),
        )


class JsonLogEncoder:
    """Encode a ``LogElement`` to its JSON-compatible wire dict (stateless)."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: LogElement) -> dict[str, object]:
        """Serialize a LogElement; ``tooltip`` is omitted when absent."""
        return strip_none(
            {
                "kind": elem.kind,
                "id": elem.id,
                "lines": elem.lines.to_wire(),
                "follow": elem.follow,
                "max_lines": elem.max_lines,
                "tooltip": elem.tooltip,
            }
        )
