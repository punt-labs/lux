"""``AgentLinkDelivery`` -- a link goes to the agent, or the click is reported."""

from __future__ import annotations

import pytest

from punt_lux.display.agent_link_delivery import AgentLinkDelivery
from punt_lux.display.link_target import LinkTarget
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.link_interaction import LinkClicked

_SECRET = "token=hunter2"
_SCENE = HubScopedKey(HubId("host-a", 1), "main")


class _Errors:
    """Records what the Display's error recorder is told."""

    __slots__ = ("entries",)

    def __init__(self) -> None:
        self.entries: list[tuple[str, str, str]] = []

    def __call__(self, severity: str, message: str, context: str) -> None:
        self.entries.append((severity, message, context))


class _Clicks:
    """Records the link clicks an element fires."""

    __slots__ = ("hrefs",)

    def __init__(self) -> None:
        self.hrefs: list[str] = []

    def __call__(self, event: LinkClicked) -> None:
        self.hrefs.append(event.href)


def _delivery(errors: _Errors) -> AgentLinkDelivery:
    return AgentLinkDelivery(errors)


def _doc(*, handled: bool = True) -> tuple[MarkdownElement, _Clicks]:
    elem = MarkdownElement(id="doc", content="x")
    clicks = _Clicks()
    if handled:
        elem.add_handler(LinkClicked, clicks)
    return elem, clicks


@pytest.mark.parametrize(
    "href",
    ["mailto:a@example.com", "docs/README.md", "#usage", "file:///etc/hosts"],
)
def test_a_non_browser_href_fires_link_clicked_with_the_href_verbatim(
    href: str,
) -> None:
    elem, clicks = _doc()
    errors = _Errors()

    _delivery(errors).deliver(elem, LinkTarget(href), _SCENE)

    assert clicks.hrefs == [href]
    assert errors.entries == []


def test_an_href_of_exactly_2048_bytes_is_delivered() -> None:
    href = "a" * 2048
    elem, clicks = _doc()

    _delivery(_Errors()).deliver(elem, LinkTarget(href), _SCENE)

    assert clicks.hrefs == [href]


def test_an_href_over_2048_bytes_is_refused_and_reported_by_element_not_href() -> None:
    elem, clicks = _doc()
    errors = _Errors()

    _delivery(errors).deliver(elem, LinkTarget(f"{_SECRET}{'a' * 2048}"), _SCENE)

    assert clicks.hrefs == []
    [(severity, message, context)] = errors.entries
    assert severity == "warning"
    assert "doc" in message
    assert _SECRET not in message
    assert context == "markdown:doc"


def test_a_multibyte_href_over_2048_bytes_is_refused() -> None:
    elem, clicks = _doc()
    errors = _Errors()

    # 1100 two-byte characters: 1100 characters, 2200 bytes.
    _delivery(errors).deliver(elem, LinkTarget("é" * 1100), _SCENE)

    assert clicks.hrefs == []
    assert len(errors.entries) == 1


def test_a_click_no_handler_hears_is_reported_without_the_href() -> None:
    elem, _clicks = _doc(handled=False)
    errors = _Errors()

    _delivery(errors).deliver(elem, LinkTarget(f"docs/{_SECRET}.md"), _SCENE)

    [(severity, message, context)] = errors.entries
    assert severity == "warning"
    assert "link_clicked" in message
    assert _SECRET not in message
    assert context == "markdown:doc"
