"""A clicked markdown link reaches the Hub as a ``link_clicked`` interaction.

The markdown element declares ``handlers`` the same way a button or table does;
a ``publish`` decorator on the ``link_clicked`` event delivers the clicked
``href`` to the agent. The Display never runs the handler — its copy forwards the
click to the Hub, which fires the real chain (D21).
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.messages import message_from_dict, message_to_dict
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory

_WIRE: dict[str, object] = {
    "kind": "markdown",
    "id": "doc",
    "content": "[readme](docs/README.md)",
    "handlers": [
        {
            "event": "link_clicked",
            "factory": "noop",
            "wrap": [{"decorator": "publish", "topics": ["md.link"]}],
        }
    ],
}


class _RecordingSink:
    """A ``PublishSink`` that records every ``(topic, payload)`` it is handed."""

    __slots__ = ("calls",)

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []

    def __call__(self, topic: str, payload: Mapping[str, object]) -> None:
        self.calls.append((topic, dict(payload)))


def _noop_emit(_msg: object) -> None:
    """Sentinel emit channel — a module-level function, copyable with the element."""


def _hub_decode(sink: _RecordingSink) -> MarkdownElement:
    factory = JsonElementFactory(
        renderer_factory=RaisingRendererFactory(),
        emit=_noop_emit,
        publish_sink=sink,
    )
    elem = factory.decode(dict(_WIRE))
    assert isinstance(elem, MarkdownElement)
    return elem


def _link(href: str) -> LinkClicked:
    return LinkClicked(
        scene_id=SceneId("s"),
        element_id=ElementId("doc"),
        owner_id=ClientId("owner"),
        href=href,
    )


def test_fire_publishes_the_clicked_href_to_the_declared_topic() -> None:
    sink = _RecordingSink()
    _hub_decode(sink).fire(_link("docs/README.md"))
    assert sink.calls == [
        (
            "md.link",
            {
                "kind": "link_clicked",
                "scene_id": "s",
                "element_id": "doc",
                "href": "docs/README.md",
            },
        )
    ]


def test_the_scene_names_the_link_bucket_and_the_display_forwards_the_click() -> None:
    sink = _RecordingSink()
    elem = _hub_decode(sink)
    wire = message_to_dict(SceneMessage(id="s1", elements=[elem], frame_id="s1"))
    assert wire["remote_handlers"] == {"doc": {"link_clicked": 1}}
    restored = message_from_dict(wire)
    assert isinstance(restored, SceneMessage)
    display_copy = restored.elements[0]
    assert isinstance(display_copy, MarkdownElement)
    sent: list[RemoteEventHandlerInvocation] = []
    display_copy.wrap_handlers_for_remote(sent.append)

    display_copy.fire(_link("docs/README.md"))

    assert sink.calls == []
    assert [(i.event_kind, i.value) for i in sent] == [
        ("link_clicked", "docs/README.md")
    ]


def test_the_hub_rebuilds_the_typed_event_from_an_invocation() -> None:
    event = _hub_decode(_RecordingSink()).build_remote_event(
        event_kind="link_clicked",
        scene_id=SceneId("s"),
        owner_id=ClientId("owner"),
        value="docs/README.md",
    )
    assert event == _link("docs/README.md")


def test_a_non_string_href_is_refused_at_the_boundary() -> None:
    with pytest.raises(WrongKindError):
        LinkClicked.from_wire(
            scene_id=SceneId("s"),
            element_id=ElementId("doc"),
            owner_id=ClientId("owner"),
            value=7,
        )


def test_a_markdown_block_without_handlers_still_decodes() -> None:
    elem = MarkdownElement.from_dict({"kind": "markdown", "id": "m", "content": "x"})
    assert elem.remote_handler_counts() == {}


def test_an_unknown_markdown_event_name_is_rejected() -> None:
    bad = {**_WIRE, "handlers": [{"event": "hover", "factory": "noop"}]}
    with pytest.raises(ValueError, match="not recognised"):
        MarkdownElement.from_dict(bad)


_SECRET = "docs/token=hunter2.md"


def _invocation(kind: str, value: object) -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(
        element_id="doc", action="clicked", event_kind=kind, value=value, ts=1.0
    )


def test_the_shared_event_log_entry_omits_the_href() -> None:
    entry = _invocation("link_clicked", _SECRET).to_log_entry()
    assert _SECRET not in repr(entry)


def test_the_shared_event_log_entry_keeps_other_kinds_values() -> None:
    entry = _invocation("slider_changed", 0.5).to_log_entry()
    assert entry["value"] == 0.5


def test_the_href_stays_on_the_wire_dict() -> None:
    assert _invocation("link_clicked", _SECRET).to_dict()["value"] == _SECRET


def test_a_formatted_invocation_does_not_show_the_href() -> None:
    assert _SECRET not in repr(_invocation("link_clicked", _SECRET))
