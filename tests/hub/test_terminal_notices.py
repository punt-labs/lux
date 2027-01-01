"""The Hub arms a terminal for path clicks and writes its short-lived message."""

from __future__ import annotations

import threading
import time
from copy import deepcopy
from unittest.mock import Mock, patch

from punt_lux.hub.element_built_ins import ElementBuiltIns
from punt_lux.hub.path_clicks import PathClick, hub_path_opener
from punt_lux.hub.terminal_notices import TerminalNotices
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.path_interaction import PathClicked

_CLICK = PathClick(SceneId("scene"), ElementId("t"), "sess-1", "a.py")


def _rig(shown_s: float = 60.0) -> tuple[TerminalNotices, Mock, Mock]:
    display, replicator = Mock(), Mock()
    display.owner_of.return_value = "owner-1"
    return TerminalNotices(display, replicator, shown_s=shown_s), display, replicator


def _written(display: Mock) -> list[object]:
    return [call.args[1].value for call in display.apply.call_args_list]


def test_a_message_is_written_and_the_scene_sent_again() -> None:
    notices, display, replicator = _rig()
    notices.say(_CLICK, "Files is not running")
    update = display.apply.call_args.args[1]
    assert (update.field, update.value) == ("notice", "Files is not running")
    replicator.mark_dirty.assert_called_once_with("scene")
    notices.clear(_CLICK)


def test_a_message_comes_down_by_itself() -> None:
    notices, display, _ = _rig(shown_s=0.05)
    notices.say(_CLICK, "words")
    deadline = time.monotonic() + 5
    while len(_written(display)) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert _written(display) == ["words", ""]


def test_a_newer_message_is_not_taken_down_by_the_older_ones_timer() -> None:
    notices, display, _ = _rig()
    older, newer = Mock(), Mock()
    with patch("punt_lux.hub.terminal_notices.threading", wraps=threading) as threads:
        threads.Timer.side_effect = [older, newer]
        notices.say(_CLICK, "first")
        _, expire_older, older_args = threads.Timer.call_args.args
        notices.say(_CLICK, "second")
        older.cancel.assert_called_once_with()

        threads.current_thread.return_value = older
        expire_older(*older_args)
        assert _written(display) == ["first", "second"]

        notices.clear(_CLICK)
        newer.cancel.assert_called_once_with()
        assert _written(display) == ["first", "second", ""]


def test_clearing_with_nothing_up_writes_nothing() -> None:
    notices, display, _ = _rig()
    notices.clear(_CLICK)
    display.apply.assert_not_called()


def test_a_terminal_that_has_gone_is_not_written() -> None:
    notices, display, replicator = _rig()
    display.owner_of.side_effect = LookupError("gone")
    notices.say(_CLICK, "words")
    display.apply.assert_not_called()
    replicator.mark_dirty.assert_not_called()
    notices.clear(_CLICK)


def test_an_armed_terminal_can_still_be_patched() -> None:
    elem = TerminalElement(id="t", session="sess-1")
    ElementBuiltIns().arm(elem)
    patched = deepcopy(elem).apply_patch({"notice": "words"})
    assert patched.resolved_props()["notice"] == "words"


def test_an_armed_terminal_hands_its_click_to_the_opener() -> None:
    elem = TerminalElement(id="t", session="sess-1")
    ElementBuiltIns().arm(elem)
    ElementBuiltIns().arm(elem)
    with patch.object(type(hub_path_opener), "open") as opened:
        elem.fire(
            PathClicked(
                scene_id=SceneId("scene"),
                element_id=ElementId("t"),
                owner_id=ClientId("__display__"),
                path="a.py",
            )
        )
    opened.assert_called_once_with(_CLICK)
