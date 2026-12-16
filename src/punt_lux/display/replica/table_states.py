"""TableStates — the Display's table records, bounded and keyed by ImGui table id."""

from __future__ import annotations

from collections import OrderedDict
from typing import Self, final

from punt_lux.display.replica.table_state import TableState

__all__ = ["TableStates"]


@final
class TableStates:
    """The Display's table records, keyed by the id ImGui holds each table under.

    A record lives as long as ImGui keeps its table, which outlasts a scene's
    widget state, so a table shown again finds the widths and sort it was left
    with. Two tables that share an element id in different windows are told apart
    by ImGui's id, which includes the window. A record holds the declared widths
    and labels; dragged widths are not kept per label (see ``TableColumnSync``).

    The records are bounded: past ``capacity`` the least recently used one is
    evicted. ImGui keeps a table after a scene closes, so a record dropped when
    its scene closes would leave ImGui's table without one; eviction is instead
    reported through ``take_evicted`` so the caller can have ImGui forget the
    same table, and a table shown again after that starts fresh.
    """

    _tables: OrderedDict[int, TableState]
    _capacity: int
    _evicted: list[int]
    __slots__ = ("_capacity", "_evicted", "_tables")

    def __new__(cls, capacity: int = 256) -> Self:
        self = super().__new__(cls)
        self._tables = OrderedDict()
        self._capacity = capacity
        self._evicted = []
        return self

    def __len__(self) -> int:
        return len(self._tables)

    def state_for(self, table_key: int) -> TableState:
        """Return the record for the table ImGui knows as ``table_key``."""
        if table_key in self._tables:
            self._tables.move_to_end(table_key)
            return self._tables[table_key]
        state = self._tables[table_key] = TableState()
        if len(self._tables) > self._capacity:
            self._evicted.append(self._tables.popitem(last=False)[0])
        return state

    def take_evicted(self) -> tuple[int, ...]:
        """Return the keys evicted since the last call, and forget them."""
        evicted = tuple(self._evicted)
        self._evicted.clear()
        return evicted
