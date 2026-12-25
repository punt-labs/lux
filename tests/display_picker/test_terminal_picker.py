"""The panel under real ImGui: keys, mouse, and what reaches the Hub."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.wire.stream.launcher_callback import LauncherCallback
from tests.display_picker.menus import item_id, services
from tests.display_picker.picker_display import PickerDisplay

if TYPE_CHECKING:
    from collections.abc import Iterator

_TWO = {"atlas": ("btop",), "pembroke": ("htop", "Python")}


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[PickerDisplay]:
    picker = PickerDisplay(monkeypatch)
    picker.screen.frames(2)
    yield picker
    picker.screen.destroy()


def test_the_chord_opens_a_focused_panel_and_starts_nothing(
    display: PickerDisplay,
) -> None:
    display.menus(services(**_TWO))

    display.open()

    assert display.is_open
    assert display.screen.focused_window_name().startswith("New terminal")
    assert display.started == []


def test_return_starts_the_choice_once_and_closes_after_the_key_is_up(
    display: PickerDisplay,
) -> None:
    display.menus(services(**_TWO))
    display.open()

    display.hold(imgui.Key.enter, down=True)
    display.screen.frames(60)  # long enough to auto-repeat

    assert display.started == [item_id("atlas", LauncherCallback().callback_id)]
    assert display.is_open
    display.hold(imgui.Key.enter, down=False)
    assert not display.is_open


def test_tab_and_arrows_pick_a_host_and_then_its_launcher(
    display: PickerDisplay,
) -> None:
    display.menus(services(**_TWO))
    display.open()

    display.press(imgui.Key.down_arrow)  # pembroke
    display.press(imgui.Key.tab)
    display.press(imgui.Key.down_arrow)
    display.press(imgui.Key.down_arrow)  # Python
    display.press(imgui.Key.enter)

    assert display.started == [
        item_id("pembroke", LauncherCallback("Python").callback_id)
    ]


def test_with_one_host_the_launchers_have_the_keys(display: PickerDisplay) -> None:
    display.menus(services(atlas=("btop",)))
    display.open()

    display.press(imgui.Key.down_arrow)
    display.press(imgui.Key.enter)

    assert display.started == [item_id("atlas", LauncherCallback("btop").callback_id)]


def test_escape_closes_with_nothing_started(display: PickerDisplay) -> None:
    display.menus(services(**_TWO))
    display.open()

    display.press(imgui.Key.escape)

    assert not display.is_open
    assert display.started == []


def test_the_chord_again_closes_it(display: PickerDisplay) -> None:
    display.menus(services(**_TWO))
    display.open()

    display.open()

    assert not display.is_open
    assert display.started == []


def test_a_removed_launcher_leaves_nothing_chosen(display: PickerDisplay) -> None:
    display.menus(services(atlas=("btop", "htop")))
    display.open()
    display.press(imgui.Key.down_arrow)  # btop

    display.menus(services(atlas=("htop",)))
    display.press(imgui.Key.enter)

    assert display.started == []
    assert display.is_open
    assert display.strong_lists == set()

    display.menus(services(atlas=("htop", "btop")))  # it returns, a row lower
    display.press(imgui.Key.enter)

    assert display.started == [item_id("atlas", LauncherCallback("btop").callback_id)]


@pytest.mark.parametrize(("key", "name"), [("down_arrow", ""), ("up_arrow", "htop")])
def test_an_arrow_with_nothing_chosen_picks_an_end(
    display: PickerDisplay, key: str, name: str
) -> None:
    display.menus(services(atlas=("btop", "htop")))
    display.open()
    display.press(imgui.Key.down_arrow)  # btop
    display.menus(services(atlas=("htop",)))

    display.press(getattr(imgui.Key, key))
    display.press(imgui.Key.enter)

    assert display.started == [item_id("atlas", LauncherCallback(name).callback_id)]


def test_a_double_click_does_not_start_what_slid_under_the_mouse(
    display: PickerDisplay,
) -> None:
    display.menus(services(atlas=("btop", "htop")))
    display.open()
    display.click_launcher(1, times=1)  # btop

    display.menus(services(atlas=("htop",)))
    display.click_launcher(1, times=1)  # the second half of a double click

    assert display.started == []
    assert display.is_open


def test_the_number_pads_enter_starts_and_is_waited_for(
    display: PickerDisplay,
) -> None:
    display.menus(services(atlas=()))
    display.open()

    display.hold(imgui.Key.keypad_enter, down=True)

    assert display.started == [item_id("atlas", LauncherCallback().callback_id)]
    assert display.is_open
    display.hold(imgui.Key.keypad_enter, down=False)
    assert not display.is_open


def test_a_launcher_added_while_open_can_be_started(display: PickerDisplay) -> None:
    display.menus(services(atlas=()))
    display.open()

    display.menus(services(atlas=("btop",)))
    display.press(imgui.Key.down_arrow)
    display.press(imgui.Key.enter)

    assert display.started == [item_id("atlas", LauncherCallback("btop").callback_id)]


def test_with_no_terminal_service_the_key_opens_nothing(
    display: PickerDisplay,
) -> None:
    display.open()

    assert not display.is_open
    assert display.started == []


def test_the_panel_closes_when_the_last_host_goes(display: PickerDisplay) -> None:
    display.menus(services(atlas=()))
    display.open()

    display.menus([])

    assert not display.is_open
    assert display.started == []


def test_a_text_field_does_not_read_the_refused_key(display: PickerDisplay) -> None:
    display.screen.show_input("f")
    display.screen.frames(3)
    display.screen.click_in("f", dx=40, dy=15)
    field = display.active_item
    assert field

    display.hold(*display.chord(), down=True)
    display.screen.frames(40)  # long enough to auto-repeat

    assert display.active_item == field

    display.hold(*display.chord(), down=False)
    display.press(imgui.Key.enter)  # the control: a plain Return does reach it
    assert display.active_item != field


def test_a_click_selects_and_a_double_click_starts(display: PickerDisplay) -> None:
    display.menus(services(atlas=("btop",)))
    display.open()

    display.click_launcher(1, times=1)
    assert display.started == []
    display.screen.frames(40)  # past the double-click window
    display.click_launcher(1, times=2)

    assert display.started == [item_id("atlas", LauncherCallback("btop").callback_id)]
    assert not display.is_open


def test_it_starts_on_the_selected_frames_host(display: PickerDisplay) -> None:
    display.menus(services(**_TWO))
    display.frame_on("pembroke.example.com")

    display.open()
    display.press(imgui.Key.enter)

    assert display.started == [item_id("pembroke", LauncherCallback().callback_id)]


def test_return_as_the_chosen_host_goes_starts_nothing(
    display: PickerDisplay,
) -> None:
    display.menus(services(**_TWO))
    display.open()
    display.press(imgui.Key.down_arrow)  # pembroke
    display.press(imgui.Key.tab)
    display.press(imgui.Key.down_arrow)  # htop

    imgui.get_io().add_key_event(imgui.Key.enter, True)  # no frame between
    display.menus(services(atlas=("btop",)))
    display.hold(imgui.Key.enter, down=False)

    assert display.started == []
    assert display.is_open
    assert display.strong_lists == set()

    display.menus(services(**_TWO))  # a reconnect
    display.press(imgui.Key.enter)

    assert display.started == [
        item_id("pembroke", LauncherCallback("htop").callback_id)
    ]


def test_without_focus_neither_choice_is_drawn_strong(
    display: PickerDisplay,
) -> None:
    display.menus(services(**_TWO))
    display.frame_on("atlas.example.com")
    display.open()
    assert display.strong_lists == {"host"}

    display.screen.click_in("f", dx=20, dy=60)

    assert display.is_open
    assert display.strong_lists == set()


def test_left_and_right_choose_the_list(display: PickerDisplay) -> None:
    display.menus(services(**_TWO))
    display.open()

    display.press(imgui.Key.right_arrow)
    assert display.strong_lists == {"launcher"}
    display.press(imgui.Key.right_arrow)
    display.press(imgui.Key.down_arrow)  # btop
    display.press(imgui.Key.left_arrow)
    display.press(imgui.Key.left_arrow)

    assert display.strong_lists == {"host"}
    display.press(imgui.Key.enter)
    assert display.started == [item_id("atlas", LauncherCallback("btop").callback_id)]


def test_the_keys_still_work_after_a_click_on_a_row(display: PickerDisplay) -> None:
    display.menus(services(atlas=("btop", "htop")))
    display.open()

    display.click_launcher(1, times=1)
    display.press(imgui.Key.down_arrow)
    display.press(imgui.Key.enter)

    assert display.started == [item_id("atlas", LauncherCallback("htop").callback_id)]


def test_imgui_navigation_stays_out_of_the_lists(display: PickerDisplay) -> None:
    imgui.get_io().config_flags |= imgui.ConfigFlags_.nav_enable_keyboard.value
    display.menus(services(**_TWO))
    display.open()
    display.click_launcher(1, times=1)

    display.press(imgui.Key.left_arrow)
    display.press(imgui.Key.down_arrow)
    display.press(imgui.Key.space)

    assert display.strong_lists == {"host"}
