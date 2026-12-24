"""``element_center`` waits for the element itself, not only for its frame."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, cast

import pytest

from tools.demo_stack import driver as driver_module
from tools.demo_stack.driver import StackDriver
from tools.demo_stack.errors import StackError

if TYPE_CHECKING:
    from tools.demo_stack.state import StackState

_RECT = {"x": 10, "y": 20, "width": 40, "height": 10}


def _geometry(elements: dict[str, object]) -> str:
    return json.dumps({"geometry": {"kind": "present", "elements": elements}})


class _Hub:
    """A Hub that answers each inspect with the next scripted reply."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = replies
        self.asked = 0

    def inspect(self, scene_id: str, *, geometry: bool) -> str:
        reply = self.replies[min(self.asked, len(self.replies) - 1)]
        self.asked += 1
        return reply


def _driver(
    monkeypatch: pytest.MonkeyPatch, replies: list[str]
) -> tuple[StackDriver, _Hub]:
    hub = _Hub(replies)

    def inspect(_driver: StackDriver, scene_id: str, *, geometry: bool) -> str:
        return hub.inspect(scene_id, geometry=geometry)

    monkeypatch.setattr(StackDriver, "inspect", inspect)
    return StackDriver(cast("StackState", None)), hub


@pytest.fixture(autouse=True)
def _fast_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(driver_module, "PAINT_POLL", 0.001)


def test_a_frame_painted_one_pass_before_its_elements_is_waited_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    driver, hub = _driver(
        monkeypatch, [_geometry({}), _geometry({"cancel": {"rect": _RECT}})]
    )

    assert driver.element_center("demo-dialog", "cancel") == (30, 25)
    assert hub.asked == 2


def test_an_element_that_never_paints_reports_the_painted_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(driver_module, "PAINT_WAIT", 0.02)
    driver, _ = _driver(monkeypatch, [_geometry({"ok": {"rect": _RECT}})])

    with pytest.raises(StackError, match=r"was not painted; painted ids: ok"):
        driver.element_center("demo-dialog", "cancel")


def test_a_scene_with_no_geometry_reports_it_after_the_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(driver_module, "PAINT_WAIT", 0.02)
    driver, _ = _driver(monkeypatch, [json.dumps({"geometry": {"kind": "absent"}})])

    with pytest.raises(StackError, match="has no painted geometry yet"):
        driver.element_center("demo-dialog", "cancel")
