"""ImGuiModalRenderer opens the popup and routes an external close to the Hub.

The adapter under test is real, driven through a real ``ImGuiRendererFactory``
(for its ``WidgetState``); only the ImGui backend is faked at the render
boundary. Where the legacy ``ModalRenderer`` emits the ``closed`` invocation
itself, the ABC adapter fires ``ModalClosed`` through the element's handler
registry — so a capturing handler observes exactly one dismiss per external
close, and none while the popup stays open.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

from punt_lux.display.geometry_capture import GeometryCapture
from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.modal import ImGuiModalRenderer
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.elements.modal import ModalElement

if TYPE_CHECKING:
    import pytest


def _silence_geometry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub ``record_window`` — ``end`` records the popup rect through the real
    ImGui window state, which these dismiss-semantics tests fake without a GL
    frame; the real record would segfault, and none of them assert geometry."""

    def record_window(_self: object, _element_id: str, _kind: str) -> None: ...

    monkeypatch.setattr(GeometryCapture, "record_window", record_window)


def _factory() -> ImGuiRendererFactory:
    raw_dir = tempfile.mkdtemp(prefix="lux-")
    server = RenderLoop(socket_path=str(Path(raw_dir) / "display.sock"))
    factory = server._imgui_renderer_factory
    assert isinstance(factory, ImGuiRendererFactory)
    return factory


def _capturing_modal(*, open: bool) -> tuple[ModalElement, list[ModalClosed]]:
    """Return a modal whose ModalClosed fires append to the returned list."""
    modal = ModalElement(id="m", title="Confirm", open=open)
    seen: list[ModalClosed] = []
    modal.add_handler(ModalClosed, seen.append)
    return modal, seen


class _FakeImgui:
    """Stateful ImGui fake: one open popup per level, closable by the test.

    Records the calls the adapter makes so tests assert behavior, not wiring. The
    open set models ImGui's rule that opening a popup closes the one at its level.
    """

    FLT_MAX = 3.4028234663852886e38
    Key = SimpleNamespace(escape=526)

    def __init__(self) -> None:
        self.open_popup_calls: list[str] = []
        self.end_popup_calls = 0
        self.close_current_popup_calls = 0
        self.size_constraints: list[tuple[float, float]] = []
        self.calls: list[str] = []
        self.escape_pressed = False
        self.popup_begins: list[str] = []
        self._open: str | None = None

    @staticmethod
    def identity(popup_id: str) -> str:
        return popup_id.split("###", 1)[1] if "###" in popup_id else popup_id

    def user_closes(self) -> None:
        """The ✕: ImGui drops the popup and nothing replaces it."""
        self._open = None

    def foreign_popup_opens(self) -> None:
        """Another popup takes the modal's stack level."""
        self._open = "foreign"

    def set_next_window_size_constraints(
        self, size_min: tuple[float, float], _size_max: tuple[float, float]
    ) -> None:
        self.calls.append("set_next_window_size_constraints")
        self.size_constraints.append(size_min)

    def is_window_focused(self) -> bool:
        return True

    def is_key_pressed(self, _key: int) -> bool:
        return self.escape_pressed

    def close_current_popup(self) -> None:
        self.close_current_popup_calls += 1
        self._open = None

    def is_popup_open(self, popup_id: str, flags: int = 0) -> bool:
        if flags:
            return self._open is not None
        return self._open == self.identity(popup_id)

    def open_popup(self, popup_id: str) -> None:
        self.open_popup_calls.append(popup_id)
        self._open = self.identity(popup_id)

    def begin_popup_modal(self, popup_id: str, _closable: bool) -> tuple[bool, bool]:
        self.calls.append("begin_popup_modal")
        self.popup_begins.append(popup_id)
        is_open = self._open == self.identity(popup_id)
        return (is_open, is_open)

    def end_popup(self) -> None:
        self.end_popup_calls += 1


def _patch(monkeypatch: pytest.MonkeyPatch) -> _FakeImgui:
    fake = _FakeImgui()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.modal.imgui", fake)
    _silence_geometry(monkeypatch)
    return fake


def _frame(modal: ModalElement, factory: ImGuiRendererFactory) -> bool:
    """Render one frame of ``modal`` and return whether it was visible."""
    renderer = ImGuiModalRenderer(modal, factory)
    visible = renderer.begin()
    renderer.end(opened=visible)
    return visible


def test_open_frame_opens_popup(monkeypatch: pytest.MonkeyPatch) -> None:
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()

    visible = _frame(modal, factory)

    assert visible is True
    assert imgui.open_popup_calls == ["Confirm###m"]
    assert imgui.end_popup_calls == 1
    assert factory.widget_state.get("m__open") == 1
    assert seen == []


def test_seeds_minimum_width_before_opening_the_popup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The adapter floors the popup width before ``begin_popup_modal``.

    Without a size seed ImGui auto-sizes the modal to its minimal content width
    and the ABC text renderer's work-rect wrapping collapses it to a needle. The
    constraint (min width, unbounded max) must be issued before the popup is
    created, or ImGui has already sized it.
    """
    imgui = _patch(monkeypatch)
    modal, _ = _capturing_modal(open=True)

    ImGuiModalRenderer(modal, _factory()).begin()

    assert imgui.size_constraints == [(320.0, 0.0)]  # min width floor, height auto
    assert imgui.calls.index("set_next_window_size_constraints") < imgui.calls.index(
        "begin_popup_modal"
    )


def test_close_button_fires_one_modal_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The title-bar ✕ dismisses: the popup vanishes and nothing replaced it."""
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()
    _frame(modal, factory)
    assert seen == []

    imgui.user_closes()
    _frame(modal, factory)

    assert factory.widget_state.get("m__open") == 0
    assert factory.widget_state.get("m__dismissed") == 1
    assert len(seen) == 1
    assert seen[0].element_id == "m"


def test_dismissed_modal_does_not_fire_again_while_hub_catches_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()
    _frame(modal, factory)
    imgui.user_closes()

    for _ in range(3):  # the replica still reports open until the re-push lands
        _frame(modal, factory)

    assert len(seen) == 1


def test_another_popup_taking_the_level_is_not_a_dismiss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A popup that replaces the modal's ImGui level never closes the modal."""
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()
    _frame(modal, factory)

    imgui.foreign_popup_opens()
    visible = [_frame(modal, factory) for _ in range(3)]

    assert visible == [False, False, False]
    assert seen == []
    assert imgui.open_popup_calls == ["Confirm###m"]  # does not fight for the level


def test_modal_reopens_when_the_popup_over_it_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()
    _frame(modal, factory)
    imgui.foreign_popup_opens()
    _frame(modal, factory)

    imgui.user_closes()  # the foreign popup closes; the level is free
    visible = _frame(modal, factory)

    assert visible is True
    assert seen == []


def test_escape_key_dismisses(monkeypatch: pytest.MonkeyPatch) -> None:
    """Escape while the popup is focused dismisses — the adapter resolves it.

    Real ImGui does not close a modal on Escape by default; the adapter detects
    the key and routes one ModalClosed to the Hub, closing the popup.
    """
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()
    _frame(modal, factory)
    imgui.escape_pressed = True

    _frame(modal, factory)

    assert len(seen) == 1
    assert seen[0].element_id == "m"
    assert imgui.close_current_popup_calls == 1
    assert factory.widget_state.get("m__dismissed") == 1


def test_outside_click_does_not_dismiss(monkeypatch: pytest.MonkeyPatch) -> None:
    """A modal blocks outside clicks — it stays open, no ModalClosed fires.

    Popover-vs-modal semantics, chosen not missed: ImGui keeps the modal popup
    visible on an outside click and no Escape/✕ gesture occurred, so nothing
    dismisses.
    """
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()

    for _ in range(3):  # open, then two frames of background clicks
        _frame(modal, factory)

    assert seen == []
    assert imgui.close_current_popup_calls == 0
    assert factory.widget_state.get("m__open") == 1  # still open


def test_closed_modal_does_not_open(monkeypatch: pytest.MonkeyPatch) -> None:
    imgui = _patch(monkeypatch)
    modal, seen = _capturing_modal(open=False)

    visible = _frame(modal, _factory())

    assert visible is False
    assert imgui.open_popup_calls == []
    assert seen == []


def test_default_title_falls_back_to_id(monkeypatch: pytest.MonkeyPatch) -> None:
    imgui = _patch(monkeypatch)
    modal = ModalElement(id="m", open=True)

    ImGuiModalRenderer(modal, _factory()).begin()

    assert imgui.popup_begins == ["m###m"]


def test_title_change_on_open_modal_does_not_dismiss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Renaming an open modal keeps it open — no spurious ModalClosed.

    The ``###`` identity pins the popup to the element id, so a ``_set_title``
    patch (or a re-push under a new title) does not re-hash the popup and make
    ImGui report it closed. Under the old ``##`` identity this test fires a
    ModalClosed — the exact dismiss-on-rename bug.
    """
    _patch(monkeypatch)
    modal, seen = _capturing_modal(open=True)
    factory = _factory()

    # Frame 1: open the modal.
    first = ImGuiModalRenderer(modal, factory)
    first.end(opened=first.begin())
    assert seen == []
    assert factory.widget_state.get("m__open") == 1

    # Frame 2: rename the still-open modal via the patch path, then re-render.
    modal.apply_patch({"title": "Renamed"})
    second = ImGuiModalRenderer(modal, factory)
    second.end(opened=second.begin())

    assert seen == []  # not dismissed by the rename
    assert factory.widget_state.get("m__open") == 1  # still latched open
    assert factory.widget_state.get("m__dismissed") in (None, 0)
