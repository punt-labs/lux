"""The invisible tag closes table cells and touches no other markdown."""

from __future__ import annotations

import pytest

from punt_lux.display.markdown_cell_ends import CellEnds

_M = "<lux-cell-end></lux-cell-end>"
_HEAD = "| h |\n|---|\n"
_MARKED_HEAD = f"| h{_M} |\n|---|\n"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("| a | b |", f"| a{_M} | b{_M} |"),
        ("a | b", f"a{_M} | b{_M}"),
        ("| `x|y` | b |", f"| `x|y`{_M} | b{_M} |"),
        (r"| x\|y |", rf"| x\|y{_M} |"),
        ("| [[page|name]] |", f"| [[page|name]]{_M} |"),
    ],
)
def test_each_cell_of_a_row_is_closed(source: str, expected: str) -> None:
    # A body row: the parser reads it whatever its own count of cells.
    text = f"| h | i |\n|---|---|\n{source}\n"

    assert CellEnds(math=False).marked(text).split("\n")[2] == expected


def test_a_pipe_inside_a_formula_is_left_in_it() -> None:
    marked = CellEnds(math=True).marked(_HEAD + "| $a|b$ |\n")

    assert marked == _MARKED_HEAD + f"| $a|b${_M} |\n"


@pytest.mark.parametrize(
    "quoted",
    ["> ", "- "],
    ids=["quote", "list"],
)
def test_a_table_in_a_quote_or_list_is_marked(quoted: str) -> None:
    indent = quoted if quoted == "> " else "  "
    text = f"{quoted}| h |\n{indent}|---|\n{indent}| a |\n"

    assert CellEnds(math=False).marked(text).count(_M) == 2


@pytest.mark.parametrize(
    "source",
    [
        "```\n| h |\n|---|\n| a |\n```\n",
        "    | h |\n    |---|\n    | a |\n",
        "a | b in prose\n",
    ],
    ids=["fenced", "indented", "prose"],
)
def test_text_that_is_not_a_table_is_left_as_written(source: str) -> None:
    assert CellEnds(math=False).marked(source) == source
