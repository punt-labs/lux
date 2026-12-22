"""WindowHints — a frame's ImGui window-creation size, flags, and tab layout."""

from __future__ import annotations

import dataclasses

from punt_lux.display.replica.window_hints import WindowHints


def test_defaults_are_none_size_empty_flags_tab_layout() -> None:
    hints = WindowHints()
    assert hints.initial_size is None
    assert hints.flags == {}
    assert hints.layout == "tab"


def test_constructor_arguments_are_read_back() -> None:
    hints = WindowHints(
        initial_size=(640, 480), flags={"no_resize": True}, layout="stack"
    )
    assert hints.initial_size == (640, 480)
    assert hints.flags == {"no_resize": True}
    assert hints.layout == "stack"


def test_replace_gives_new_hints_and_leaves_the_old_untouched() -> None:
    hints = WindowHints(layout="tab")
    changed = dataclasses.replace(hints, flags={"auto_resize": True}, layout="stack")
    assert changed.flags == {"auto_resize": True}
    assert changed.layout == "stack"
    assert hints.layout == "tab"
