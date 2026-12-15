"""A tree node's colour is refused at the wire boundary unless it is strict hex."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements.tree_node import TreeNode


def _decode(color: object) -> tuple[TreeNode, ...]:
    return TreeNode.decode_all([{"label": "n", "color": color}], "nodes")


@pytest.mark.parametrize("color", ["#FF0000", "#ff0000", "#FF000080", ""])
def test_a_well_formed_colour_is_accepted(color: str) -> None:
    assert _decode(color)[0].color == color


@pytest.mark.parametrize(
    "color",
    ["#FF+F00", "#-F0000", " #FF0000", "#FF0000 ", "#FF 000", "#FF0000\n", "#FF_000"],
    ids=["plus", "minus", "lead-space", "trail-space", "mid-space", "newline", "under"],
)
def test_a_signed_or_padded_colour_is_refused_naming_the_node(color: str) -> None:
    with pytest.raises(ValueError, match=r"nodes\[0\]\.color"):
        _decode(color)
