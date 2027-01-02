"""Check the stack walk skips collapsed scenes and section labels show whole titles.

The outer scene walk in stack layout already gates every per-scene render
cost — element painting, the widget-state swap, the paint-clock stamp, the
geometry scene entry — behind the same ``collapsing_header`` return that
gates the section body: a closed header skips ``_render_framed_scene``
entirely, so ``elem.render()`` never fires for it. These tests lock that
property in against regression.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display import RenderLoop
from punt_lux.display.replica.frame import Frame
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.identity import HubId


class FakeStackImgui:
    """A ``collapsing_header`` stand-in whose open/closed state the test drives."""

    def __init__(self, open_scene_ids: set[str]) -> None:
        self._open_scene_ids = open_scene_ids
        self.requested: list[bool] = []

    def set_next_item_open(self, expanded: bool) -> None:
        self.requested.append(expanded)

    def is_item_toggled_open(self) -> bool:
        return True

    def collapsing_header(self, label: str, *, flags: int = 0) -> bool:
        _ = flags
        scene_id = label.rsplit("##", 1)[1]
        return scene_id in self._open_scene_ids

    def push_id(self, scene_id: str) -> None:
        _ = scene_id

    def pop_id(self) -> None:
        pass


def _make_server() -> RenderLoop:
    return RenderLoop("/tmp/test-lux-frame-stack.sock")


def _stack_frame(scene_ids: list[str]) -> tuple[Frame, dict[str, MagicMock]]:
    elements = {scene_id: MagicMock(id=f"{scene_id}-elem") for scene_id in scene_ids}
    scenes = {
        scene_id: SceneMessage(
            id=scene_id, elements=[elements[scene_id]], frame_id="f1"
        )
        for scene_id in scene_ids
    }
    frame = Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="Stack",
        owner_fds=set(),
        scenes=scenes,
        scene_order=list(scene_ids),
        layout="stack",
        generation=FrameGeneration.never_shown(),
    )
    return frame, elements


class TestStackLayoutOuterWalk:
    def test_three_collapsed_scenes_render_nothing(self) -> None:
        server = _make_server()
        frame, elements = _stack_frame(["s1", "s2", "s3"])

        server._body.render_stack(frame, FakeStackImgui(open_scene_ids=set()))

        for elem in elements.values():
            elem.render.assert_not_called()

    def test_opening_one_exposes_it_on_the_next_frame(self) -> None:
        server = _make_server()
        frame, elements = _stack_frame(["s1", "s2", "s3"])
        server._body.render_stack(frame, FakeStackImgui(open_scene_ids=set()))

        ui = FakeStackImgui(open_scene_ids={"s2"})
        server._body.render_stack(frame, ui)
        assert ui.requested == [False, False, False]
        elements["s1"].render.assert_not_called()
        elements["s2"].render.assert_called_once()
        elements["s3"].render.assert_not_called()

    def test_toggling_closed_again_stops_rendering_it(self) -> None:
        server = _make_server()
        frame, elements = _stack_frame(["s1", "s2", "s3"])
        server._body.render_stack(frame, FakeStackImgui(open_scene_ids={"s2"}))
        elements["s2"].render.assert_called_once()

        server._body.render_stack(frame, FakeStackImgui(open_scene_ids=set()))

        elements["s2"].render.assert_called_once()  # unchanged — no second call


class _LabelRecorder(FakeStackImgui):
    """Record tab and header labels; every section reports itself closed."""

    def __init__(self) -> None:
        super().__init__(open_scene_ids=set())
        self.labels: list[str] = []

    def begin_tab_bar(self, _label: str) -> bool:
        return True

    def begin_tab_item(self, label: str, _closable: bool) -> tuple[bool, bool]:
        self.labels.append(label)
        return False, True

    def end_tab_bar(self) -> None:
        pass

    def collapsing_header(self, label: str, *, flags: int = 0) -> bool:
        self.labels.append(label)
        return super().collapsing_header(label, flags=flags)

    @property
    def shown(self) -> list[str]:
        """What ImGui draws for each label, without the guard's zero widths."""
        return [
            label.split("##", 1)[0].replace(chr(0x200B), "") for label in self.labels
        ]


def _titled_frame(titles: list[str]) -> Frame:
    scene_ids = [f"s{number}" for number, _ in enumerate(titles)]
    frame, _ = _stack_frame(scene_ids)
    for scene_id, title in zip(scene_ids, titles, strict=True):
        frame.scenes[scene_id] = SceneMessage(
            id=scene_id, elements=[], frame_id="f1", title=title
        )
    return frame


class TestSceneTitleCarryingImGuiIdSyntax:
    """Dear ImGui hides all of a label after ``##``; a scene title may hold one."""

    @pytest.mark.parametrize("title", ["notes ## draft", "a ### b", "c#"])
    def test_a_tab_shows_the_whole_title(self, title: str) -> None:
        imgui = _LabelRecorder()

        _make_server()._body.render_tabs(_titled_frame([title, "other"]), imgui)

        assert imgui.shown == [title, "other"]

    @pytest.mark.parametrize("title", ["notes ## draft", "a ### b", "c#"])
    def test_a_stacked_header_shows_the_whole_title(self, title: str) -> None:
        imgui = _LabelRecorder()

        _make_server()._body.render_stack(_titled_frame([title, "other"]), imgui)

        assert imgui.shown == [title, "other"]

    def test_scenes_sharing_a_title_keep_separate_ids(self) -> None:
        imgui = _LabelRecorder()
        frame = _titled_frame(["notes ## draft", "notes ## draft"])

        _make_server()._body.render_tabs(frame, imgui)

        assert len(set(imgui.labels)) == 2
