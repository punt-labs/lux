"""Admit only inert report data before invoking any element codec."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Self, cast

from punt_lux.wire.model.elements.table_wire import TableWire


@dataclass(frozen=True, slots=True, repr=False)
class PassiveBody:
    """An immutable snapshot with Hub-generated widget identities."""

    json: str

    @classmethod
    def parse(cls, roots: object) -> Self:
        """Reject unsupported fields even when a normal decoder ignores them."""
        encoded = json.dumps(cls._children(roots, "r", 0), allow_nan=False)
        if len(encoded) > 1_000_000:
            raise ValueError("Report too large")
        return cls(encoded)

    @classmethod
    def _children(cls, raw: object, prefix: str, depth: int) -> list[dict[str, object]]:
        if depth > 12 or not isinstance(raw, list) or not raw:
            raise ValueError("Invalid report structure")
        return [
            cls._node(item, f"{prefix}_{index}", depth)
            for index, item in enumerate(cast("list[object]", raw))
        ]

    @staticmethod
    def _fields(raw: object) -> dict[str, object]:
        if not isinstance(raw, dict):
            raise ValueError("Expected report element")
        node = cast("dict[str, object]", raw).copy()
        if not isinstance(node.pop("id", ""), str):
            raise ValueError("Invalid element ID")
        kind = node.get("kind")
        shapes = {
            "text": {"kind", "content"},
            "group": {"kind", "children"},
            "table": {"kind", "columns", "rows"},
        }
        if not isinstance(kind, str) or shapes.get(kind) != node.keys():
            raise ValueError("Unsupported passive report element or field")
        return node

    @classmethod
    def _node(cls, raw: object, key: str, depth: int) -> dict[str, object]:
        node = cls._fields(raw)
        match node["kind"]:
            case "text":
                node["content"] = str(cls._scalar(node["content"]))
            case "group":
                node["children"] = cls._children(node["children"], key, depth + 1)
            case "table":
                cls._table(node["columns"], node["rows"])
            case _:
                raise ValueError("Unsupported passive report element")
        return dict(node, id=key)

    @classmethod
    def _table(cls, cols: object, rows: object) -> None:
        columns = TableWire.columns_from_wire(cols)
        if not columns or not all(map(cls._scalar, columns)):
            raise ValueError("Missing table header")
        for row in TableWire.rows_from_wire(rows):
            for _, cell in zip(columns, row, strict=True):
                cls._cell(cell)

    @classmethod
    def _cell(cls, cell: object) -> None:
        if cell is not None and not isinstance(cell, bool):
            cls._scalar(cell)

    @staticmethod
    def _scalar(value: object) -> str | float | int:
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("Invalid text")
            value.encode("utf-8")
            return value
        return PassiveBody._number(value)

    @staticmethod
    def _number(value: object) -> int | float:
        if type(value) is int and value.bit_length() <= 63:
            return value
        if isinstance(value, float) and math.isfinite(value):
            return value
        raise ValueError("Expected plain text or a finite number")
