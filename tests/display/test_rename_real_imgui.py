"""A new title changes only the words shown: real ImGui keeps the frame's state.

ImGui stores a window's place, a tab's order and a section's fold under an ID it
hashes from the label. These tests rename through the production ``RenderLoop``
and read the state back from ImGui.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.wire.model import SceneMessage, TextElement
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.replica.frame import Frame
    from punt_lux.wire.model.identity import HubId

_PLACE = (420.0, 310.0)
_SIZE = (360.0, 240.0)


@final
class _Renamer:
    """A display whose frames and scenes are shown again under new titles."""

    popups: RealImguiPopups
    tab_left: dict[str, float]
    unfolded: dict[str, bool]

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        self.popups = RealImguiPopups(monkeypatch)
        self.tab_left = {}
        self.unfolded = {}
        self._watch_sections(monkeypatch)
        return self

    def _watch_sections(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Record where each tab is and whether each header is open, by title."""
        begin_tab, header = imgui.begin_tab_item, imgui.collapsing_header

        def watched_tab(label: str, *args: Any) -> object:
            result = begin_tab(label, *args)
            self.tab_left[self._shown(label)] = imgui.get_item_rect_min().x
            return result

        def watched_header(label: str, **kwargs: Any) -> object:
            is_open = header(label, **kwargs)
            self.unfolded[self._shown(label)] = bool(is_open)
            return is_open

        monkeypatch.setattr(imgui, "begin_tab_item", watched_tab)
        monkeypatch.setattr(imgui, "collapsing_header", watched_header)

    @staticmethod
    def _shown(label: str) -> str:
        return label.split("##", 1)[0]

    def show(
        self,
        frame: str,
        *,
        title: str,
        scene: str = "only",
        scene_title: str = "Notes",
        layout: Literal["tab", "stack"] | None = None,
        flags: dict[str, bool] | None = None,
    ) -> None:
        """Show ``scene`` in ``frame`` as the Hub does, then let it settle."""
        msg = SceneMessage(
            id=f"{frame}-{scene}",
            title=scene_title,
            elements=[TextElement(id=f"{frame}-{scene}-text", content="x")],
            frame_id=frame,
            frame_title=title,
            frame_size=(300, 200),
            frame_flags=flags,
            frame_layout=layout,
        )
        server = self.popups._server
        server._wrap_abc_elements(msg)
        server._scenes.handle_framed_scene(msg, owner_fd=1, hub=self._hub)
        self.tab_left.clear()
        self.unfolded.clear()
        self.popups.frames(4)

    @property
    def _hub(self) -> HubId:
        return self.popups.key("any").hub

    def frame(self, frame: str) -> Frame:
        """Return the replica of ``frame``."""
        frames = self.popups._server._scenes.on_screen_frames()
        return next(f for f in frames if f.frame_id == frame)

    def label(self, frame: str) -> str:
        """Return the label the display gives ImGui for ``frame``."""
        return self.popups._server._addressing.frame_window_label(self.frame(frame))

    def window(self, frame: str) -> imgui.internal.Window:
        """Return the window ImGui has for the label ``frame`` has now."""
        window = imgui.internal.find_window_by_name(self.label(frame))
        assert window is not None
        return window

    def arrange(self, frame: str) -> None:
        """Move and size ``frame``'s window, as the user would."""
        name = self.label(frame)
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_window_pos(name, imgui.ImVec2(*_PLACE))
        imgui.set_window_size(name, imgui.ImVec2(*_SIZE))
        self.popups._server._render_scene()
        imgui.render()
        self.popups.frames(3)

    def click_line(self, frame: str, x: float) -> None:
        """Click the first line of ``frame``'s content at screen ``x``."""
        window = self.window(frame)
        line = window.inner_rect.min.y + imgui.get_style().window_padding.y + 6.0
        self.popups.click_in(frame, dx=x - window.pos.x, dy=line - window.pos.y)


@pytest.fixture
def renamer(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Renamer]:
    display = _Renamer(monkeypatch)
    yield display
    display.popups.destroy()


def test_a_renamed_frame_keeps_its_place_and_size(renamer: _Renamer) -> None:
    renamer.popups.untile()
    renamer.show("deploys", title="Deploys")
    renamer.arrange("deploys")
    before = renamer.window("deploys").id_

    renamer.show("deploys", title="Deploys (41)")

    window = renamer.window("deploys")
    assert (window.pos.x, window.pos.y) == _PLACE
    assert (window.size.x, window.size.y) == _SIZE
    assert window.id_ == before


def test_a_collapsed_window_stays_collapsed_under_a_new_title(
    renamer: _Renamer,
) -> None:
    """Fold it in ImGui alone: a fold through the frame's own arrow docks it."""
    renamer.popups.untile()
    renamer.show("deploys", title="Deploys")
    old = renamer.label("deploys")
    renamer.show("deploys", title="Deploys (41)")
    new = renamer.label("deploys")

    folded: list[bool] = []
    for name in (old, new):
        imgui.new_frame()
        if name == old:
            imgui.set_next_window_collapsed(True)
        imgui.begin(name)
        folded.append(imgui.is_window_collapsed())
        imgui.end()
        imgui.render()

    assert folded == [True, True]


@pytest.mark.parametrize("renamed", ["tile", "float"])
def test_renaming_beside_a_float_still_paints_both(
    renamer: _Renamer, renamed: str
) -> None:
    flags = {"tile": None, "float": {"floating": True}}
    for name in ("tile", "float"):
        renamer.show(name, title=name, flags=flags[name])

    renamer.show(renamed, title="renamed", flags=flags[renamed])

    assert renamer.window("tile").active
    assert renamer.window("float").active


def test_a_float_stays_above_a_renamed_tile_that_was_just_clicked(
    renamer: _Renamer,
) -> None:
    renamer.show("float", title="float", flags={"floating": True})
    renamer.show("tile", title="tile")
    renamer.show("tile", title="renamed")

    corner = renamer.window("tile").inner_rect.min
    renamer.click_line("tile", corner.x + 30.0)

    order = [w.id_ for w in LiveContext().windows]
    above = order.index(renamer.window("float").id_)
    assert above > order.index(renamer.window("tile").id_)


def _click_chip(renamer: _Renamer, frame: str, *, from_right: int) -> None:
    """Reach for ``frame``'s chip and click its button, counted from the right."""
    tile = renamer.window(frame)
    y = 10.0
    imgui.get_io().add_mouse_pos_event(tile.pos.x + tile.size.x - 10.0, tile.pos.y + y)
    renamer.popups.frames(3)
    chip = imgui.internal.find_window_by_name("##frame_chip")
    assert chip is not None
    assert chip.active
    x = chip.pos.x + chip.size.x - 13.0 - 26.0 * from_right
    renamer.popups.click_in(frame, dx=x - tile.pos.x, dy=y)


def _show_renamed_tiles(renamer: _Renamer) -> None:
    for name in ("first", "second"):
        renamer.show(name, title=name)
    renamer.show("first", title="renamed")


def test_the_chip_of_a_renamed_tile_opens_its_info(renamer: _Renamer) -> None:
    _show_renamed_tiles(renamer)

    _click_chip(renamer, "first", from_right=2)

    opened = renamer.popups.info_popup.open_frame
    assert opened is not None
    assert opened.frame_id == "first"


def test_the_chip_of_a_renamed_tile_hands_focus_back_to_it(
    renamer: _Renamer,
) -> None:
    _show_renamed_tiles(renamer)
    tile = renamer.window("first")
    # Press on the chip's info button; the release hands focus back at once.
    focused: list[int] = []
    focus = imgui.set_window_focus

    def watched(name: str) -> None:
        focus(name)
        nav = LiveContext()._context.nav_window
        focused.append(nav.id_)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(imgui, "set_window_focus", watched)
        _click_chip(renamer, "first", from_right=2)

    assert focused == [tile.id_]


def test_the_chip_of_a_renamed_tile_docks_that_frame(renamer: _Renamer) -> None:
    _show_renamed_tiles(renamer)

    _click_chip(renamer, "first", from_right=1)

    shown = renamer.popups._server._scenes.on_screen_frames()
    assert [f.frame_id for f in shown] == ["second"]


def _show_sections(renamer: _Renamer, layout: Literal["tab", "stack"]) -> None:
    renamer.popups.untile()
    for scene in ("first", "second"):
        renamer.show(
            "notes", title="Notes", scene=scene, scene_title=scene, layout=layout
        )


@pytest.mark.parametrize("selected", ["first", "second"])
@pytest.mark.parametrize("renamed", ["first", "second"])
def test_a_renamed_tab_keeps_its_place_and_the_selection(
    renamer: _Renamer, selected: str, renamed: str
) -> None:
    _show_sections(renamer, "tab")
    renamer.click_line("notes", renamer.tab_left[selected] + 8.0)
    assert renamer.frame("notes").active_tab == f"notes-{selected}"
    order = ["first", "second"]
    assert sorted(renamer.tab_left, key=renamer.tab_left.__getitem__) == order

    renamer.show("notes", title="Notes", scene=renamed, scene_title="new", layout="tab")

    wanted = ["new" if name == renamed else name for name in order]
    assert sorted(renamer.tab_left, key=renamer.tab_left.__getitem__) == wanted
    assert renamer.frame("notes").active_tab == f"notes-{selected}"


def test_a_renamed_section_stays_folded(renamer: _Renamer) -> None:
    _show_sections(renamer, "stack")
    renamer.click_line("notes", renamer.window("notes").pos.x + 60.0)
    assert renamer.unfolded == {"first": False, "second": True}

    renamer.show(
        "notes", title="Notes", scene="first", scene_title="new", layout="stack"
    )

    assert renamer.unfolded == {"new": False, "second": True}
