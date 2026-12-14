"""A modal paints, and another popup taking its place is not a user dismiss.

Driven through a REAL headless ImGui context and the production
``RenderLoop._render_scene``, because the defect lives in ImGui's one-popup-per-
level rule, which a faked ImGui cannot show. ImGui keeps one open popup per
stack level: opening another popup closes the first, and ``begin_popup_modal``
then reports it not visible. The modal adapter read that as the user's ✕ and
sent ``ModalClosed``, so the Hub removed a modal nobody closed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display import RenderLoop
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.elements.dialog import DialogElement
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Iterator

_DISPLAY = (1000.0, 800.0)
# A real Hub id, as production passes: the Display keys a scene's widget state by
# (hub, scene), so a stub Hub id would hide a lookup that forgets the Hub.
_HUB = HubId("hub.example.com", 4242)
_FOREIGN = "foreign_popup"
_MODAL_WINDOW = "Notice###m1"


@final
class _Display:
    """A production ``RenderLoop`` painting into a real ImGui context."""

    _server: RenderLoop
    _foreign_open: bool
    _closed: list[ModalClosed]
    __slots__ = ("_closed", "_foreign_open", "_server")

    def __new__(cls, closed: list[ModalClosed]) -> Self:
        self = super().__new__(cls)
        imgui.create_context()
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.display_size = imgui.ImVec2(*_DISPLAY)
        io.config_flags |= imgui.ConfigFlags_.docking_enable.value
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        self._server = RenderLoop("/tmp/test-lux-modal-real.sock")
        self._foreign_open = False
        self._closed = closed
        return self

    def close(self) -> None:
        """Tear the ImGui context down."""
        imgui.destroy_context()

    def show_modal(self) -> None:
        """Replicate a one-modal frame, as the Hub pushes it."""
        modal = ModalElement.from_dict(
            {
                "kind": "modal",
                "id": "m1",
                "title": "Notice",
                "children": [{"kind": "text", "id": "m1t", "content": "Saved."}],
            }
        )
        msg = SceneMessage(
            id="s1",
            elements=[modal],
            frame_id="ex-modal",
            frame_owner_facts=(("Client", "lux"),),
        )
        self._server._wrap_abc_elements(msg)
        self._server._scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)

    def show_dialog(self) -> None:
        """Replicate a one-dialog frame, as the Hub pushes it."""
        dialog = DialogElement(id="dlg1", title="Question")
        msg = SceneMessage(
            id="s2",
            elements=[dialog],
            frame_id="ex-dialog",
            frame_owner_facts=(("Client", "lux"),),
        )
        self._server._wrap_abc_elements(msg)
        self._server._scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)

    def remove_scene(self, scene_id: str, frame_id: str) -> None:
        """Remove a scene the way the Hub does: an empty push for its id."""
        msg = SceneMessage(
            id=scene_id,
            elements=[],
            frame_id=frame_id,
            frame_owner_facts=(("Client", "lux"),),
        )
        self._server._scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)

    def popup_is_painted(self, name: str) -> bool:
        """Whether the popup window ``name`` was drawn in the last frame."""
        return any(
            w.name == name and w.was_active for w in imgui.get_current_context().windows
        )

    def frames(self, count: int) -> None:
        """Run ``count`` full render passes."""
        for _ in range(count):
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            self._server._render_scene()
            self._render_foreign()
            imgui.render()

    def open_foreign_popup(self) -> None:
        """Open an unrelated popup at the root ID scope, as a dialog would."""
        self._foreign_open = True
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        self._server._render_scene()
        imgui.open_popup(_FOREIGN)
        self._render_foreign()
        imgui.render()

    def close_foreign_popup(self) -> None:
        """Stop drawing the unrelated popup; ImGui drops it a frame later."""
        self._foreign_open = False

    def _render_foreign(self) -> None:
        if self._foreign_open and imgui.begin_popup_modal(_FOREIGN, True)[0]:
            imgui.dummy(imgui.ImVec2(200.0, 120.0))
            imgui.end_popup()

    @property
    def modal_is_painted(self) -> bool:
        """Whether the modal's popup window was drawn in the last frame."""
        return any(
            w.name == _MODAL_WINDOW and w.was_active
            for w in imgui.get_current_context().windows
        )


@pytest.fixture
def closed(monkeypatch: pytest.MonkeyPatch) -> list[ModalClosed]:
    """Record every ``ModalClosed`` the Display adapter fires."""
    seen: list[ModalClosed] = []
    original = ModalElement.fire

    def record(self: ModalElement, event: object) -> None:
        if isinstance(event, ModalClosed):
            seen.append(event)
        original(self, event)

    monkeypatch.setattr(ModalElement, "fire", record)
    return seen


@pytest.fixture
def display(closed: list[ModalClosed]) -> Iterator[_Display]:
    """A headless display wired to the ``closed`` recorder."""
    disp = _Display(closed)
    yield disp
    disp.close()


def test_modal_paints_on_first_render(display: _Display) -> None:
    display.show_modal()
    display.frames(3)

    assert display.modal_is_painted


def test_popup_replacing_a_painted_modal_is_not_a_dismiss(
    display: _Display, closed: list[ModalClosed]
) -> None:
    display.show_modal()
    display.frames(3)

    display.open_foreign_popup()
    display.frames(4)

    assert closed == []


def test_modal_repaints_after_the_popup_over_it_closes(
    display: _Display, closed: list[ModalClosed]
) -> None:
    display.show_modal()
    display.frames(3)
    display.open_foreign_popup()
    display.frames(3)

    display.close_foreign_popup()
    display.frames(4)

    assert display.modal_is_painted
    assert closed == []


def test_modal_shown_while_another_popup_is_open_is_not_dismissed(
    display: _Display, closed: list[ModalClosed]
) -> None:
    display.open_foreign_popup()
    display.frames(3)

    display.show_modal()
    display.frames(4)

    assert closed == []


def test_modal_shown_while_another_popup_is_open_paints_once_it_closes(
    display: _Display,
) -> None:
    display.open_foreign_popup()
    display.frames(3)
    display.show_modal()
    display.frames(3)

    display.close_foreign_popup()
    display.frames(4)

    assert display.modal_is_painted


def test_close_button_click_fires_one_modal_closed(
    display: _Display, closed: list[ModalClosed]
) -> None:
    display.show_modal()
    display.frames(4)
    window = next(
        w for w in imgui.get_current_context().windows if w.name == _MODAL_WINDOW
    )
    io = imgui.get_io()
    io.add_mouse_pos_event(window.pos.x + window.size.x - 14, window.pos.y + 10)
    display.frames(2)
    io.add_mouse_button_event(0, True)
    display.frames(2)
    io.add_mouse_button_event(0, False)
    display.frames(4)

    assert len(closed) == 1


def _click_close_button(display: _Display) -> None:
    window = next(
        w for w in imgui.get_current_context().windows if w.name == _MODAL_WINDOW
    )
    io = imgui.get_io()
    io.add_mouse_pos_event(window.pos.x + window.size.x - 14, window.pos.y + 10)
    display.frames(2)
    io.add_mouse_button_event(0, True)
    display.frames(2)
    io.add_mouse_button_event(0, False)
    display.frames(4)


def test_modal_shown_again_after_a_dismiss_paints(
    display: _Display, closed: list[ModalClosed]
) -> None:
    """A dismiss belongs to the modal it closed, not to the id it carried.

    The Hub answers a dismiss by removing the modal; a later ``scene_show`` of
    the same scene and element id is a new modal and must open.
    """
    display.show_modal()
    display.frames(4)
    _click_close_button(display)
    assert len(closed) == 1
    assert not display.modal_is_painted

    display.remove_scene("s1", "ex-modal")  # the Hub's answer to the close
    display.frames(2)
    display.show_modal()
    display.frames(4)

    assert display.modal_is_painted


def test_modal_shown_again_after_its_frame_is_removed_paints(
    display: _Display,
) -> None:
    display.show_modal()
    display.frames(4)
    assert display.popup_is_painted(_MODAL_WINDOW)

    display.remove_scene("s1", "ex-modal")
    display.frames(3)
    display.show_modal()
    display.frames(4)

    assert display.popup_is_painted(_MODAL_WINDOW)


def test_dialog_shown_again_after_its_frame_is_removed_paints(
    display: _Display,
) -> None:
    display.show_dialog()
    display.frames(4)
    assert display.popup_is_painted("Question###dlg1")

    display.remove_scene("s2", "ex-dialog")
    display.frames(3)
    display.show_dialog()
    display.frames(4)

    assert display.popup_is_painted("Question###dlg1")
