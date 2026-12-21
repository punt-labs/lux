"""A frame around a markdown document has no scrollbar of its own."""

from __future__ import annotations

from imgui_bundle import imgui

from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.replica.frame import Frame
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownDocument
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.identity import HubId

_STILL = (
    imgui.WindowFlags_.no_scrollbar.value
    | imgui.WindowFlags_.no_scroll_with_mouse.value
)


def _frame(elem: MarkdownElement) -> Frame:
    scene = SceneMessage(id="s1", elements=[elem], frame_id="f1")
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={"s1": scene},
        scene_order=["s1"],
        initial_size=None,
        generation=FrameGeneration.never_shown(),
    )


def test_a_document_frame_neither_shows_nor_wheel_scrolls() -> None:
    document = MarkdownElement(
        id="d", content="# A", features=MarkdownFeatures(document=MarkdownDocument())
    )
    assert FramePresentation.flags(_frame(document), imgui) == _STILL


def test_plain_markdown_keeps_the_frames_own_scrolling() -> None:
    assert (
        FramePresentation.flags(_frame(MarkdownElement(id="m", content="# A")), imgui)
        == 0
    )
