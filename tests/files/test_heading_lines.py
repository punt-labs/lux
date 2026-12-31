"""Which lines are headings, among code, quotes and list items."""

from __future__ import annotations

import pytest

from punt_lux_files.heading_lines import HeadingLines, Title


@pytest.mark.parametrize(
    ("content", "titles"),
    [
        ("> ```\n> x\n## After\n", [Title(3, "After")]),
        ("> > ~~~\n> > # code\n> ## After\n", [Title(3, "After")]),
        ("```\n> ```\n# code\n```\n# Real\n", [Title(5, "Real")]),
    ],
    ids=["quote-ends", "outer-quote", "mark-is-content"],
)
def test_a_quoted_code_block_ends_with_its_quote(
    content: str, titles: list[Title]
) -> None:
    assert list(HeadingLines(content)) == titles


@pytest.mark.parametrize(
    "content",
    [
        "- item that\n  wraps\n---\n",
        "1. item\nlazy\n---\n",
        "> quoted that\nwraps\n---\n",
        "words\n- item\n---\n",
    ],
)
def test_a_rule_under_a_wrapped_item_or_quote_is_no_heading(content: str) -> None:
    assert list(HeadingLines(content)) == []


@pytest.mark.parametrize(
    ("content", "line"),
    [
        ("- item\n\nTitle\n---\n", 3),
        ("> # q\nTitle\n---\n", 2),
        ("- item\n# H\nTitle\n---\n", 3),
    ],
)
def test_a_heading_after_an_item_or_quote_is_found(content: str, line: int) -> None:
    assert list(HeadingLines(content))[-1] == Title(line, "Title")
