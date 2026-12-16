"""Wire-shape coercion for a table's grid, flags, widths and key column.

Shared by ``JsonTableDecoder`` and the ``TableElement`` patch setters, so the two
paths agree on what a well-formed grid looks like on the wire. These check
*structure* only — that ``rows``/``columns`` are lists of the right shape — and
raise a typed ``ValueError`` at the decode boundary (PY-EH-1). Cell *content* (a
ragged row, a non-scalar cell) is left for ``validate`` to report (DES-039).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast, final

from punt_lux.wire.model.elements.table_flags import TableFlags
from punt_lux.wire.model.patch_value_error import PatchValueError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.element_wire import ElementWireContext

__all__ = ["TableWire"]


@final
class TableWire:
    """Stateless coercion of a table's wire fields to typed values."""

    __slots__ = ()

    @staticmethod
    def rows_from_wire(value: object) -> tuple[tuple[object, ...], ...]:
        """Coerce a wire ``rows`` value to a tuple of row tuples.

        ``rows`` and each row must be a list, else ``ValueError``; cell content is
        a ``validate`` concern.
        """
        if not isinstance(value, list):
            msg = f"rows must be a list of rows, got {type(value).__name__}"
            raise PatchValueError(msg)
        rows: list[tuple[object, ...]] = []
        for index, row in enumerate(cast("list[object]", value)):
            if not isinstance(row, list):
                msg = f"row {index} must be a list of cells, got {type(row).__name__}"
                raise PatchValueError(msg)
            rows.append(tuple(cast("list[object]", row)))
        return tuple(rows)

    @classmethod
    def columns_from_wire(cls, value: object) -> tuple[str, ...]:
        """Coerce a wire ``columns`` value to a tuple of header strings."""
        return tuple(cls.str_list(value, "columns"))

    @staticmethod
    def str_list(value: object, field: str) -> list[str]:
        """Return ``value`` as a list of strings or raise a named ``ValueError``."""
        got = type(value).__name__
        if not isinstance(value, list) or not all(
            isinstance(item, str) for item in cast("list[object]", value)
        ):
            msg = f"{field} must be a list of strings, got {got}"
            raise PatchValueError(msg)
        return list(cast("list[str]", value))

    @staticmethod
    def flags_from_wire(
        ctx: ElementWireContext, raw: Mapping[str, object]
    ) -> TableFlags:
        """Decode the render flags; an absent ``flags`` keeps the defaults."""
        if "flags" not in raw:
            return TableFlags()
        return TableFlags.from_wire(ctx.optional_string_list(raw, "flags"))

    @staticmethod
    def column_widths_from_wire(raw: Mapping[str, object]) -> tuple[float, ...]:
        """Decode explicit column widths, ``()`` when absent."""
        if "column_widths" not in raw:
            return ()
        value = raw["column_widths"]
        if not isinstance(value, list):
            msg = f"column_widths must be a list of numbers, got {type(value).__name__}"
            raise PatchValueError(msg)
        return tuple(
            TableWire._width_from_wire(item, index)
            for index, item in enumerate(cast("list[object]", value))
        )

    @staticmethod
    def _width_from_wire(item: object, index: int) -> float:
        """Return one wire column width as a finite number or raise."""
        if isinstance(item, bool) or not isinstance(item, int | float):
            got = type(item).__name__
            msg = f"column_widths[{index}] must be a number, got {got}"
            raise PatchValueError(msg)
        return PatchValueError.finite_of(item, f"column_widths[{index}]")

    @staticmethod
    def key_column_from_wire(raw: object, columns: tuple[str, ...]) -> int:
        """Resolve a wire key-column (index or name) to a column index.

        A name is resolved to its index; a name absent from ``columns`` is a wire
        error naming the offending name (never a silent ``-1``). An int is kept
        as-is so ``validate`` reports an out-of-range index against the agent's
        own value. A non-int, non-str value is a wire type error.
        """
        if isinstance(raw, bool) or not isinstance(raw, int | str):
            got = type(raw).__name__
            msg = f"key_column must be an int or a column name, got {got}"
            raise PatchValueError(msg)
        if isinstance(raw, int):
            return raw
        return TableWire._named_column(raw, columns)

    @staticmethod
    def _named_column(name: str, columns: tuple[str, ...]) -> int:
        """Return the index of the column called ``name`` or raise."""
        if name not in columns:
            msg = f"key_column {name!r} does not name a column ({list(columns)})"
            raise PatchValueError(msg)
        return columns.index(name)
