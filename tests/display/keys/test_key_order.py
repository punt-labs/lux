"""KeyOrder splits only a modifier change that follows a key press."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys import key_order

_SHIFT, _CTRL, _ENTER = 340, 341, 257
_RELEASE, _PRESS, _REPEAT = 0, 1, 2


@pytest.fixture
def queued(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    events: list[bool] = []

    def add_key_event(_key: imgui.Key, down: bool) -> None:
        events.append(down)

    def get_io() -> SimpleNamespace:
        return SimpleNamespace(add_key_event=add_key_event)

    monkeypatch.setattr(
        key_order, "imgui", SimpleNamespace(get_io=get_io, Key=imgui.Key)
    )
    return events


@pytest.mark.parametrize("action", [_PRESS, _REPEAT])
def test_a_modifier_change_after_a_press_is_split_once(
    queued: list[bool], action: int
) -> None:
    order = key_order.KeyOrder()

    for key, done in ((_ENTER, action), (_CTRL, _RELEASE), (_SHIFT, _RELEASE)):
        order.observe(key, done)

    assert queued == [True, False]


def test_modifiers_around_no_press_are_left_alone(queued: list[bool]) -> None:
    order = key_order.KeyOrder()

    for key, action in ((_CTRL, _PRESS), (_SHIFT, _PRESS), (_ENTER, _RELEASE)):
        order.observe(key, action)
    order.observe(_CTRL, _RELEASE)

    assert queued == []
