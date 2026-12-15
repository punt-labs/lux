"""``TableLook`` — how a table is drawn, apart from what it holds.

The grid's render flags, column widths, alignment and colour, and the lines to
reserve below its scroll region are one concern: they shape the painted grid and
carry no row data or selection. ``TableLook`` owns them as one immutable value
and owns the validated replacement of any one of them, so a patch of a look
field is a single operation instead of one setter per field.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar, Self

from punt_lux.wire.model.elements.table_flags import TableFlags
from punt_lux.wire.model.elements.table_style import TableStyle
from punt_lux.wire.model.elements.table_wire import TableWire

__all__ = ["TableLook"]


@dataclass(frozen=True, slots=True)
class TableLook:
    """A table's render flags, column widths, style, and scroll reserve."""

    flags: TableFlags = field(default_factory=TableFlags)
    column_widths: tuple[float, ...] = ()
    style: TableStyle = field(default_factory=TableStyle)
    scroll_reserve_lines: int = 0

    PATCHABLE: ClassVar[tuple[str, ...]] = ("flags", *TableStyle.FIELDS)

    def patched(self, name: str, value: object) -> Self:
        """Return a copy with the field ``name`` replaced from a wire value.

        ``flags`` takes a list of flag names; the style fields are validated by
        ``TableStyle``. A bad value raises ``ValueError`` and leaves this look
        untouched.
        """
        if name == "flags":
            return replace(
                self, flags=TableFlags.from_wire(TableWire.str_list(value, "flags"))
            )
        return replace(self, style=self.style.patched(name, value))
