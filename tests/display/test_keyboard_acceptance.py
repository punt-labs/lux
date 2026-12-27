"""KeyboardAcceptance: which frames take typed keys, decided from element kinds."""

from __future__ import annotations

import pytest

from punt_lux.display.keyboard_acceptance import KeyboardAcceptance
from punt_lux.display.replica.frame import Frame
from punt_lux.wire.model import (
    ButtonElement,
    Element,
    GroupElement,
    SceneMessage,
    TextElement,
)
from punt_lux.wire.model.elements.abc_kind_names import AbcKindNames
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_id import HubId


def _scene(*elements: Element) -> SceneMessage:
    return SceneMessage(id="s", elements=list(elements), frame_id="f")


def test_the_table_decides_every_migrated_kind() -> None:
    assert set(KeyboardAcceptance.BY_KIND) == AbcKindNames.MIGRATED_ABC_KINDS


@pytest.mark.parametrize("kind", ["terminal", "input_text", "input_number"])
def test_text_taking_kinds_accept(kind: str) -> None:
    assert KeyboardAcceptance.accepts_kind(kind)


@pytest.mark.parametrize(
    "kind", ["button", "markdown", "plot", "table", "text", "combo"]
)
def test_other_kinds_decline(kind: str) -> None:
    assert not KeyboardAcceptance.accepts_kind(kind)


def test_an_unknown_kind_is_refused_loudly() -> None:
    with pytest.raises(KeyError):
        KeyboardAcceptance.accepts_kind("holodeck")


def test_a_scene_with_a_terminal_accepts() -> None:
    scene = _scene(TerminalElement(id="t", session="s"))
    assert KeyboardAcceptance().accepts_scenes([scene])


def test_a_scene_of_buttons_and_text_declines() -> None:
    scene = _scene(ButtonElement(id="b", label="go"), TextElement(id="x", content="hi"))
    assert not KeyboardAcceptance().accepts_scenes([scene])


def test_a_markdown_page_declines() -> None:
    assert not KeyboardAcceptance().accepts_scenes(
        [_scene(MarkdownElement(id="m", content="x"))]
    )


def test_a_terminal_inside_a_group_is_found() -> None:
    group = GroupElement(id="g", children=[TerminalElement(id="t", session="s")])
    assert KeyboardAcceptance().accepts_scenes([_scene(group)])


def test_an_empty_frame_declines() -> None:
    assert not KeyboardAcceptance().accepts_scenes([])


def test_a_frame_accepts_when_any_of_its_scenes_does() -> None:
    frame = Frame(
        hub=HubId.stub(),
        frame_id="f",
        title="F",
        owner_fds=set(),
        scene_order=["a", "b"],
        generation=FrameGeneration.never_shown(),
        scenes={
            "a": _scene(TextElement(id="x", content="hi")),
            "b": _scene(TerminalElement(id="t", session="s")),
        },
    )
    assert KeyboardAcceptance().accepts_frame(frame)
