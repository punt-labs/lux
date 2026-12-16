"""TableStates — the Display's table records, bounded and keyed by ImGui table id."""

from __future__ import annotations

import logging
from collections import OrderedDict
from typing import Self, final

from punt_lux.display.replica.table_state import TableState

__all__ = ["TableStates"]

logger = logging.getLogger(__name__)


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

    A record used in the current frame is never evicted: with more tables on
    screen than the capacity, evicting one would rebuild a visible table every
    frame and lose the user's resize. The store grows past the capacity for that
    frame, logs once, and shrinks back when a new table is next shown, once records
    have gone unused.
    """

    _tables: OrderedDict[int, TableState]
    _capacity: int
    _evicted: list[int]
    _last_frame: dict[int, int]
    _has_warned: bool
    __slots__ = ("_capacity", "_evicted", "_has_warned", "_last_frame", "_tables")

    def __new__(cls, capacity: int = 256) -> Self:
        self = super().__new__(cls)
        self._tables = OrderedDict()
        self._capacity = capacity
        self._evicted = []
        self._last_frame = {}
        self._has_warned = False
        return self

    def __len__(self) -> int:
        return len(self._tables)

    def state_for(self, table_key: int, frame: int) -> TableState:
        """Return the record for the table ImGui knows as ``table_key``.

        ``frame`` is ImGui's frame count: a record last used in it is kept.
        """
        self._last_frame[table_key] = frame
        if table_key in self._tables:
            self._tables.move_to_end(table_key)
            return self._tables[table_key]
        state = self._tables[table_key] = TableState()
        self._evict_unused(frame)
        return state

    def _evict_unused(self, frame: int) -> None:
        while len(self._tables) > self._capacity:
            oldest = next(iter(self._tables))
            if self._last_frame[oldest] == frame:
                self._warn_once()
                return
            del self._tables[oldest]
            del self._last_frame[oldest]
            self._evicted.append(oldest)

    def _warn_once(self) -> None:
        if self._has_warned:
            return
        self._has_warned = True
        logger.warning(
            "more tables are on screen than the %d table records kept; "
            "keeping them all until some go unused",
            self._capacity,
        )

    def take_evicted(self) -> tuple[int, ...]:
        """Return the keys evicted since the last call, and forget them."""
        evicted = tuple(self._evicted)
        self._evicted.clear()
        return evicted
