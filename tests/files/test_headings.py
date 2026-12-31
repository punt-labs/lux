"""The heading at or above a line, spelled as the Display spells it."""

from __future__ import annotations

import pytest

from punt_lux_files.headings import MarkdownHeadings

_DOC = """# Guide
intro
## Rooms
words
```sh
# not a heading
```
~~~~
~~~
## also not
~~~~
    # indented code
<!--
## commented
-->
Terminals
---
words
"""


@pytest.mark.parametrize(
    ("line", "slug", "found_on"),
    [
        (1, "guide", 1),
        (2, "guide", 1),
        (3, "rooms", 3),
        (6, "rooms", 3),
        (10, "rooms", 3),
        (15, "rooms", 3),
        (16, "terminals", 16),
        (500, "terminals", 16),
    ],
)
def test_the_nearest_heading_at_or_above(line: int, slug: str, found_on: int) -> None:
    heading = MarkdownHeadings.of(_DOC).at_or_above(line)

    assert heading is not None
    assert (heading.slug, heading.line) == (slug, found_on)


_QUOTED_FENCE = """# Guide
> [!NOTE]
> ```sh
> - ```
> make
> ```

## Setup
words

## Setup
"""


@pytest.mark.parametrize(
    ("line", "slug", "found_on"), [(9, "setup", 8), (11, "setup-1", 11)]
)
def test_a_quoted_fence_ends_with_its_own_closing_line(
    line: int, slug: str, found_on: int
) -> None:
    heading = MarkdownHeadings.of(_QUOTED_FENCE).at_or_above(line)

    assert heading is not None
    assert (heading.slug, heading.line) == (slug, found_on)


def test_no_heading_above_is_none() -> None:
    assert MarkdownHeadings.of("words\n\n# Later\n").at_or_above(2) is None


@pytest.mark.parametrize(
    "content", ["- item\n---\n", "> quoted\n---\n", "| a |\n|---|\n", "\n---\n"]
)
def test_a_rule_or_a_table_is_no_heading(content: str) -> None:
    assert MarkdownHeadings.of(content).at_or_above(9) is None


_SKILL = """---
name: x
description: y
---

words
# Real
"""


@pytest.mark.parametrize("line", [1, 2, 4, 6])
def test_front_matter_holds_no_heading_to_open_at(line: int) -> None:
    assert MarkdownHeadings.of(_SKILL).at_or_above(line) is None


def test_a_heading_after_front_matter_is_found() -> None:
    heading = MarkdownHeadings.of(_SKILL).at_or_above(7)

    assert heading is not None
    assert (heading.slug, heading.line) == ("real", 7)


def test_a_rule_that_starts_a_text_opens_no_front_matter() -> None:
    heading = MarkdownHeadings.of("---\n\n# Title\n\n---\n").at_or_above(4)

    assert heading is not None
    assert heading.slug == "title"


@pytest.mark.parametrize(
    ("content", "slug"),
    [
        ("## Cost $5 and $6\n", "cost-5-and-6"),
        ("## The mcp__lux__ping tool\n", "the-mcp__lux__ping-tool"),
        ("A title over\ntwo lines\n---\n", "a-title-overtwo-lines"),
    ],
)
def test_a_slug_is_spelled_as_the_page_spells_it(content: str, slug: str) -> None:
    assert [heading.slug for heading in MarkdownHeadings.of(content)] == [slug]
