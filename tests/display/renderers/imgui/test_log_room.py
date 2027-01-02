"""LogRoom -- only a log with nothing painted after it may take the room left."""

from __future__ import annotations

from typing import Literal

from punt_lux.display.renderers.imgui.log_room import LogRoom
from punt_lux.wire.model.elements.element_union import Element
from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.log_line import LogLine
from punt_lux.wire.model.elements.log_lines import LogLines
from punt_lux.wire.model.elements.tab import Tab
from punt_lux.wire.model.elements.tab_bar import TabBarElement
from punt_lux.wire.model.elements.text import TextElement


def _log(element_id: str) -> LogElement:
    return LogElement(id=element_id)


def _text(element_id: str) -> TextElement:
    return TextElement(id=element_id, content="x")


def _group(layout: Literal["rows", "columns"], *children: Element) -> GroupElement:
    return GroupElement(id="g", layout=layout, children=children)


def _room(*elements: Element) -> LogRoom:
    room = LogRoom()
    room.assign(elements)
    return room


def test_a_log_alone_is_last() -> None:
    log = _log("a")
    assert _room(log).fills(log)


def test_a_log_followed_by_a_sibling_is_not_last() -> None:
    log = _log("a")
    assert not _room(log, _text("t")).fills(log)


def test_the_last_log_of_several_is_last() -> None:
    first, second = _log("a"), _log("b")
    room = _room(first, second)
    assert (room.fills(first), room.fills(second)) == (False, True)


def test_each_child_of_a_columns_group_is_last_in_its_column() -> None:
    left, right = _log("a"), _log("b")
    room = _room(_group("columns", left, right))
    assert (room.fills(left), room.fills(right)) == (True, True)


def test_a_log_in_a_rows_group_followed_by_a_sibling_is_not_last() -> None:
    log = _log("a")
    assert not _room(_group("rows", log, _text("t"))).fills(log)


def test_a_log_nested_in_a_group_followed_by_a_sibling_is_not_last() -> None:
    log = _log("a")
    assert not _room(_group("rows", log), _text("t")).fills(log)


def test_a_log_ending_a_group_that_ends_the_scene_is_last() -> None:
    log = _log("a")
    assert _room(_text("t"), _group("rows", _text("u"), log)).fills(log)


def test_an_unknown_log_does_not_fill() -> None:
    assert not _room(_log("a")).fills(_log("other"))


def test_a_log_ending_a_tab_is_last_in_that_tab_whatever_the_next_tab_holds() -> None:
    log = _log("a")
    tabs = TabBarElement(
        id="tabs",
        tabs=(
            Tab(tab_id="one", label="One", children=(log,)),
            Tab(tab_id="two", label="Two", children=(_text("t"),)),
        ),
    )
    assert _room(tabs).fills(log)


def test_a_log_in_a_tab_is_not_last_when_something_follows_the_tab_bar() -> None:
    log = _log("a")
    tabs = TabBarElement(
        id="tabs", tabs=(Tab(tab_id="one", label="One", children=(log,)),)
    )
    assert not _room(tabs, _text("t")).fills(log)


def test_a_later_scene_replaces_what_an_earlier_one_said_of_the_same_log() -> None:
    log = _log("a")
    room = LogRoom()
    room.assign([log, _text("t")])
    room.assign([log])
    assert room.fills(log)


def test_two_frames_whose_logs_share_an_id_are_remembered_apart() -> None:
    lines = LogLines((LogLine(level="info", text="one"),))
    alone = LogElement(id="log", lines=lines)
    followed = LogElement(id="log", lines=lines)
    assert alone.to_dict() == followed.to_dict()
    room = LogRoom()
    room.assign([alone])
    room.assign([followed, _text("t")])
    assert (room.fills(alone), room.fills(followed)) == (True, False)
