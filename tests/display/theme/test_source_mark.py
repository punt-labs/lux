"""The title bar reads only the current Hub attribution."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import imgui

from punt_lux.display.menus.frame_info_popup import FrameInfoPopup
from punt_lux.display.menus.glyph_canvas import GlyphCanvas
from punt_lux.display.theme.source_mark import SourceMark
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.frame_provenance import FrameProvenance
from tests.display.test_glyph_set import _frame

if TYPE_CHECKING:
    import pytest


def _scene(source: FrameProvenance) -> SceneMessage:
    message = SceneMessage(
        "s", [], "f1", title="Passive publication", frame_provenance=source
    )
    return SceneMessage.from_dict(message.to_dict())


def test_same_title_and_reused_id_read_only_the_current_publication() -> None:
    frame = _frame({})
    popup = FrameInfoPopup(lambda _id, _hub: frame)
    frame.scenes["s"] = _scene(
        FrameProvenance(host="okinos", client="Alice", project="lux", passive=False)
    )
    assert GlyphCanvas.over(object(), popup, frame).source.label == (
        "Frame source\nHost: okinos\nClient: Alice\nProject: lux"
    )
    frame.scenes["s"] = _scene(
        FrameProvenance(host="pembroke", client="cron", passive=True)
    )
    assert GlyphCanvas.over(object(), popup, frame).source.label == (
        "Frame source\nHost: pembroke\nClient: cron\nPassive publication"
    )
    frame.scenes["s"] = SceneMessage("s", [], "f1", title="Host: fake")
    assert not GlyphCanvas.over(object(), popup, frame).source.label


def test_tab_and_hover_share_a_label_and_escape_dismisses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(640, 480)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    labels: list[str] = []
    monkeypatch.setattr(imgui, "text_unformatted", labels.append)
    mark = SourceMark("Frame source\nHost: okinos\nClient: Alice")

    def paint() -> list[str]:
        labels.clear()
        imgui.new_frame()
        imgui.set_next_window_pos((20, 20))
        imgui.set_next_window_size((240, 150))
        imgui.begin("Tests###one")
        pos = imgui.get_cursor_screen_pos()
        mark.paint(imgui, imgui.ImVec2(110, 21), imgui.ImVec2(126, 37))
        after = imgui.get_cursor_screen_pos()
        imgui.end()
        imgui.render()
        assert (pos.x, pos.y) == (after.x, after.y)
        return labels.copy()

    try:
        assert paint() == []
        io.add_mouse_pos_event(118, 29)
        assert paint() == [mark.label]
        io.add_mouse_pos_event(160, 100)
        assert paint() == []
        io.add_key_event(imgui.Key.tab, True)
        paint()
        io.add_key_event(imgui.Key.tab, False)
        assert paint() == [mark.label]
        io.add_key_event(imgui.Key.escape, True)
        assert paint() == []
    finally:
        imgui.destroy_context(context)
