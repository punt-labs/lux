"""The invisible tag closes table cells and touches no other markdown."""

from __future__ import annotations

import time
from itertools import count

import pytest

from punt_lux.display.markdown_cell_ends import CellEnds

_M = "<lux-cell-end></lux-cell-end>"
_HEAD = "| h |\n|---|\n"
_MARKED_HEAD = f"| h{_M} |\n|---|\n"


def _runs_row(mark: str, length: int) -> str:
    """Return a row of ``length`` whose runs of ``mark`` never repeat a size."""
    row = "| "
    for size in count(1):
        if len(row) >= length:
            break
        row += mark * size + " "
    return row[: length - 1] + "|"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("| a | b |", f"| a{_M} | b{_M} |"),
        ("a | b", f"a{_M} | b{_M}"),
        ("| `x|y` | b |", f"| `x|y`{_M} | b{_M} |"),
        (r"| x\|y |", rf"| x\|y{_M} |"),
        ("| [[page|name]] |", f"| [[page|name]]{_M} |"),
        ("| [[a|b]] | c |", f"| [[a|b]]{_M} | c{_M} |"),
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


def test_a_row_past_the_length_limit_is_left_as_written() -> None:
    row = "| " + "a" * 10_000 + " |\n"

    assert CellEnds(math=False).marked(_HEAD + row) == _MARKED_HEAD + row


@pytest.mark.slow
@pytest.mark.parametrize(
    "rows",
    [
        "| " + "[[a " * 20_000 + "|\n",
        (_runs_row("`", 9_900) + "\n") * 200,
        (_runs_row("$", 9_900) + "\n") * 200,
        ("|" * 9_900 + "\n") * 200,
    ],
    ids=["unclosed-links", "backtick-runs", "dollar-runs", "pipes"],
)
def test_a_crafted_table_does_not_stall_the_painting_thread(rows: str) -> None:
    start = time.perf_counter()

    CellEnds(math=True).marked(_HEAD + rows)

    assert time.perf_counter() - start < 2.0
