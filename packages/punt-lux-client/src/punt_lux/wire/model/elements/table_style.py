"""``TableStyle`` — a table's alignment and colour: per column and per cell.

A grid's cells are scalars, so the styling that belongs to a column (right-align
a number, tint a status) or to one cell (a red failing score) is carried beside
the rows, not inside them. ``TableStyle`` owns that data and its wire form:

- ``column_align``: one of ``left`` / ``right`` / ``center`` per column; columns
  past the end of the list are left-aligned.
- ``column_colors``: a ``#RRGGBB`` / ``#RRGGBBAA`` text colour per column; ``""``
  or a missing entry keeps the theme's text colour.
- ``cell_styles``: sparse per-cell overrides addressed by the row's stable
  ``row_id`` (its key-column value, DES-045) and a column index, so a style
  follows its row through a Display-local sort.

A cell's own style wins over its column's. Both classes validate in their
constructors, so an invalid style cannot exist, whether it was decoded from the
wire or built in process. A style that names a row the table does not hold is
dormant: kept, not painted, and painted again when the row returns.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, ClassVar, Literal, Self, cast

from punt_lux.wire.model.patch_value_error import PatchValueError

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["Align", "CellStyle", "TableStyle"]

type Align = Literal["left", "right", "center"]

_ALIGNS: tuple[Align, ...] = ("left", "right", "center")
_HEX_COLOR = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")


@dataclass(frozen=True, slots=True)
class CellStyle:
    """One cell's colour override: text ``color`` and/or background ``bg``.

    ``""`` means "no override" for either, so a style that sets only ``bg``
    leaves the text colour to the column. ``row_id`` names exactly one row, so it
    cannot be empty.
    """

    row_id: str
    column: int
    color: str = ""
    bg: str = ""

    def __post_init__(self) -> None:
        """Reject a style that names no row or column or sets no colour."""
        # Typed ``object`` because a wire decode hands the fields over unchecked.
        row_id = cast("object", self.row_id)
        column = cast("object", self.column)
        if not isinstance(row_id, str) or not row_id:
            msg = f"row_id must be a non-empty string, got {row_id!r}"
            raise PatchValueError(msg)
        if isinstance(column, bool) or not isinstance(column, int) or column < 0:
            msg = f"column must be a non-negative integer, got {column!r}"
            raise PatchValueError(msg)
        self.require_color(self.color, "color")
        self.require_color(self.bg, "bg")
        if not self.color and not self.bg:
            msg = "a cell style sets neither 'color' nor 'bg'"
            raise PatchValueError(msg)

    @staticmethod
    def require_color(value: object, where: str) -> str:
        """Return ``value`` when it is ``""`` or a hex colour, else raise."""
        if not isinstance(value, str) or (value and not _HEX_COLOR.fullmatch(value)):
            msg = f"{where} must be '' or a #RRGGBB / #RRGGBBAA colour, got {value!r}"
            raise PatchValueError(msg)
        return value

    @classmethod
    def from_wire(cls, raw: object, index: int) -> Self:
        """Decode one ``cell_styles`` entry; a malformed entry raises ``ValueError``."""
        where = f"cell_styles[{index}]"
        if not isinstance(raw, dict):
            msg = f"{where} must be an object, got {type(raw).__name__}"
            raise PatchValueError(msg)
        entry = cast("Mapping[str, object]", raw)
        try:
            # The constructor checks each field's type and value.
            return cls(
                row_id=cast("str", entry.get("row_id")),
                column=cast("int", entry.get("column")),
                color=cast("str", entry.get("color", "")),
                bg=cast("str", entry.get("bg", "")),
            )
        except ValueError as exc:
            msg = f"{where}: {exc}"
            raise PatchValueError(msg) from exc

    def to_wire(self) -> dict[str, object]:
        """Return the wire object, omitting an unset colour."""
        wire: dict[str, object] = {"row_id": self.row_id, "column": self.column}
        if self.color:
            wire["color"] = self.color
        if self.bg:
            wire["bg"] = self.bg
        return wire


@dataclass(frozen=True, slots=True)
class TableStyle:
    """A table's alignment and colour, by column and by cell."""

    column_align: tuple[Align, ...] = ()
    column_colors: tuple[str, ...] = ()
    cell_styles: tuple[CellStyle, ...] = ()

    FIELDS: ClassVar[tuple[str, ...]] = ("column_align", "column_colors", "cell_styles")

    def __post_init__(self) -> None:
        """Reject an unknown alignment or a malformed column colour."""
        for index, align in enumerate(self.column_align):
            if align not in _ALIGNS:
                msg = (
                    f"column_align[{index}] must be one of {list(_ALIGNS)}, "
                    f"got {align!r}"
                )
                raise PatchValueError(msg)
        for index, color in enumerate(self.column_colors):
            CellStyle.require_color(color, f"column_colors[{index}]")

    # -- wire ---------------------------------------------------------------

    @classmethod
    def from_wire(cls, raw: Mapping[str, object]) -> Self:
        """Decode the three style fields from a table's wire mapping."""
        return cls(
            column_align=cls.align_from_wire(raw.get("column_align", [])),
            column_colors=cls.colors_from_wire(raw.get("column_colors", [])),
            cell_styles=cls.cells_from_wire(raw.get("cell_styles", [])),
        )

    @staticmethod
    def align_from_wire(value: object) -> tuple[Align, ...]:
        """Decode ``column_align``'s shape; the constructor checks each entry."""
        if not isinstance(value, list):
            msg = f"column_align must be a list, got {type(value).__name__}"
            raise PatchValueError(msg)
        return tuple(cast("list[Align]", value))

    @staticmethod
    def colors_from_wire(value: object) -> tuple[str, ...]:
        """Decode ``column_colors``'s shape; the constructor checks each entry."""
        if not isinstance(value, list):
            msg = f"column_colors must be a list, got {type(value).__name__}"
            raise PatchValueError(msg)
        return tuple(cast("list[str]", value))

    @staticmethod
    def cells_from_wire(value: object) -> tuple[CellStyle, ...]:
        """Decode ``cell_styles``: a list of per-cell colour overrides."""
        if not isinstance(value, list):
            msg = f"cell_styles must be a list, got {type(value).__name__}"
            raise PatchValueError(msg)
        return tuple(
            CellStyle.from_wire(item, index)
            for index, item in enumerate(cast("list[object]", value))
        )

    def emit_fields(self, payload: dict[str, object]) -> None:
        """Add the non-default style fields to ``payload``."""
        if self.column_align:
            payload["column_align"] = list(self.column_align)
        if self.column_colors:
            payload["column_colors"] = list(self.column_colors)
        if self.cell_styles:
            payload["cell_styles"] = [cell.to_wire() for cell in self.cell_styles]

    # -- patch --------------------------------------------------------------

    def patched(self, name: str, value: object) -> Self:
        """Return a copy with the style field ``name`` replaced from a wire value.

        The copy is validated by the constructor, so a bad value raises
        ``ValueError`` and leaves this style untouched.
        """
        if name == "column_align":
            return replace(self, column_align=self.align_from_wire(value))
        if name == "column_colors":
            return replace(self, column_colors=self.colors_from_wire(value))
        if name == "cell_styles":
            return replace(self, cell_styles=self.cells_from_wire(value))
        msg = f"{name!r} is not a table style field {list(self.FIELDS)}"
        raise PatchValueError(msg)

    # -- validation ---------------------------------------------------------

    def unknown_rows(self, known_row_ids: frozenset[str]) -> tuple[str, ...]:
        """Return an error per styled row that is not in ``known_row_ids``.

        Checked when the styles are set, against the full dataset. A later change
        of the rows never re-checks: a row that goes absent leaves its styles
        dormant.
        """
        return tuple(
            f"cell_styles (row {cell.row_id!r}, column {cell.column}): no such row"
            for cell in self.cell_styles
            if cell.row_id not in known_row_ids
        )

    def errors(
        self, column_count: int, row_counts: Mapping[str, int]
    ) -> tuple[str, ...]:
        """Return why this style does not fit a grid of that shape, or ``()``.

        ``row_counts`` maps each row id the grid holds to how many rows carry it.
        A styled row id held by several rows is an error: a style names exactly
        one row, so the key column must be unique. A row id held by none is fine
        (dormant).
        """
        errors: list[str] = []
        for name, entries in (
            ("column_align", self.column_align),
            ("column_colors", self.column_colors),
        ):
            if len(entries) > column_count:
                errors.append(
                    f"{name} has {len(entries)} entries "
                    f"but the table declares {column_count} column(s)"
                )
        for cell in self.cell_styles:
            if cell.column >= column_count:
                errors.append(
                    f"cell_styles (row {cell.row_id!r}, column {cell.column}): "
                    "no such column"
                )
            matches = row_counts.get(cell.row_id, 0)
            if matches > 1:
                errors.append(
                    f"cell_styles (row {cell.row_id!r}, column {cell.column}): "
                    f"matches {matches} rows; key_column must be a column whose "
                    "values are unique"
                )
        return tuple(errors)

    # -- lookup -------------------------------------------------------------

    def align_of(self, column: int) -> Align:
        """Return ``column``'s alignment; columns past the list are ``left``."""
        return self.column_align[column] if column < len(self.column_align) else "left"

    def color_of(self, column: int) -> str:
        """Return ``column``'s text colour, or ``""`` for the theme default."""
        return self.column_colors[column] if column < len(self.column_colors) else ""

    def cell_lookup(self) -> dict[tuple[str, int], CellStyle]:
        """Return the cell overrides keyed by ``(row_id, column)``."""
        return {(cell.row_id, cell.column): cell for cell in self.cell_styles}

    @property
    def is_plain(self) -> bool:
        """Report whether no alignment or colour is set anywhere."""
        return not (self.column_align or self.column_colors or self.cell_styles)
