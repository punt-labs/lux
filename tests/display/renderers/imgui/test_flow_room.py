"""Flow -- what is stacked after an element, leaving out what takes no room."""

from __future__ import annotations

from punt_lux.display.renderers.imgui.flow_room import Flow, Placed
from punt_lux.wire.model.elements.element_union import Element
from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.image import ImageElement
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.elements.separator import SeparatorElement
from punt_lux.wire.model.elements.text import TextElement


def _first(*elements: Element) -> Placed:
    return next(Flow.of_scene().walk(elements))


def _group(*children: Element) -> GroupElement:
    return GroupElement(id="g", layout="rows", children=children)


def _picture() -> ImageElement:
    return ImageElement(id="p", path="/tmp/p.png")


def _text() -> TextElement:
    return TextElement(id="t", content="x")


def test_a_popup_nested_after_an_element_takes_no_room_below_it() -> None:
    popup = ModalElement(id="m")
    popup.install_children((TextElement(id="in", content="x"),))
    placed = _first(_picture(), _group(_text(), popup))
    assert placed.ids_after() == (frozenset({"g", "t"}),)


def test_an_unnamed_rule_ending_a_later_group_is_counted() -> None:
    placed = _first(_picture(), _group(_text(), SeparatorElement()))
    assert placed.unnamed_rules_after() == 1


def test_an_unnamed_rule_opening_a_later_group_is_counted() -> None:
    placed = _first(_picture(), _group(SeparatorElement(), _text()))
    assert placed.unnamed_rules_after() == 1


def test_an_unnamed_rule_between_painted_elements_is_not_counted() -> None:
    last = TextElement(id="u", content="x")
    placed = _first(_picture(), _group(_text(), SeparatorElement()), last)
    assert placed.unnamed_rules_after() == 0


def test_a_popup_listed_after_a_log_leaves_it_last() -> None:
    assert _first(LogElement(id="log"), ModalElement(id="m")).is_last
