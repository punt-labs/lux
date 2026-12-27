"""WindowSettings -- each preference is held beside the call that makes it true."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import imgui_bundle
import pytest

from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.display.window_settings import WindowSettings

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.theme.lux_theme import LuxTheme


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch) -> Iterator[MagicMock]:
    """A live window that records what is done to it."""
    glfw = MagicMock()
    monkeypatch.setattr(WindowSettings, "_glfw_window", staticmethod(lambda: glfw))
    yield glfw


class TestDefaults:
    def test_a_new_window_is_decorated_opaque_and_dark(self) -> None:
        settings = WindowSettings()

        assert settings.decorated is True
        assert settings.opacity == 1.0
        assert settings.font_scale == 1.0
        assert settings.current_theme == "dark"
        assert settings.tile_names_shown is True
        assert [t.title for t in settings.themes] == [
            "Dark",
            "Light",
        ]


class TestEachSettingReachesTheWindow:
    def test_decoration_is_held_and_applied(self, window: MagicMock) -> None:
        settings = WindowSettings()

        settings.set_decorated(decorated=False)

        assert settings.decorated is False
        window.set_decorated.assert_called_once_with(decorated=False)

    def test_opacity_is_held_and_applied(self, window: MagicMock) -> None:
        settings = WindowSettings()

        settings.set_opacity(0.5)

        assert settings.opacity == 0.5
        window.set_opacity.assert_called_once_with(opacity=0.5)

    def test_font_scale_is_held_without_touching_the_window(
        self, window: MagicMock
    ) -> None:
        settings = WindowSettings()

        settings.set_font_scale(1.5)

        assert settings.font_scale == 1.5
        window.assert_not_called()


class TestTileNames:
    def test_toggling_hides_the_names_and_toggling_again_shows_them(self) -> None:
        settings = WindowSettings()

        settings.toggle_tile_names()
        assert settings.tile_names_shown is False

        settings.toggle_tile_names()
        assert settings.tile_names_shown is True

    def test_toggling_names_leaves_the_other_preferences_alone(self) -> None:
        settings = WindowSettings()

        settings.toggle_tile_names()

        assert settings.decorated is True
        assert settings.opacity == 1.0
        assert settings.font_scale == 1.0


@pytest.fixture
def applied(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The names of the themes written into ImGui's style."""
    themes: list[str] = []

    def write(_writer: ImGuiStyleWriter, theme: LuxTheme) -> None:
        themes.append(theme.name)

    monkeypatch.setattr(ImGuiStyleWriter, "write", write)
    return themes


class TestThemes:
    def test_starting_wears_black_and_stops_later_reshows_stealing_focus(
        self, window: MagicMock, applied: list[str]
    ) -> None:
        WindowSettings().start()

        assert applied == ["dark"]
        window.set_focus_on_show.assert_called_once_with(focus=False)

    def test_a_known_theme_is_applied_remembered_and_passed_on(
        self, applied: list[str]
    ) -> None:
        heard: list[str] = []
        settings = WindowSettings(lambda theme: heard.append(theme.name))

        settings.apply_theme("light")

        assert applied == ["light"]
        assert settings.current_theme == "light"
        assert heard == ["light"]

    def test_any_other_theme_is_refused_naming_the_two(
        self, caplog: pytest.LogCaptureFixture, applied: list[str]
    ) -> None:
        settings = WindowSettings()

        with caplog.at_level("WARNING"):
            settings.apply_theme("darcula")

        assert settings.current_theme == "dark"
        assert applied == []
        assert "'dark' and 'light'" in caplog.text


class TestReports:
    def test_the_theme_report_names_the_current_theme_and_both_themes(self) -> None:
        assert WindowSettings().theme_report() == {
            "current": "dark",
            "available": ["dark", "light"],
        }

    def test_the_window_report_carries_every_setting_and_the_idle_rate(
        self, window: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        runner = SimpleNamespace(fps_idling=SimpleNamespace(fps_idle=9.0))
        monkeypatch.setattr(
            imgui_bundle.hello_imgui, "get_runner_params", lambda: runner
        )
        settings = WindowSettings()
        settings.set_opacity(0.5)

        assert settings.window_report() == {
            "opacity": 0.5,
            "font_scale": 1.0,
            "decorated": True,
            "fps_idle": 9.0,
        }
