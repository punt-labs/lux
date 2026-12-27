"""ButtonElement — button on the Element ABC.

ABC subclass with keyword-only ``__new__``. The ``abc_di_defaults``
sentinels on ``renderer_factory`` / ``emit`` keep direct construction
compiling; the wire decode passes the tier's sentinel factory and the
Display binds the real one in its post-receive rebind.

The codec body lives in ``button_codec.py`` (``JsonButtonEncoder`` /
``JsonButtonDecoder``); ``to_dict`` and ``from_dict`` remain on the class
as short delegators so the runtime-checkable ``wire.model.element.Element``
Protocol stays satisfied. The Element ABC / ``EventHandlerHost`` mixin
owns the click-handler registry and dispatch; this class adds only the
wire-facing fields the renderer reads and the remote-dispatch spec.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, cast

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.button_codec import (
    JsonButtonDecoder,
    JsonButtonEncoder,
)
from punt_lux.wire.model.elements.button_publish import ButtonPublish
from punt_lux.wire.model.elements.patch_field import PatchField
from punt_lux.wire.model.interaction import ButtonClicked
from punt_lux.wire.model.raising_publish_sink import RaisingPublishSink
from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec
from punt_lux.wire.model.standalone_button_handler import (
    build_standalone_button_handler_decoder,
)
from punt_lux.wire.model.validation import ValidationError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["ButtonElement"]


class ButtonElement(Element):
    """Render a button that can dispatch click events.

    PY-TS-14: ``action`` and ``arrow`` stay ``str | None`` — ``action``
    None means "renderer falls back to ``id``" (the documented contract
    the renderer enforces), and ``arrow`` None means "not an arrow
    button". ``tooltip`` None is the absent-tooltip contract.
    """

    _id: str
    _label: str
    # An omitted axis fits the label, independently of the other axis.
    _size: tuple[int | None, int | None]
    _action: str | None
    _disabled: bool
    _small: bool
    _arrow: str | None
    _tooltip: str | None
    # PY-TS-14 OK: None is the documented "no publish declared" contract — a
    # button that publishes nothing on click, distinct from one that publishes
    # an empty payload (ButtonPublish with an empty payload mapping).
    _publish: ButtonPublish | None
    _kind: Literal["button"]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        label: str = "",
        action: str | None = None,
        disabled: bool = False,
        small: bool = False,
        arrow: str | None = None,
        tooltip: str | None = None,
        publish: ButtonPublish | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> Self:
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._label = label
        self._size = (
            PatchField("width").as_optional_extent(width),
            PatchField("height").as_optional_extent(height),
        )
        self._action = action
        self._disabled = disabled
        self._small = small
        self._arrow = arrow
        self._tooltip = tooltip
        self._publish = publish
        self._kind = "button"
        return self

    # -- read-only accessors (the wire-facing surface) ----------------------

    @property
    def id(self) -> str:
        """Return the button's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["button"]:
        """Return the wire discriminator — always ``"button"``."""
        return self._kind

    @property
    def label(self) -> str:
        """Return the visible button label."""
        return self._label

    @property
    def action(self) -> str | None:
        """Return the action name, or None for the id-as-action default."""
        return self._action

    @property
    def disabled(self) -> bool:
        """Return whether the button is rendered as disabled."""
        return self._disabled

    @property
    def small(self) -> bool:
        """Return whether the button uses the ImGui SmallButton variant."""
        return self._small

    @property
    def arrow(self) -> str | None:
        """Return the arrow direction, or None for a standard button."""
        return self._arrow

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or None for no tooltip."""
        return self._tooltip

    @property
    def publish(self) -> ButtonPublish | None:
        """Return the publish-on-click declaration, or None if none was declared."""
        return self._publish

    @property
    def width(self) -> int | None:
        """Return the width in logical pixels, or None to fit the label."""
        return self._size[0]

    @property
    def height(self) -> int | None:
        """Return the height in logical pixels, or None to fit the label."""
        return self._size[1]

    def validate(self) -> tuple[ValidationError, ...]:
        """Reject incompatible variants and malformed publishing declarations."""
        errors: list[ValidationError] = []
        if (self._small or self._arrow) and any(self._size):
            message = "fixed dimensions require a standard button"
            errors.append(ValidationError(self._id, self._kind, message))
        if self._publish is not None and (issue := self._publish.topic_error()):
            errors.append(ValidationError(self._id, self._kind, issue))
        return tuple(errors)

    def _set_width(self, value: object) -> None:
        self._size = (PatchField("width").as_optional_extent(value), self.height)

    def _set_height(self, value: object) -> None:
        self._size = (self.width, PatchField("height").as_optional_extent(value))

    # -- minimal setters for the scene patch path --------------------------

    def _set_label(self, value: object) -> None:
        """Replace the button label."""
        self._label = PatchField("label").as_str(value)

    def _set_action(self, value: object) -> None:
        """Replace the action name."""
        self._action = PatchField("action").as_optional_str(value)

    def _set_disabled(self, value: object) -> None:
        """Replace the disabled flag."""
        self._disabled = PatchField("disabled").as_bool(value)

    def _set_small(self, value: object) -> None:
        """Replace the small-variant flag."""
        self._small = PatchField("small").as_bool(value)

    def _set_arrow(self, value: object) -> None:
        """Replace the arrow direction."""
        self._arrow = PatchField("arrow").as_optional_str(value)

    def _set_tooltip(self, value: object) -> None:
        """Replace the tooltip text."""
        self._tooltip = PatchField("tooltip").as_optional_str(value)

    def _set_publish(self, value: object) -> None:
        """Replace the publish-on-click declaration; None clears it."""
        self._publish = None if value is None else ButtonPublish.from_wire(value)

    def _remote_dispatch_specs(self) -> tuple[RemoteDispatchSpec, ...]:
        """Return the click bucket's spec; a None action falls back to the id."""
        return (RemoteDispatchSpec(ButtonClicked, self._action, "button_clicked"),)

    # -- codec delegators --------------------------------------------------

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonButtonEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a ButtonElement from a JSON-decoded mapping.

        Wires a noop-only handler decoder so test/agent callers that
        decode a Button with no ``handlers`` work without a real publish
        bus. A spec carrying a ``handlers[].wrap`` entry that invokes
        the publish decorator raises at click time through the
        ``RaisingPublishSink`` — the directive bans silent swallowing
        of decorator side effects.
        """
        sink = RaisingPublishSink("ButtonElement.from_dict")
        decoder = JsonButtonDecoder(
            renderer_factory=RAISING_FACTORY,
            emit=NO_EMIT,
            element_cls=cls,
            handler_decoder=build_standalone_button_handler_decoder(sink),
            publish_sink=sink,
        )
        return cast("Self", decoder.decode(d))

    # -- introspection -----------------------------------------------------

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state, including defaulted fields."""
        return {
            "label": self._label,
            "width": self.width,
            "height": self.height,
            "action": self._action,
            "disabled": self._disabled,
            "small": self._small,
            "arrow": self._arrow,
            "tooltip": self._tooltip,
            "publish": None if self._publish is None else self._publish.to_wire(),
        }
