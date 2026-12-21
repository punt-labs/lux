"""A frame's contents are walked when its scenes change, not once per frame."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.wire.model import Element, GroupElement, SceneMessage, TextElement
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownDocument
from punt_lux.wire.model.elements.terminal import TerminalElement

if TYPE_CHECKING:
    import pytest


def _scene(*elements: Element) -> SceneMessage:
    return SceneMessage(id="s", elements=list(elements), frame_id="f")


def test_an_empty_frame_holds_nothing() -> None:
    contents = FrameContents([])
    assert (
        contents.holds_terminal,
        contents.holds_markdown,
        contents.holds_document,
    ) == (False, False, False)


def test_markdown_and_terminal_are_found_inside_a_group() -> None:
    group = GroupElement(
        id="g",
        children=[
            MarkdownElement(id="m", content="x"),
            TerminalElement(id="t", session="s"),
        ],
    )
    contents = FrameContents([_scene(group)])
    assert (
        contents.holds_markdown,
        contents.holds_terminal,
        contents.holds_document,
    ) == (True, True, False)


def test_a_document_is_found() -> None:
    doc = MarkdownElement(
        id="m", content="x", features=MarkdownFeatures(document=MarkdownDocument())
    )
    assert FrameContents([_scene(doc)]).holds_document


def test_the_tree_is_walked_only_when_the_scenes_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    walks: list[int] = []
    real = SceneTreeWalk.contains

    def counting(self: SceneTreeWalk, elements: Sequence[object], kind: type) -> bool:
        walks.append(1)
        return real(self, elements, kind)

    monkeypatch.setattr(SceneTreeWalk, "contains", counting)
    scene = _scene(TextElement(id="t", content="x"))
    for _ in range(5):
        assert not FrameContents([scene]).holds_markdown
    first = len(walks)
    assert FrameContents([_scene(MarkdownElement(id="m", content="x"))]).holds_markdown
    assert (first, len(walks) > first) == (2, True)
