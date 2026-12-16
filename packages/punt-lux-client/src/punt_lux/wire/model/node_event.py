"""The union of events an element that shows nodes raises."""

from __future__ import annotations

from punt_lux.wire.model.node_selection_interaction import NodeSelected
from punt_lux.wire.model.node_toggle_interaction import NodeToggled

__all__ = ["NodeEvent"]

type NodeEvent = NodeSelected | NodeToggled
