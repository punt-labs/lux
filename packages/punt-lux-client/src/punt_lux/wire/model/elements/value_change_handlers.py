"""Shared ``Handler[ValueChanged]`` implementations for the atomic input kinds.

The atomic interactive kinds — checkbox, combo, radio, selectable — each need
two handlers that were, before this module, duplicated per kind:

- ``ApplyPatchOnChange`` mirrors an interactive change onto the element's
  authoritative state. Checkbox patches ``value``; combo, radio, and selectable
  patch ``selected``. The only per-kind difference is which field the patch
  names, so the class is parameterised by ``field`` and depends on nothing but
  ``Element.apply_patch`` and the ``ValueChanged`` payload.
- ``NoopValueHandler`` is the Null-Object stand-in (PY-DP-9) used when a
  standalone element's only side effect is a decorator such as ``publish``.

Both run only on the Hub: the Hub decodes the element and installs the handler,
and the Display, which receives the scene as JSON, wraps stand-ins for the same
bucket for remote dispatch (DES-111). ``ApplyPatchOnChange`` keeps
``__reduce__`` / ``__setstate__`` so ``copy.deepcopy`` of a Hub element copies
its ``field`` and ``elem`` intact.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Literal, Self, cast, final

from punt_lux.kernel.tracing import trace
from punt_lux.wire.model.elements.draw_marks import DrawPick
from punt_lux.wire.model.handler_decoder import FactoryRegistry, HandlerDecoder
from punt_lux.wire.model.handlers import DecoratorRegistry
from punt_lux.wire.model.interaction import ValueChanged

if TYPE_CHECKING:
    from punt_lux.wire.model.element_abc import Element
    from punt_lux.wire.model.event_protocol import Event, Handler
    from punt_lux.wire.model.handlers.publish_sink import PublishSink

__all__ = [
    "ApplyPatchOnChange",
    "NoopValueHandler",
    "RecordPickOnClick",
    "build_standalone_value_handler_decoder",
]

# Which field a change patches: ``value`` for checkbox, ``selected`` otherwise.
type ChangedField = Literal["value", "selected"]


@final
class ApplyPatchOnChange:
    """Serializable handler that mirrors an interactive change onto element state.

    On the Hub side this runs when ``ValueChanged`` fires — updating the
    authoritative field named by ``field`` via ``apply_patch``. On the Display
    side, ``wrap_handlers_for_remote`` wraps it in a ``RemoteDispatchGroup`` that
    sends the interaction to the Hub instead of mutating locally.
    """

    __slots__ = ("_elem", "_field")

    _elem: Element
    _field: ChangedField

    def __new__(cls, elem: Element, *, field: ChangedField) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        self._field = field
        return self

    def __reduce__(self) -> tuple[object, ...]:
        return (object.__new__, (type(self),), self._state())

    def __setstate__(self, state: Mapping[str, object]) -> None:
        for key, value in state.items():
            object.__setattr__(self, key, value)

    def _state(self) -> dict[str, object]:
        return {"_elem": self._elem, "_field": self._field}

    @trace
    def __call__(self, event: ValueChanged) -> None:
        self._elem.apply_patch({self._field: event.value})


@final
class RecordPickOnClick:
    """Record the clicked region as a drawing's ``picked``, on the Hub.

    The value written is one only a click can make, so an agent's update cannot
    name a choice the user never made.
    """

    __slots__ = ("_elem",)

    _elem: Element

    def __new__(cls, elem: Element) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        return self

    def __reduce__(self) -> tuple[object, ...]:
        return (object.__new__, (type(self),), {"_elem": self._elem})

    def __setstate__(self, state: Mapping[str, object]) -> None:
        for key, value in state.items():
            object.__setattr__(self, key, value)

    @classmethod
    def first_among(
        cls,
        elem: Element,
        handlers: Mapping[type[Event], list[Handler[Event]]],
        *,
        wanted: bool,
    ) -> dict[type[Event], list[Handler[Event]]]:
        """Return ``handlers`` with the recorder first, or gone when not ``wanted``.

        A new dict, so a rolled-back patch gets the old handlers back.
        """
        clicks = cast("type[Event]", ValueChanged)
        rebound = dict(handlers)
        own = [cast("Handler[Event]", cls(elem))] if wanted else []
        declared = [
            h
            for h in rebound.pop(clicks, [])
            if not isinstance(cast("object", h), RecordPickOnClick)
        ]
        if bucket := own + declared:
            rebound[clicks] = bucket
        return rebound

    @trace
    def __call__(self, event: ValueChanged) -> None:
        self._elem.apply_patch({"picked": DrawPick(str(event.value))})


@final
class NoopValueHandler:
    """Serializable no-op handler for ``ValueChanged`` (Null Object, PY-DP-9)."""

    __slots__ = ()

    def __call__(self, _event: ValueChanged) -> None:
        return None


def build_standalone_value_handler_decoder(
    sink: PublishSink,
) -> HandlerDecoder[ValueChanged]:
    """Return the ``HandlerDecoder`` for a standalone atomic-value element.

    An atomic interactive element without a parent composite model has no verb
    vocabulary, so the explicit factory registry contains only ``noop``. The
    built-in state-sync handler (``ApplyPatchOnChange``) is installed directly by
    the kind's decoder so the element keeps its value mirrored even when the wire
    JSON declares no handlers. The decorator registry binds to ``sink``.
    """
    factories: FactoryRegistry[ValueChanged] = FactoryRegistry()

    def _build_noop(_params: Mapping[str, object]) -> Handler[ValueChanged]:
        return NoopValueHandler()

    factories.register("noop", _build_noop)
    decorators = DecoratorRegistry(sink=sink)
    return HandlerDecoder(factories=factories, decorators=decorators)
