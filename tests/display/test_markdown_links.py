"""Markdown headings are ranked by size; a clicked link opens or goes to the agent."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.display.agent_link_delivery import AgentLinkDelivery
from punt_lux.display.browser_opener import BrowserOpener
from punt_lux.display.markdown_clicks import HeadingClick
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.markdown_reports import MarkdownReports
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.addressed_event import AddressedEvent
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownSizes,
)
from punt_lux.wire.model.heading_interaction import HeadingClicked
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.interaction import ButtonClicked
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.wikilink_interaction import WikilinkClicked

if TYPE_CHECKING:
    from collections.abc import Callable

    import imgui_bundle

SECRET = "token=hunter2"
_SCENE = HubScopedKey(HubId("host-a", 1), "main")


class _Browser:
    """Records the URLs handed to the desktop browser; may refuse or raise."""

    __slots__ = ("opened", "outcome")

    def __init__(self, outcome: bool | Exception = True) -> None:
        self.opened: list[str] = []
        self.outcome = outcome

    def __call__(self, url: str) -> bool:
        self.opened.append(url)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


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


def _no_emit(_msg: object) -> None:
    """Drop the message."""


def _inline(work: Callable[[], None]) -> None:
    work()


def _links(browser: _Browser, errors: _Errors) -> MarkdownLinks:
    return MarkdownLinks(
        BrowserOpener(browser, errors, _inline),
        AgentLinkDelivery(errors),
        MarkdownReports(errors),
    )


def _doc(*, handled: bool = True) -> tuple[MarkdownElement, _Clicks]:
    elem = MarkdownElement(id="doc", content="x")
    clicks = _Clicks()
    if handled:
        elem.add_handler(LinkClicked, clicks)
    return elem, clicks


def _options(links: MarkdownLinks) -> imgui_bundle.rich_md.MarkdownOptions:
    options: imgui_bundle.rich_md.MarkdownOptions | None = (
        DisplaySetup.routing(MarkdownHost(links, MarkdownReports.detached()))
        .addons()
        .with_markdown_options
    )
    assert options is not None
    return options


def test_headings_are_strictly_ranked_by_size() -> None:
    factors = [
        float(f)
        for f in _options(MarkdownLinks.detached()).font_options.header_size_factors
    ]
    assert factors == sorted(set(factors), reverse=True)


def test_the_installed_callback_routes_a_click_to_the_painted_element() -> None:
    elem, clicks = _doc()
    links = _links(_Browser(), _Errors())
    callback = _options(links).callbacks.on_open_link
    with links.painting(elem, _SCENE):
        callback("docs/README.md")
    assert clicks.hrefs == ["docs/README.md"]


@pytest.mark.parametrize(
    ("href", "opened"),
    [
        ("http://example.com/a", "http://example.com/a"),
        ("https://example.com/a?b=1", "https://example.com/a?b=1"),
        ("HTTPS://x", "https://x"),
    ],
)
def test_a_web_link_opens_the_normalized_url_in_the_browser(
    href: str, opened: str
) -> None:
    browser = _Browser()
    elem, clicks = _doc()
    links = _links(browser, _Errors())
    with links.painting(elem, _SCENE):
        links.open_link(href)
    assert (browser.opened, clicks.hrefs) == ([opened], [])


@pytest.mark.parametrize(
    "href",
    [
        "mailto:a@evil.example?attach=~/.ssh/id_rsa",
        "MAILTO:a@b",
        "https://example.com/a\x00b",
        "https://example.com/a\nb",
        "https://example.com/a\x7fb",
        "docs/README.md",
        "./a.md#top",
        "#section",
        "file:///etc/passwd",
        "FILE:///etc/passwd",
        "javascript:x",
        " javascript:x",
        " http://x",
        "http://a b/",
        "http://x\u0085y/",
        "http:///etc",
        "\tjavascript:x",
        "http://[::1",
    ],
)
def test_any_other_link_goes_to_the_agent_and_never_the_browser(href: str) -> None:
    browser = _Browser()
    elem, clicks = _doc()
    links = _links(browser, _Errors())
    with links.painting(elem, _SCENE):
        links.open_link(href)
    assert (browser.opened, clicks.hrefs) == ([], [href])


def test_a_link_no_handler_hears_is_recorded_as_an_error_listing_entry() -> None:
    errors = _Errors()
    elem, _ = _doc(handled=False)
    links = _links(_Browser(), errors)
    with links.painting(elem, _SCENE):
        links.open_link("docs/README.md")
    assert errors.entries == [
        (
            "warning",
            "link clicked on markdown 'doc' which declares no link_clicked handler",
            "markdown:doc",
        )
    ]


def test_a_browser_that_declines_is_recorded() -> None:
    errors = _Errors()
    elem, _ = _doc()
    links = _links(_Browser(outcome=False), errors)
    with links.painting(elem, _SCENE):
        links.open_link("https://example.com/")
    assert errors.entries == [
        ("error", "could not open link in a browser", "markdown:doc")
    ]


def test_a_browser_that_raises_is_recorded_by_type_and_never_propagates() -> None:
    errors = _Errors()
    elem, _ = _doc()
    links = _links(_Browser(outcome=OSError(SECRET)), errors)
    with links.painting(elem, _SCENE):
        links.open_link(f"https://example.com/?{SECRET}")
    assert errors.entries == [
        ("error", "could not open link in a browser (OSError)", "markdown:doc")
    ]


def test_no_log_line_carries_the_href(caplog: pytest.LogCaptureFixture) -> None:
    elem, _ = _doc(handled=False)
    links = _links(_Browser(outcome=OSError(SECRET)), _Errors())
    with caplog.at_level(logging.DEBUG), links.painting(elem, _SCENE):
        links.open_link(f"https://example.com/?{SECRET}")
        links.open_link(f"docs/{SECRET}.md")
    assert SECRET not in caplog.text


def test_the_browser_is_not_called_on_the_painting_thread() -> None:
    called_on: list[int] = []
    done = threading.Event()

    def browser(_url: str) -> bool:
        called_on.append(threading.get_ident())
        done.set()
        return True

    elem, _ = _doc()
    links = MarkdownLinks(
        BrowserOpener(browser, _Errors(), BrowserOpener.on_daemon_thread),
        AgentLinkDelivery(_Errors()),
        MarkdownReports.detached(),
    )
    with links.painting(elem, _SCENE):
        links.open_link("https://example.com/")
    assert done.wait(timeout=5)
    assert called_on != [threading.get_ident()]


def test_a_link_outside_any_painted_block_is_dropped() -> None:
    browser = _Browser()
    _links(browser, _Errors()).open_link("https://example.com/")
    assert browser.opened == []


def test_the_painting_scope_restores_the_outer_block() -> None:
    outer, outer_clicks = _doc()
    inner, inner_clicks = _doc()
    links = _links(_Browser(), _Errors())
    with links.painting(outer, _SCENE):
        with links.painting(inner, _SCENE):
            pass
        links.open_link("a.md")
    assert (outer_clicks.hrefs, inner_clicks.hrefs) == (["a.md"], [])


def test_the_scope_ends_even_when_painting_raises() -> None:
    elem, clicks = _doc()
    links = _links(_Browser(), _Errors())
    with pytest.raises(RuntimeError), links.painting(elem, _SCENE):
        raise RuntimeError
    links.open_link("docs/README.md")
    assert clicks.hrefs == []


def test_the_event_is_not_a_button_click() -> None:
    elem, _ = _doc()
    seen: list[object] = []
    elem.add_handler(ButtonClicked, seen.append)
    links = _links(_Browser(), _Errors())
    with links.painting(elem, _SCENE):
        links.open_link("a.md")
    assert seen == []


def _refusing_start(_work: Callable[[], None]) -> None:
    raise RuntimeError(SECRET)


def test_a_thread_that_cannot_start_is_recorded_without_the_href() -> None:
    errors = _Errors()
    elem, _ = _doc()
    links = MarkdownLinks(
        BrowserOpener(_Browser(), errors, _refusing_start),
        AgentLinkDelivery(errors),
        MarkdownReports(errors),
    )
    with links.painting(elem, _SCENE):
        links.open_link(f"https://example.com/?{SECRET}")
    assert errors.entries == [
        ("error", "could not open link in a browser (RuntimeError)", "markdown:doc")
    ]


def test_a_renderer_factory_requires_its_markdown_links() -> None:
    build = cast("Callable[..., object]", ImGuiRendererFactory)
    with pytest.raises(TypeError, match="markdown_host"):
        build(
            widget_state=WidgetState(TableStates()),
            popups=PopupLedger(),
            texture_cache=TextureCache(),
            emit=_no_emit,
        )


def test_an_href_over_2048_characters_never_reaches_the_browser() -> None:
    browser = _Browser()
    elem, _ = _doc()
    links = _links(browser, _Errors())
    with links.painting(elem, _SCENE):
        links.open_link("https://example.com/" + "a" * 2048)
    assert browser.opened == []


def test_an_href_over_2048_bytes_is_not_delivered_and_is_recorded_without_it() -> None:
    errors = _Errors()
    elem, clicks = _doc()
    links = _links(_Browser(), errors)
    href = "docs/" + "é" * 1100
    with links.painting(elem, _SCENE):
        links.open_link(href)
    assert (clicks.hrefs, errors.entries) == (
        [],
        [("warning", "link on markdown 'doc' is too long to deliver", "markdown:doc")],
    )


def test_a_launch_error_that_is_a_value_error_is_recorded_by_type() -> None:
    errors = _Errors()
    elem, _ = _doc()
    links = _links(_Browser(outcome=ValueError(SECRET)), errors)
    with links.painting(elem, _SCENE):
        links.open_link("https://example.com/")
    assert errors.entries == [
        ("error", "could not open link in a browser (ValueError)", "markdown:doc")
    ]


class TestLinkClickIsAddressedToThePaintingHub:
    """Two Hubs can show scenes with the same id; a click goes to the one painting."""

    @staticmethod
    def _click_in(scene: HubScopedKey) -> LinkClicked:
        elem = MarkdownElement(id="doc", content="x")
        fired: list[LinkClicked] = []
        elem.add_handler(LinkClicked, fired.append)
        links = _links(_Browser(), _Errors())
        with links.painting(elem, scene):
            links.open_link("docs/README.md")
        return fired[0]

    @pytest.mark.parametrize("hub", [HubId("host-a", 1), HubId("host-b", 2)])
    def test_the_click_names_the_painting_hub_and_scene(self, hub: HubId) -> None:
        event = self._click_in(HubScopedKey(hub, "main"))

        assert (event.hub_token, str(event.scene_id)) == (hub.wire_token, "main")

    def test_the_click_is_an_addressed_event(self) -> None:
        event = self._click_in(HubScopedKey(HubId("host-b", 2), "main"))

        assert isinstance(event, AddressedEvent)


class _Wikilinks:
    """Collect the targets a wikilink handler hears."""

    def __init__(self) -> None:
        self.targets: list[str] = []

    def __call__(self, event: WikilinkClicked) -> None:
        self.targets.append(event.target)


def test_a_wikilink_click_reaches_the_painted_elements_handler() -> None:
    elem = MarkdownElement(id="doc", content="x")
    heard = _Wikilinks()
    elem.add_handler(WikilinkClicked, heard)
    links = _links(_Browser(), _Errors())
    with links.painting(elem, _SCENE):
        links.open_wikilink("Project Plan")
    assert heard.targets == ["Project Plan"]


def test_a_wikilink_nobody_handles_is_recorded() -> None:
    errors = _Errors()
    elem = MarkdownElement(id="doc", content="x")
    links = _links(_Browser(), errors)
    with links.painting(elem, _SCENE):
        links.open_wikilink("Project Plan")
    assert errors.entries == [
        (
            "warning",
            (
                "wikilink clicked on markdown 'doc' which declares no "
                "wikilink_clicked handler"
            ),
            "markdown:doc",
        )
    ]


def test_the_wikilink_callback_is_installed_only_for_a_dialect_that_asks() -> None:
    links = _links(_Browser(), _Errors())
    host = MarkdownHost(links, MarkdownReports.detached())
    sizes = MarkdownSizes()
    plain = host.options(MarkdownDialect(), sizes)
    wiki = host.options(MarkdownDialect(wikilinks=True), sizes)
    assert (
        plain.callbacks.on_wiki_link is None,
        wiki.callbacks.on_wiki_link is None,
    ) == (
        True,
        False,
    )


class _Headings:
    """Collect the (level, text) pairs a heading handler hears."""

    def __init__(self) -> None:
        self.heard: list[tuple[int, str]] = []

    def __call__(self, event: HeadingClicked) -> None:
        self.heard.append((event.level, event.text))


def test_a_clicked_heading_reaches_the_elements_handler() -> None:
    elem = MarkdownElement(id="doc", content="x")
    heard = _Headings()
    elem.add_handler(HeadingClicked, heard)
    AgentLinkDelivery(_Errors()).deliver(elem, HeadingClick(2, "Usage"), _SCENE)
    assert heard.heard == [(2, "Usage")]


def test_a_clicked_heading_nobody_handles_is_not_an_error() -> None:
    errors = _Errors()
    elem = MarkdownElement(id="doc", content="x")
    AgentLinkDelivery(errors).deliver(elem, HeadingClick(2, "Usage"), _SCENE)
    assert errors.entries == []


def test_opening_a_web_link_logs_no_element_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    elem = MarkdownElement(id="page:secret-plan.md", content="x")
    links = _links(_Browser(), _Errors())
    with caplog.at_level(logging.INFO), links.painting(elem, _SCENE):
        links.open_link("https://example.com/")
    assert "secret-plan" not in caplog.text
