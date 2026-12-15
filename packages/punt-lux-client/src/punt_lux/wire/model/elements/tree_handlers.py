"""``TreeHandlers`` — the node-click handlers a decoded tree carries.

Two kinds live in a tree's ``NodeSelected`` bucket. The built-in one mirrors the
click onto the authoritative selection; it runs on the Hub, and on the Display
``wrap_handlers_for_remote`` folds the bucket into one forward-only invocation, so
the Display never runs it. The wire ``handlers`` list adds the business ones, such
as ``publish``, through the tier's ``HandlerDecoder``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.kernel.tracing import trace
from punt_lux.wire.model.node_selection_interaction import NodeSelected

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.tree import TreeElement
    from punt_lux.wire.model.event_protocol import Handler
    from punt_lux.wire.model.handler_decoder import HandlerDecoder

__all__ = ["TreeHandlers"]


class _UpdateNodeSelectionHandler:
    """Serializable handler that selects the clicked node on the authoritative tree."""

    _elem: TreeElement

    def __new__(cls, elem: TreeElement) -> Self:
        self = super().__new__(cls)
        self._elem = elem
        return self

    def __reduce__(self) -> tuple[object, ...]:
        return (object.__new__, (type(self),), {"_elem": self._elem})

    def __setstate__(self, state: dict[str, object]) -> None:
        for key, value in state.items():
            object.__setattr__(self, key, value)

    @trace
    def __call__(self, event: NodeSelected) -> None:
        self._elem.apply_patch(
            {"selected_node_ids": [event.node_id], "anchor_node_id": event.node_id}
        )


@final
class TreeHandlers:
    """Install a tree's built-in selection sync and its wire-declared handlers."""

    _decoder: HandlerDecoder[NodeSelected]
    __slots__ = ("_decoder",)

    def __new__(cls, decoder: HandlerDecoder[NodeSelected]) -> Self:
        self = super().__new__(cls)
        self._decoder = decoder
        return self

    def install(self, elem: TreeElement, raw: Mapping[str, object]) -> None:
        """Register the selection sync, then every handler ``raw`` declares.

        A display-only (``none``-mode) tree has no selection to mirror, so the
        sync is skipped; its declared handlers still run.
        """
        if elem.selection_mode != "none":
            elem.add_handler(NodeSelected, _UpdateNodeSelectionHandler(elem))
        specs = raw.get("handlers")
        if specs is None:
            return
        if not isinstance(specs, list):
            msg = f"tree 'handlers' must be a list, got {type(specs).__name__}"
            raise TypeError(msg)
        for index, spec in enumerate(cast("list[object]", specs)):
            elem.add_handler(NodeSelected, self._decode(spec, index))

    def _decode(self, spec: object, index: int) -> Handler[NodeSelected]:
        where = f"tree 'handlers[{index}]'"
        if not isinstance(spec, dict):
            msg = f"{where} must be a mapping, got {type(spec).__name__}"
            raise TypeError(msg)
        entry = cast("Mapping[str, object]", spec)
        event = entry.get("event")
        if event != NodeSelected.kind:
            msg = f"{where}.event = {event!r} is not 'node_selected'"
            raise ValueError(msg)
        return self._decoder.decode_spec(entry)
