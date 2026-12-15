"""``TreeHandlers`` — the node handlers a decoded tree carries.

Two buckets matter. A click raises ``NodeSelected``: the built-in handler mirrors
it onto the authoritative selection (selectable trees only). A branch toggle
raises ``NodeToggled``: the built-in handler records the branch's new open state,
always, because the Hub owns expansion (DES-046). The wire ``handlers`` list adds
business handlers to either bucket, such as ``publish``, through the tier's
``HandlerDecoder``. On the Display ``wrap_handlers_for_remote`` folds each bucket
into one forward-only invocation, so the Display never runs any of them.

Every handler runs behind ``_LiveNodeOnly``: a click or toggle racing a re-push
can name a node the Hub no longer holds, and then neither the built-in handler nor
a ``publish`` should act on it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, cast, final

from punt_lux.kernel.tracing import trace
from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled
from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from punt_lux.wire.model.elements.tree import TreeElement
    from punt_lux.wire.model.event_protocol import Handler
    from punt_lux.wire.model.handler_decoder import HandlerDecoder
    from punt_lux.wire.model.node_event import NodeEvent

__all__ = ["TreeHandlers"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, eq=False)
class _LiveNodeOnly:
    """Run ``inner`` only when the event's node is still what the event acted on."""

    _elem: TreeElement
    _inner: Handler[NodeEvent]

    def __call__(self, event: NodeEvent) -> None:
        if not self._elem.tree_nodes.accepts(event):
            logger.info(
                "ignored %s on tree %s: node %r is no longer there as it was",
                event.kind,
                self._elem.id,
                event.node_id,
            )
            return
        self._inner(event)


@dataclass(frozen=True, slots=True, eq=False)
class _UpdateNodeSelectionHandler:
    """Serializable handler that selects the clicked node on the authoritative tree."""

    _elem: TreeElement

    @trace
    def __call__(self, event: NodeSelected) -> None:
        self._elem.apply_patch(
            {"selected_node_ids": [event.node_id], "anchor_node_id": event.node_id}
        )


@dataclass(frozen=True, slots=True, eq=False)
class _UpdateNodeOpenHandler:
    """Serializable handler that records a branch's new open state on the Hub."""

    _elem: TreeElement

    @trace
    def __call__(self, event: NodeToggled) -> None:
        self._elem.apply_patch(
            {
                "nodes": self._elem.tree_nodes.wire_with_open(
                    event.node_id, is_open=event.open
                )
            }
        )


@final
class _DeclaredHandlers:
    """Decode the ``handlers`` entries a tree's wire mapping declares."""

    _EVENTS: ClassVar[Mapping[str, type[NodeEvent]]] = {
        NodeSelected.kind: NodeSelected,
        NodeToggled.kind: NodeToggled,
    }

    _decoder: HandlerDecoder[NodeEvent]
    __slots__ = ("_decoder",)

    def __new__(cls, decoder: HandlerDecoder[NodeEvent]) -> Self:
        self = super().__new__(cls)
        self._decoder = decoder
        return self

    def decode(
        self, raw: Mapping[str, object]
    ) -> Iterator[tuple[type[NodeEvent], Handler[NodeEvent]]]:
        """Return each declared ``(event type, handler)``, in wire order."""
        specs = raw.get("handlers")
        if specs is None:
            return
        if not isinstance(specs, list):
            msg = f"tree 'handlers' must be a list, got {type(specs).__name__}"
            raise TypeError(msg)
        for index, spec in enumerate(cast("list[object]", specs)):
            yield self._decode_one(spec, index)

    def _decode_one(
        self, spec: object, index: int
    ) -> tuple[type[NodeEvent], Handler[NodeEvent]]:
        where = f"tree 'handlers[{index}]'"
        if not isinstance(spec, dict):
            msg = f"{where} must be a mapping, got {type(spec).__name__}"
            raise TypeError(msg)
        entry = cast("Mapping[str, object]", spec)
        event = entry.get("event")
        event_type = self._EVENTS.get(event) if isinstance(event, str) else None
        if event_type is None:
            msg = f"{where}.event = {event!r} is not one of {sorted(self._EVENTS)}"
            raise ValueError(msg)
        return event_type, self._decoder.decode_spec(entry)


@final
class TreeHandlers:
    """Install a tree's built-in handlers and its wire-declared ones."""

    _BUILT_IN_TOGGLE_HANDLERS: ClassVar[int] = 1

    _declared: _DeclaredHandlers
    __slots__ = ("_declared",)

    def __new__(cls, decoder: HandlerDecoder[NodeEvent]) -> Self:
        self = super().__new__(cls)
        self._declared = _DeclaredHandlers(decoder)
        return self

    @staticmethod
    def remote_specs(element_id: str) -> tuple[RemoteDispatchSpec, ...]:
        """Return the click and toggle specs the Display forwards to the Hub."""
        return (
            RemoteDispatchSpec(NodeSelected, element_id, "node_selected"),
            RemoteDispatchSpec(NodeToggled, element_id, "node_toggled"),
        )

    @classmethod
    def address_nodes_by_id(cls, elem: TreeElement) -> bool:
        """Report whether ``elem`` is addressed by node id.

        True for a selectable tree, and for one with a handler declared beyond
        the built-in open-state sync: there a node without a unique id cannot be
        selected or reported.
        """
        declared = elem.handler_count(NodeSelected) + elem.handler_count(NodeToggled)
        built_in = cls._BUILT_IN_TOGGLE_HANDLERS
        return elem.selection_mode != "none" or declared > built_in

    def install(self, elem: TreeElement, raw: Mapping[str, object]) -> None:
        """Register the built-in handlers, then every handler ``raw`` declares.

        A display-only (``none``-mode) tree has no selection to mirror, so the
        selection sync is skipped; its declared handlers still run.
        """
        if elem.selection_mode != "none":
            self._add(elem, NodeSelected, _UpdateNodeSelectionHandler(elem))
        self._add(elem, NodeToggled, _UpdateNodeOpenHandler(elem))
        for event_type, handler in self._declared.decode(raw):
            self._add(elem, event_type, handler)

    @staticmethod
    def _add[E: NodeEvent](
        elem: TreeElement, event_type: type[E], handler: Handler[E]
    ) -> None:
        guarded = _LiveNodeOnly(elem, cast("Handler[NodeEvent]", handler))
        elem.add_handler(event_type, cast("Handler[E]", guarded))
