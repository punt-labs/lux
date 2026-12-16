"""MarkdownHeaders -- the heading size ladder written into imgui_md's options."""

from __future__ import annotations

from itertools import pairwise
from typing import TYPE_CHECKING, cast

from punt_lux.display.markdown_headers import MarkdownHeaders

if TYPE_CHECKING:
    from imgui_bundle import imgui_md


class _FontOptions:
    """Stands in for imgui_md's font options: six writable factor slots."""

    def __init__(self) -> None:
        self.header_size_factors = [0.0] * 6


class _Options:
    """Stands in for ``imgui_md.MarkdownOptions`` without importing imgui."""

    def __init__(self) -> None:
        self.font_options = _FontOptions()


def test_the_ladder_is_h1_through_h6_multiples_of_the_body_size() -> None:
    assert MarkdownHeaders().size_factors == (2.0, 1.6, 1.3, 1.1, 1.05, 1.0)


def test_a_lower_level_is_never_larger_than_the_level_above() -> None:
    assert all(a >= b for a, b in pairwise(MarkdownHeaders().size_factors))


def test_apply_to_writes_each_factor_at_its_level() -> None:
    options = _Options()
    MarkdownHeaders().apply_to(cast("imgui_md.MarkdownOptions", options))
    assert tuple(options.font_options.header_size_factors) == (
        2.0,
        1.6,
        1.3,
        1.1,
        1.05,
        1.0,
    )
