"""LogElement — a long, levelled, appendable log on the Element ABC.

A leaf with no handlers. The lines are an immutable ``LogLines``; the
Display clips what it paints and keeps the view at the newest line while the
user has not scrolled away. Growth is a patch: ``append_lines`` carries only the
new lines, so an agent appending to a 10,000-line log sends the new lines, not
the log. ``max_lines`` bounds the Hub's copy by dropping the oldest lines.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal, Self, cast

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.log_codec import (
    DEFAULT_MAX_LINES,
    JsonLogDecoder,
    JsonLogEncoder,
)
from punt_lux.wire.model.elements.log_lines import NO_LINES, LogLines
from punt_lux.wire.model.elements.patch_field import PatchField
from punt_lux.wire.model.patch_value_error import PatchValueError
from punt_lux.wire.model.setter_priority import SetterPriority
from punt_lux.wire.model.validation import ValidationError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["LogElement"]


class LogElement(Element):
    """Show levelled log lines, clipped, filterable, and following the newest.

    PY-TS-14 OK: ``tooltip`` stays ``str | None`` — absence is the documented
    contract for no tooltip. Every other field is total.
    """

    # The element object, its list of lines, each line's object.
    FIXED_WIRE_DEPTH: ClassVar[int] = 3
    # The cap first, then a replacement, then growth: every key reads the state the
    # keys before it left, so a patch means the same in any key order.
    _SETTER_PRIORITY: ClassVar[SetterPriority] = SetterPriority(
        ("max_lines", "lines", "append_lines")
    )

    _id: str
    _lines: LogLines
    _follow: bool
    _max_lines: int
    _tooltip: str | None
    _kind: Literal["log"]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        lines: LogLines = NO_LINES,
        follow: bool = True,
        max_lines: int = DEFAULT_MAX_LINES,
        tooltip: str | None = None,
    ) -> Self:
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._max_lines = max_lines
        self._lines = lines.newest(max_lines)
        self._follow = follow
        self._tooltip = tooltip
        self._kind = "log"
        return self

    @property
    def id(self) -> str:
        """Return the element's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["log"]:
        """Return the wire discriminator — always ``"log"``."""
        return self._kind

    @property
    def lines(self) -> LogLines:
        """Return the retained lines, oldest first."""
        return self._lines

    @property
    def follow(self) -> bool:
        """Return whether the view follows the newest line until the user scrolls up."""
        return self._follow

    @property
    def max_lines(self) -> int:
        """Return how many of the newest lines the log retains."""
        return self._max_lines

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or ``None`` for no tooltip."""
        return self._tooltip

    def _set_lines(self, value: object) -> None:
        """Replace every line (used by ``Element.apply_patch``)."""
        self._lines = LogLines.from_wire(value, "lines").newest(self._max_lines)

    def _set_append_lines(self, value: object) -> None:
        """Append lines after the existing ones, dropping the oldest past the cap."""
        added = LogLines.from_wire(value, "append_lines")
        self._lines = self._lines.appended(added).newest(self._max_lines)

    def _set_follow(self, value: object) -> None:
        """Replace the follow flag (used by ``Element.apply_patch``)."""
        self._follow = PatchField("follow").as_bool(value)

    def _set_max_lines(self, value: object) -> None:
        """Replace the line cap and trim to it; a non-positive cap raises."""
        cap = PatchField("max_lines").as_int(value)
        if cap <= 0:
            msg = f"max_lines must be positive, got {value!r}"
            raise PatchValueError(msg)
        self._max_lines = cap
        self._lines = self._lines.newest(cap)

    def _set_tooltip(self, value: object) -> None:
        """Replace the tooltip text (used by ``Element.apply_patch``)."""
        self._tooltip = PatchField("tooltip").as_optional_str(value)

    def validate(self) -> tuple[ValidationError, ...]:
        """Return one error when ``max_lines`` is not positive."""
        if self._max_lines > 0:
            return ()
        message = f"max_lines must be positive, got {self._max_lines!r}"
        return (ValidationError(self._id, self._kind, message),)

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonLogEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a LogElement from a JSON-decoded mapping."""
        decoder = JsonLogDecoder(
            renderer_factory=RAISING_FACTORY, emit=NO_EMIT, element_cls=cls
        )
        return cast("Self", decoder.decode(d))

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state; the lines are counted, not echoed."""
        return {
            "line_count": len(self._lines),
            "follow": self._follow,
            "max_lines": self._max_lines,
            "tooltip": self._tooltip,
        }
