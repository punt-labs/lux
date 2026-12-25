"""ImGuiModalRenderer asks the popup arbiter, floors its width, and reports a dismissal.

Open, dismiss, Escape, displacement and rename run through real ImGui in
``tests/display/test_popup_lifecycle_real_imgui.py``. What only a unit test can
pin is here: the arbiter is asked with the right popup name and visibility, the
width floor is issued before the popup is created, and the report the arbiter
fires sends exactly one ``ModalClosed`` through the element's handler registry.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import pytest

from punt_lux.display.geometry_capture import GeometryCapture
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.modal import ImGuiModalRenderer
from punt_lux.display.renderers.imgui.popup_arbiter import PopupArbiter
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.display.theme.drop_shadow import DropShadow
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from tests.display.imgui_doubles import FloatBorderCalls
from tests.render.imgui_metrics_double import imgui_with_metrics


@pytest.fixture(autouse=True)
def _no_shadow(monkeypatch: pytest.MonkeyPatch) -> None:
    """The shadow is painted on a real window; the real-ImGui tests pin it."""
    monkeypatch.setattr(DropShadow, "paint", _paint_nothing)


def _paint_nothing(_shadow: DropShadow) -> None: ...


class _FakeImgui(FloatBorderCalls):
    """Record the order of the ImGui calls the adapter makes."""

    StyleVar_ = MagicMock()
    Col_ = MagicMock()

    FLT_MAX = 3.4028234663852886e38
    Key = SimpleNamespace(escape=526)

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.size_constraints: list[tuple[float, float]] = []
        self.popup_begins: list[str] = []

    def set_next_window_size_constraints(
        self, size_min: tuple[float, float], _size_max: tuple[float, float]
    ) -> None:
        self.calls.append("set_next_window_size_constraints")
        self.size_constraints.append(size_min)

    def begin_popup_modal(self, popup_id: str, _closable: bool) -> tuple[bool, bool]:
        self.calls.append("begin_popup_modal")
        self.popup_begins.append(popup_id)
        return (True, True)

    def end_popup(self) -> None:
        self.calls.append("end_popup")


def _arbiter(*, admits: bool = True) -> MagicMock:
    arbiter = MagicMock(spec=PopupArbiter)
    arbiter.admit.return_value = admits
    return arbiter


def _factory(popups: MagicMock) -> ImGuiRendererFactory:
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(TableStates()),
        popups=PopupLedger(),
        texture_cache=TextureCache(),
        emit=lambda _msg: None,
        markdown_host=MarkdownHost.detached(),
    )
    factory._popups = cast("PopupArbiter", popups)
    return factory


def _patch(monkeypatch: pytest.MonkeyPatch) -> _FakeImgui:
    fake = _FakeImgui()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.modal.imgui", fake)
    monkeypatch.setattr(
        "punt_lux.display.renderers.imgui.title_bar_width.imgui", imgui_with_metrics()
    )

    def record_window(_self: object, _element_id: str, _kind: str) -> None: ...

    monkeypatch.setattr(GeometryCapture, "record_window", record_window)
    return fake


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

    ImGuiModalRenderer(ModalElement(id="m", open=True), _factory(_arbiter())).begin()

    assert imgui.size_constraints == [(320.0, 0.0)]  # min width floor, height auto
    assert imgui.calls.index("set_next_window_size_constraints") < imgui.calls.index(
        "begin_popup_modal"
    )


def test_a_popup_the_arbiter_refuses_is_not_begun(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = _patch(monkeypatch)

    visible = ImGuiModalRenderer(
        ModalElement(id="m", open=True), _factory(_arbiter(admits=False))
    ).begin()

    assert visible is False
    assert imgui.calls == []


def test_the_arbiter_is_asked_with_the_popup_name_and_the_modals_openness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch(monkeypatch)
    popups = _arbiter()

    ImGuiModalRenderer(
        ModalElement(id="m", title="Confirm", open=False), _factory(popups)
    ).begin()

    assert popups.admit.call_args.args == ("m", "Confirm###m")
    assert popups.admit.call_args.kwargs["is_shown"] is False


def test_default_title_falls_back_to_id(monkeypatch: pytest.MonkeyPatch) -> None:
    imgui = _patch(monkeypatch)

    ImGuiModalRenderer(ModalElement(id="m", open=True), _factory(_arbiter())).begin()

    assert imgui.popup_begins == ["m###m"]


_SCENE = HubScopedKey(HubId("hub.example.com", 4242), "s1")


def _report_of(modal: ModalElement) -> tuple[MagicMock, list[ModalClosed]]:
    """Begin ``modal`` and return its arbiter and the ModalClosed events it fires."""
    popups = _arbiter()
    seen: list[ModalClosed] = []
    modal.add_handler(ModalClosed, seen.append)
    ImGuiModalRenderer(modal, _factory(popups)).begin()
    return popups, seen


def test_the_report_fires_one_modal_closed_for_the_element(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch(monkeypatch)
    popups, seen = _report_of(ModalElement(id="m", title="Confirm", open=True))

    popups.admit.call_args.kwargs["report"](_SCENE)

    assert [event.element_id for event in seen] == ["m"]
    assert [(e.scene_id, e.hub_token) for e in seen] == [("s1", _SCENE.hub.wire_token)]


def test_the_report_of_a_modal_already_closed_on_the_hub_fires_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch(monkeypatch)
    popups, seen = _report_of(ModalElement(id="m", open=False))

    popups.admit.call_args.kwargs["report"](_SCENE)

    assert seen == []
