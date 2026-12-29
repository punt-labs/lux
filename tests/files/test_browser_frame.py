"""Where the open file's path sits among the frame's buttons."""

from __future__ import annotations

from typing import cast

import pytest

from punt_lux.wire.model.elements.text import TextElement
from punt_lux_files.browser_frame import BrowserFrame


def _ids_in(group: str, *, can_remove: bool) -> list[str]:
    frame = BrowserFrame(
        scene_id="files-x",
        nodes=(),
        selected="",
        listing_problem="",
        path="liner notes.txt",
        refusal="",
        page=TextElement(id="page", content="notes"),
        can_back=False,
        can_forward=False,
        can_remove=can_remove,
    )
    pending = list(frame.elements())
    while pending:
        element = pending.pop()
        children = cast("list[dict[str, object]]", element.get("children", []))
        if element["id"] == group:
            return [str(child["id"]) for child in children]
        pending += children
    raise AssertionError(group)


def test_the_path_follows_two_buttons_on_their_line() -> None:
    assert _ids_in("nav", can_remove=False) == ["back", "forward", "path"]


@pytest.mark.parametrize(
    ("group", "ids"),
    [
        ("nav", ["back", "forward", "remove"]),
        ("side", ["nav", "path", "page"]),
    ],
)
def test_with_remove_the_path_has_its_own_line(group: str, ids: list[str]) -> None:
    assert _ids_in(group, can_remove=True) == ids
