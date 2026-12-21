"""``WireHandlerList`` decodes the ``handlers`` wire field once for every kind."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.wire_handler_list import WireHandlerList
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.markdown_events import MarkdownEvent
from punt_lux.wire.model.standalone_markdown_handler import (
    build_standalone_markdown_handler_decoder,
)


class _DiscardingSink:
    """A ``PublishSink`` that drops what it is handed."""

    def __call__(self, topic: str, payload: Mapping[str, object]) -> None:
        _ = (topic, payload)


def _list() -> WireHandlerList[MarkdownEvent]:
    return WireHandlerList(
        kind="demo",
        event_types={"link_clicked": LinkClicked},
        decoder=build_standalone_markdown_handler_decoder(_DiscardingSink()),
    )


def _install(handlers: object) -> MarkdownElement:
    elem = MarkdownElement(id="m", content="x")
    _list().install(elem, {"handlers": handlers})
    return elem


def test_an_absent_list_installs_nothing() -> None:
    elem = MarkdownElement(id="m", content="x")
    _list().install(elem, {})
    assert elem.handler_count(LinkClicked) == 0


def test_each_entry_installs_a_handler_on_its_event() -> None:
    elem = _install(
        [{"event": "link_clicked", "factory": "noop"}] * 2,
    )
    assert elem.handler_count(LinkClicked) == 2


def test_a_non_list_is_refused_naming_the_kind() -> None:
    with pytest.raises(TypeError, match="demo 'handlers' must be a list, got dict"):
        _install({})


def test_a_non_mapping_entry_is_refused_naming_its_index() -> None:
    with pytest.raises(TypeError, match=r"demo 'handlers\[1\]' must be a mapping"):
        _install([{"event": "link_clicked", "factory": "noop"}, "x"])


def test_an_entry_without_an_event_name_is_refused() -> None:
    with pytest.raises(ValueError, match="requires an 'event' string"):
        _install([{"factory": "noop"}])


def test_an_unknown_event_name_lists_the_known_ones() -> None:
    with pytest.raises(
        ValueError, match=r"not recognised \(expected one of \['link_clicked'\]\)"
    ):
        _install([{"event": "hover", "factory": "noop"}])
