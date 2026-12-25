"""The display each test drives."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.display.real_imgui_popups import RealImguiPopups
from tests.display_dock.dock_display import DockDisplay

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def dock_display(monkeypatch: pytest.MonkeyPatch) -> Iterator[DockDisplay]:
    display = RealImguiPopups(monkeypatch)
    yield DockDisplay(display)
    display.destroy()
