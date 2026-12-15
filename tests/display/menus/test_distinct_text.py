"""DistinctText: texts compare as they read, not as they are spelled."""

from __future__ import annotations

import pytest

from punt_lux.display.menus.distinct_text import DistinctText


@pytest.mark.parametrize(
    "spelling",
    [
        "lux",
        "lu\u200bx",
        "lu\u200ex",
        "lu\u200fx",
        "lu\u2060x",
        "lux\ufeff",
        "lux\u115f",
        "lux\u3164",
        "lux\uffa0",
        "lux ",
        "lux\xa0",
        "lux\u00a0\u00a0 ",
    ],
)
def test_every_spelling_that_reads_as_lux_reads_as_lux(spelling: str) -> None:
    assert DistinctText.visible(spelling) == "lux"


def test_a_decomposed_letter_reads_as_its_composed_form() -> None:
    assert DistinctText.visible("cafe\u0301") == DistinctText.visible("caf\u00e9")


def test_a_leading_no_break_space_reads_as_a_space() -> None:
    assert DistinctText.visible("\xa0lux") == " lux"


def test_two_spellings_of_one_text_are_numbered_apart() -> None:
    text = DistinctText()

    assert (text.take("lux"), text.take("lux\u200b"), text.take("lux\xa0")) == (1, 2, 3)
