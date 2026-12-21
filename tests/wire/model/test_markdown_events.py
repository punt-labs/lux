"""The wikilink and heading clicks cross the wire like a link click."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypedDict

import pytest

from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_codec import JsonMarkdownDecoder
from punt_lux.wire.model.heading_interaction import HeadingClicked
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.messages.remote_invocation import _PRIVATE_VALUE_KINDS
from punt_lux.wire.model.standalone_markdown_handler import (
    build_standalone_markdown_handler_decoder,
)
from punt_lux.wire.model.wikilink_interaction import WikilinkClicked


class _Where(TypedDict):
    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId


_WHERE = _Where(
    scene_id=SceneId("docs"), element_id=ElementId("readme"), owner_id=ClientId("agent")
)


def test_a_wikilink_event_carries_its_target_to_the_wire_and_back() -> None:
    sent = WikilinkClicked(**_WHERE, target="Project Plan")
    again = WikilinkClicked.from_wire(**_WHERE, value=sent.to_wire_value())
    assert again.target == "Project Plan"


def test_a_heading_event_carries_level_and_text_to_the_wire_and_back() -> None:
    sent = HeadingClicked(**_WHERE, level=2, text="Usage")
    again = HeadingClicked.from_wire(**_WHERE, value=sent.to_wire_value())
    assert (again.level, again.text) == (2, "Usage")


def test_the_published_payload_names_the_kind_and_the_clicked_text() -> None:
    payload = HeadingClicked(**_WHERE, level=3, text="Usage").to_payload()
    assert payload["kind"] == "heading_clicked"
    assert (payload["level"], payload["text"]) == (3, "Usage")


def test_a_wikilink_payload_that_is_not_a_string_is_refused() -> None:
    with pytest.raises(WrongKindError, match="wikilink_clicked payload"):
        WikilinkClicked.from_wire(**_WHERE, value=7)


@pytest.mark.parametrize("value", ["Usage", {"level": "2", "text": "x"}, {"level": 2}])
def test_a_heading_payload_that_is_not_level_and_text_is_refused(value: object) -> None:
    with pytest.raises(WrongKindError, match="heading"):
        HeadingClicked.from_wire(**_WHERE, value=value)


def test_the_text_of_a_click_stays_out_of_the_event_log() -> None:
    assert {
        "link_clicked",
        "wikilink_clicked",
        "heading_clicked",
    } <= _PRIVATE_VALUE_KINDS


def test_a_markdown_element_decodes_a_handler_for_each_of_the_three_clicks() -> None:
    handlers = [
        {"event": name, "factory": "noop"}
        for name in ("link_clicked", "wikilink_clicked", "heading_clicked")
    ]
    elem = MarkdownElement.from_dict(
        {"kind": "markdown", "id": "m", "content": "x", "handlers": handlers}
    )
    assert [elem.handler_count(t) for t in (WikilinkClicked, HeadingClicked)] == [1, 1]


def test_a_markdown_element_refuses_a_handler_for_an_event_it_never_fires() -> None:
    with pytest.raises(ValueError, match="not recognised"):
        MarkdownElement.from_dict(
            {
                "kind": "markdown",
                "id": "m",
                "content": "x",
                "handlers": [{"event": "button_clicked", "factory": "noop"}],
            }
        )


def test_the_hub_declares_every_handled_click_for_the_display_to_wrap() -> None:
    handlers = [
        {"event": name, "factory": "noop"}
        for name in ("link_clicked", "wikilink_clicked", "heading_clicked")
    ]
    elem = MarkdownElement.from_dict(
        {"kind": "markdown", "id": "m", "content": "x", "handlers": handlers}
    )
    assert elem.remote_handler_counts() == {
        "link_clicked": 1,
        "wikilink_clicked": 1,
        "heading_clicked": 1,
    }


def test_a_link_payload_names_the_clicked_href() -> None:
    payload = LinkClicked(**_WHERE, href="docs/guide.md").to_payload()
    assert (payload["kind"], payload["href"]) == ("link_clicked", "docs/guide.md")


def test_a_wikilink_payload_names_the_clicked_target() -> None:
    payload = WikilinkClicked(**_WHERE, target="Release plan").to_payload()
    assert (payload["kind"], payload["target"]) == (
        "wikilink_clicked",
        "Release plan",
    )


class _Published:
    """A ``PublishSink`` that keeps what an agent's subscriber would receive."""

    def __init__(self) -> None:
        self.received: list[tuple[str, dict[str, object]]] = []

    def __call__(self, topic: str, payload: Mapping[str, object]) -> None:
        self.received.append((topic, dict(payload)))


def _publishing_element(sink: _Published) -> MarkdownElement:
    handlers = [
        {
            "event": name,
            "factory": "noop",
            "wrap": [{"decorator": "publish", "topics": [f"n.{name}"]}],
        }
        for name in ("link_clicked", "wikilink_clicked", "heading_clicked")
    ]
    decoder = JsonMarkdownDecoder(
        renderer_factory=RAISING_FACTORY,
        emit=NO_EMIT,
        element_cls=MarkdownElement,
        handler_decoder=build_standalone_markdown_handler_decoder(sink),
    )
    return decoder.decode(
        {"kind": "markdown", "id": "m", "content": "x", "handlers": handlers}
    )


@pytest.mark.parametrize(
    ("event", "topic", "expected"),
    [
        (
            LinkClicked(**_WHERE, href="docs/guide.md"),
            "n.link_clicked",
            {"href": "docs/guide.md"},
        ),
        (
            WikilinkClicked(**_WHERE, target="Release plan"),
            "n.wikilink_clicked",
            {"target": "Release plan"},
        ),
        (
            HeadingClicked(**_WHERE, level=2, text="Usage"),
            "n.heading_clicked",
            {"level": 2, "text": "Usage"},
        ),
    ],
)
def test_the_subscriber_receives_what_was_clicked(
    event: LinkClicked | WikilinkClicked | HeadingClicked,
    topic: str,
    expected: dict[str, object],
) -> None:
    sink = _Published()
    _publishing_element(sink).fire(event)
    ((got_topic, payload),) = sink.received
    assert got_topic == topic
    assert expected.items() <= payload.items()


@pytest.mark.parametrize("number", [0, 7, -1])
def test_a_heading_level_outside_one_to_six_is_refused(number: int) -> None:
    with pytest.raises(ValueError, match="1 to 6"):
        HeadingClicked.level_of(number)


@pytest.mark.parametrize("number", [1, 2, 3, 4, 5, 6])
def test_a_heading_level_one_to_six_is_accepted(number: int) -> None:
    assert HeadingClicked.level_of(number) == number
