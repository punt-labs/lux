"""A setting somebody chose is in force again when the Display starts afresh.

Each "Display" here is a real ``RenderLoop`` taken through ``run``, with only the
native window left out, so the file is read and written by the path a restart
takes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from imgui_bundle import immapp

from punt_lux.display import RenderLoop
from punt_lux.display.settings import INTERFACE_SIZE
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.display.window_chrome import WindowChrome
from punt_lux.display.window_settings import WindowSettings
from punt_lux.wire.model import ThemeMessage
from punt_lux.wire.model.identity import HubId
from tests.display.inline_connections import feed, identify

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_HUB = HubId("pembroke", 123)


@pytest.fixture(autouse=True)
def windowless(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A HOME of this test's own, and no native window behind ``run``."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(immapp, "run", MagicMock())
    fresh = MagicMock(side_effect=lambda: MagicMock())
    monkeypatch.setattr(DisplaySetup, "parameters", staticmethod(fresh))
    monkeypatch.setattr(DisplaySetup, "post_init", MagicMock())
    monkeypatch.setattr(DisplaySetup, "addons", MagicMock())
    monkeypatch.setattr(ImGuiStyleWriter, "write", MagicMock())
    monkeypatch.setattr(WindowSettings, "_glfw_window", MagicMock())
    monkeypatch.setattr(WindowChrome, "set_top_most", MagicMock())


def _started_display() -> RenderLoop:
    display = RenderLoop("/tmp/test-lux-settings-restart.sock")
    display.run()
    return display


def _params() -> MagicMock:
    """Return the parameters the last ``run`` opened its window with."""
    opened = immapp.run
    assert isinstance(opened, MagicMock)
    params: MagicMock = opened.call_args.args[0]
    return params


def _current_theme(display: RenderLoop) -> object:
    answer = display.query_router.handle_query("get_theme", {})
    assert answer.result is not None
    return answer.result["current"]


def test_a_theme_a_hub_asked_for_is_worn_after_a_restart() -> None:
    first = _started_display()
    identify(first, 10, name="lux-mcp", hub_id=_HUB)
    feed(first, 10, ThemeMessage(theme="light"))

    second = _started_display()

    assert _current_theme(second) == "light"


_CHOICES: list[tuple[str, Callable[[WindowSettings], None], object]] = [
    ("current_theme", lambda s: s.apply_theme("light"), "light"),
    ("decorated", lambda s: s.set_decorated(decorated=False), False),
    ("opacity", lambda s: s.set_opacity(0.5), 0.5),
    ("tile_names_shown", lambda s: s.toggle_tile_names(), False),
]


@pytest.mark.parametrize(("name", "choose", "expected"), _CHOICES)
def test_each_setting_is_back_after_a_restart(
    name: str, choose: Callable[[WindowSettings], None], expected: object
) -> None:
    choose(_started_display()._settings)

    assert getattr(_started_display()._settings, name) == expected


def test_the_interface_face_and_size_are_back_after_a_restart() -> None:
    first = _started_display()._settings.interface_font
    first.choose_face("system")
    first.grow()
    first.grow()

    second = _started_display()._settings.interface_font

    assert (second.face, second.points) == ("system", INTERFACE_SIZE.default + 2.0)


@pytest.mark.parametrize(
    "line",
    [
        "font_scale = 90",
        "interface_size = 900",
        'interface_face = "comic"',
        "size = =",
    ],
)
def test_an_old_or_bad_font_value_gives_the_default_and_one_warning(
    tmp_path: Path, line: str
) -> None:
    path = tmp_path / ".punt-labs" / "lux" / "display.toml"
    path.parent.mkdir(parents=True)
    path.write_text(f"{line}\n")

    display = _started_display()

    font = display._settings.interface_font
    assert (font.face, font.points) == ("inter", INTERFACE_SIZE.default)
    errors = display.query_router.handle_query("list_errors", {}).result
    assert errors is not None
    assert [e["severity"] for e in errors["errors"]] == ["warning"]


@pytest.mark.parametrize(
    ("lines", "points"),
    [
        ("font_scale = 1.3", INTERFACE_SIZE.default * 1.3),
        ("font_scale = 3.0", INTERFACE_SIZE.high),
        ("font_scale = 0.5", INTERFACE_SIZE.low),
        ("font_scale = 1.3\ninterface_size = 15.0", 15.0),
    ],
)
def test_a_font_scale_kept_by_an_earlier_version_still_sizes_the_text(
    tmp_path: Path, lines: str, points: float
) -> None:
    path = tmp_path / ".punt-labs" / "lux" / "display.toml"
    path.parent.mkdir(parents=True)
    path.write_text(f"{lines}\n")

    display = _started_display()

    assert display._settings.interface_font.points == pytest.approx(points, abs=0.25)
    errors = display.query_router.handle_query("list_errors", {}).result
    assert errors is not None
    assert errors["errors"] == []


def test_a_size_chosen_after_an_earlier_font_scale_is_the_one_kept(
    tmp_path: Path,
) -> None:
    path = tmp_path / ".punt-labs" / "lux" / "display.toml"
    path.parent.mkdir(parents=True)
    path.write_text("font_scale = 1.3\n")

    _started_display()._settings.interface_font.reset()

    assert _started_display()._settings.interface_font.points == INTERFACE_SIZE.default


def test_the_window_loads_the_chosen_faces_and_follows_later_choices() -> None:
    fonts = _started_display()._settings.fonts

    callbacks = _params().callbacks

    assert callbacks.load_additional_fonts == fonts.load
    assert callbacks.pre_new_frame == fonts.follow


def test_tile_frames_stays_off_and_back_on_stays_on() -> None:
    _started_display()._tiles.toggle_tiling()
    second = _started_display()
    assert second._tiles.is_tiling is False

    second._tiles.toggle_tiling()

    assert _started_display()._tiles.is_tiling is True


def test_always_on_top_is_back_and_asked_for_before_the_window_shows() -> None:
    _started_display()._chrome.set_top_most(on=True)

    second = _started_display()

    assert second._chrome.top_most() is True
    assert _params().app_window_params.top_most is True


def test_a_switch_turned_back_off_stays_off() -> None:
    _started_display()._chrome.set_top_most(on=True)
    _started_display()._chrome.set_top_most(on=False)

    assert _started_display()._chrome.top_most() is False


def test_the_chosen_window_is_dressed_when_it_opens() -> None:
    first = _started_display()._settings
    first.set_decorated(decorated=False)
    first.set_opacity(0.5)
    _started_display()
    window = MagicMock()

    with patch.object(WindowSettings, "_glfw_window", return_value=window):
        _params().callbacks.post_init()

    window.set_decorated.assert_called_once_with(decorated=False)
    window.set_opacity.assert_called_once_with(opacity=0.5)


def test_an_owed_save_is_retried_from_the_frame_callback() -> None:
    display = _started_display()

    assert display._saved.retry_if_due in _params().callbacks.show_gui.args


def test_a_save_still_owed_when_the_window_closes_is_made(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    first = _started_display()
    # Startup already wrote rooms.json. Block only the settings file.
    blocker = tmp_path / ".punt-labs" / "lux" / "display.toml"
    blocker.mkdir(parents=True)
    first._settings.apply_theme("light")
    assert "cannot save the display settings" in caplog.text
    blocker.rmdir()

    first._on_exit()

    assert blocker.is_file()
    assert _started_display()._settings.current_theme == "light"
