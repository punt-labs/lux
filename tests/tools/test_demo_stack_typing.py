"""The demo driver's typing and window sizing calls."""

from __future__ import annotations

from tools.demo_stack.driver import StackDriver


def test_typed_text_that_starts_with_a_dash_is_not_read_as_an_option() -> None:
    assert StackDriver.type_command("-x")[-2:] == ["--", "-x"]


def test_resize_names_the_window_and_both_sides() -> None:
    assert StackDriver.resize_command("42", 700, 600) == [
        "xdotool",
        "windowsize",
        "42",
        "700",
        "600",
    ]
