"""Dialogs, modals and the frame-info popup cast the floating frames' shadow."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.menus.open_popup import OpenFrame
from punt_lux.display.theme.drop_shadow import DropShadow
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    yield popups
    popups.destroy()


@pytest.fixture
def shadowed(monkeypatch: pytest.MonkeyPatch) -> dict[int, str]:
    """Map the id of every window a shadow is painted around to its name."""
    windows: dict[int, str] = {}
    painted = DropShadow.paint

    def record(shadow: DropShadow) -> None:
        window = imgui.internal.get_current_window()
        windows[int(window.id_)] = str(window.name)
        painted(shadow)

    monkeypatch.setattr(DropShadow, "paint", record)
    return windows


def test_a_dialog_is_shadowed(
    display: RealImguiPopups, shadowed: dict[int, str]
) -> None:
    display.show_dialog("ask", frame="f", title="Delete it?")
    display.frames(3)

    assert any("Delete it?" in name for name in shadowed.values())


def test_a_modal_is_shadowed(
    display: RealImguiPopups, shadowed: dict[int, str]
) -> None:
    display.show_modal("note", frame="f", title="Saved")
    display.frames(3)

    assert any("Saved" in name for name in shadowed.values())


def test_the_frame_info_popup_is_shadowed(
    display: RealImguiPopups, shadowed: dict[int, str]
) -> None:
    display.show_text("f")
    display.frames(3)
    frame = OpenFrame("f", display.key("f").hub)

    display.info_popup.open_for(frame, (("Client", "lux"),), (100.0, 100.0))
    display.frames(3)

    assert any(name.startswith("##Popup") for name in shadowed.values())
