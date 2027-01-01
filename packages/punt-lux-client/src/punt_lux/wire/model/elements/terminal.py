"""SPIKE terminal placement for a daemon-owned session.

Direct bytes are a latency baseline; production traffic goes via the Hub.
``luxd-pty`` owns the PTY; the Display holds a replica and fits its grid.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Literal, Self, cast

from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.patch_field import PatchField
from punt_lux.wire.model.elements.terminal_click_host import TerminalClickHost
from punt_lux.wire.model.elements.terminal_notice import TerminalNotice
from punt_lux.wire.model.elements.terminal_placement import TerminalPlacement
from punt_lux.wire.stream.control_fields import ControlError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["JsonTerminalDecoder", "JsonTerminalEncoder", "TerminalElement"]


class TerminalElement(TerminalClickHost, TerminalPlacement):
    """A terminal showing the daemon session ``session`` (the id ``new`` returned)."""

    _id: str
    _session: str
    _height: float
    _tooltip: str | None
    _notice: str  # one short line over the screen; empty for none
    _kind: Literal["terminal"]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        session: str,
        height: float = 0.0,
        tooltip: str | None = None,
    ) -> Self:
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._session = TerminalPlacement.checked(session)
        self._height = height
        self._tooltip = tooltip
        self._notice = ""
        self._kind = "terminal"
        return self

    @property
    def id(self) -> str:
        """Return the element's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["terminal"]:
        """Return the wire discriminator — always ``"terminal"``."""
        return self._kind

    @property
    def session(self) -> str:
        """Return the daemon session name, independent of Display lifetime."""
        return self._session

    @property
    def height(self) -> float:
        """Return the requested height in points; ``0`` fills the space left."""
        return self._height

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or ``None`` for no tooltip."""
        return self._tooltip

    @property
    def notice(self) -> str:
        """Return the line shown over the screen; empty for none."""
        return self._notice

    def say(self, words: str) -> None:
        """Show ``words`` as one short line over the screen; empty takes it down."""
        self._notice = TerminalNotice(words).line

    def _set_notice(self, value: object) -> None:
        self.say(PatchField("notice").as_str(value))

    def _set_height(self, value: object) -> None:
        self._height = PatchField("height").as_number(value)

    def _set_tooltip(self, value: object) -> None:
        self._tooltip = PatchField("tooltip").as_optional_str(value)

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonTerminalEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a TerminalElement from a JSON-decoded mapping."""
        decoder = JsonTerminalDecoder(
            renderer_factory=RAISING_FACTORY, emit=NO_EMIT, element_cls=cls
        )
        return cast("Self", decoder.decode(d))

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state, including defaulted fields."""
        return {
            "session": self._session,
            "height": self._height,
            "tooltip": self._tooltip,
            "notice": self._notice,
        }


class JsonTerminalDecoder:
    """Decode a wire dict to a ``TerminalElement`` with the tier's DI injected."""

    _rf: RendererFactory
    _emit: Emit
    _cls: type[TerminalElement]
    _COMMAND_REFUSAL: ClassVar[str] = (
        "terminal element: command is not accepted, because a scene starts no "
        "program; add a [[launcher]] to ~/.punt-labs/lux/terminals.toml and "
        "start it from the Terminals menu"
    )

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory,
        emit: Emit,
        element_cls: type[TerminalElement] = TerminalElement,
    ) -> Self:
        self = super().__new__(cls)
        self._rf = renderer_factory
        self._emit = emit
        self._cls = element_cls
        return self

    def decode(self, raw: Mapping[str, object]) -> TerminalElement:
        """Construct a TerminalElement from a JSON-decoded mapping."""
        ctx = ElementWireContext.for_kind("terminal")
        # Unknown keys are otherwise ignored, and a sender of this one would
        # believe a program had started.
        if "command" in raw:
            raise ElementWireContext.refusal(self._COMMAND_REFUSAL)
        try:
            elem = self._cls(
                renderer_factory=self._rf,
                emit=self._emit,
                id=ctx.require_id(raw),
                session=ctx.require_str(raw, "session"),
                height=ctx.optional_number(raw, "height", default=0.0),
                tooltip=ctx.optional_nullable_str(raw, "tooltip"),
            )
        except ControlError as exc:
            raise ElementWireContext.refusal(str(exc)) from exc
        elem.say(ctx.optional_nullable_str(raw, "notice") or "")
        return elem


class JsonTerminalEncoder:
    """Encode a ``TerminalElement`` to its JSON-compatible wire dict."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: TerminalElement) -> dict[str, object]:
        """Serialize a TerminalElement to a JSON-compatible dict."""
        return strip_none(
            {
                "kind": elem.kind,
                "id": elem.id,
                "session": elem.session,
                "height": elem.height or None,
                "tooltip": elem.tooltip,
                "notice": elem.notice or None,
            }
        )
