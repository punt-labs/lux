"""Markdown headings are ranked by size; a clicked link opens or goes to the agent."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.setup import DisplaySetup
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.interaction import ButtonClicked
from punt_lux.wire.model.link_interaction import LinkClicked

if TYPE_CHECKING:
    from imgui_bundle import imgui_md


def _options() -> imgui_md.MarkdownOptions:
    addons = DisplaySetup.addons()
    options: imgui_md.MarkdownOptions | None = addons.with_markdown_options
    assert options is not None
    return options


class _Browser:
    """Records the URLs handed to the desktop browser."""

    __slots__ = ("opened",)

    def __init__(self) -> None:
        self.opened: list[str] = []

    def __call__(self, url: str) -> bool:
        self.opened.append(url)
        return True


class _Clicks:
    """Records the link clicks an element fires."""

    __slots__ = ("hrefs",)

    def __init__(self) -> None:
        self.hrefs: list[str] = []

    def __call__(self, event: LinkClicked) -> None:
        self.hrefs.append(event.href)


def _doc() -> tuple[MarkdownElement, _Clicks]:
    elem = MarkdownElement(id="doc", content="x")
    clicks = _Clicks()
    elem.add_handler(LinkClicked, clicks)
    return elem, clicks


def test_headings_are_strictly_ranked_by_size() -> None:
    factors = [float(f) for f in _options().font_options.header_size_factors]
    assert factors == sorted(set(factors), reverse=True)


def test_h1_is_at_least_twice_the_body_size() -> None:
    assert float(_options().font_options.header_size_factors[0]) >= 2.0


def test_setup_installs_the_link_handler() -> None:
    assert _options().callbacks.on_open_link is not None


@pytest.mark.parametrize(
    "url",
    ["http://example.com/a", "https://example.com/a?b=1", "mailto:a@example.com"],
)
def test_a_web_link_opens_in_the_browser(url: str) -> None:
    browser = _Browser()
    elem, clicks = _doc()
    links = MarkdownLinks(browser)
    with links.painting(elem):
        links.open_link(url)
    assert (browser.opened, clicks.hrefs) == ([url], [])


@pytest.mark.parametrize(
    "href",
    ["docs/README.md", "./a.md#top", "#section", "file:///etc/passwd", "javascript:x"],
)
def test_any_other_link_goes_to_the_agent_and_never_the_browser(href: str) -> None:
    browser = _Browser()
    elem, clicks = _doc()
    links = MarkdownLinks(browser)
    with links.painting(elem):
        links.open_link(href)
    assert (browser.opened, clicks.hrefs) == ([], [href])


def test_a_link_outside_any_painted_block_is_dropped() -> None:
    browser = _Browser()
    links = MarkdownLinks(browser)
    links.open_link("docs/README.md")
    assert browser.opened == []


def test_the_painting_scope_ends_with_the_block() -> None:
    elem, clicks = _doc()
    links = MarkdownLinks(_Browser())
    with links.painting(elem):
        pass
    links.open_link("docs/README.md")
    assert clicks.hrefs == []


def test_the_scope_ends_even_when_painting_raises() -> None:
    elem, clicks = _doc()
    links = MarkdownLinks(_Browser())
    with pytest.raises(RuntimeError), links.painting(elem):
        raise RuntimeError
    links.open_link("docs/README.md")
    assert clicks.hrefs == []


def test_the_event_is_not_a_button_click() -> None:
    elem, _ = _doc()
    seen: list[object] = []
    elem.add_handler(ButtonClicked, seen.append)
    links = MarkdownLinks(_Browser())
    with links.painting(elem):
        links.open_link("a.md")
    assert seen == []
