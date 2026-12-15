"""LinkTarget -- what a clicked href may do: open a browser, reach an agent."""

from __future__ import annotations

import pytest

from punt_lux.display.link_target import LinkTarget


@pytest.mark.parametrize(
    ("href", "url"),
    [
        ("http://example.com/a", "http://example.com/a"),
        ("https://example.com/a?b=1", "https://example.com/a?b=1"),
        ("HTTPS://x", "https://x"),
    ],
)
def test_a_web_href_gives_its_normalized_browser_url(href: str, url: str) -> None:
    assert LinkTarget(href).browser_url() == url


@pytest.mark.parametrize(
    "href",
    [
        "mailto:a@evil.example?attach=~/.ssh/id_rsa",
        "file:///etc/passwd",
        "javascript:x",
        "docs/README.md",
        "#section",
        "http://[::1",
        "https://example.com/a\x00b",
        "https://example.com/a\nb",
        "https://example.com/a\x7fb",
        "https://example.com/" + "a" * 2048,
        "http:",
        "http:///etc",
        "https://",
        " http://x",
        "http://a b/",
        "http://x\u0085y/",
        "http://x\u2028y/",
        "http://x\u2029y/",
        "http://x\u009fy/",
    ],
)
def test_any_other_href_is_refused_for_the_browser(href: str) -> None:
    with pytest.raises(ValueError, match="browser"):
        LinkTarget(href).browser_url()


def test_the_refusal_never_carries_the_href() -> None:
    with pytest.raises(ValueError, match="browser") as info:
        LinkTarget("mailto:secret@example.com").browser_url()
    assert "secret" not in str(info.value)


@pytest.mark.parametrize(
    ("href", "expected"),
    [("a" * 2048, True), ("a" * 2049, False), ("é" * 1025, False), ("é" * 1024, True)],
)
def test_an_href_is_deliverable_up_to_2048_bytes(href: str, expected: bool) -> None:
    assert LinkTarget(href).is_deliverable() is expected


def test_a_lone_surrogate_is_measured_not_raised() -> None:
    assert LinkTarget("\ud800").is_deliverable() is True


def test_the_href_is_kept_verbatim() -> None:
    assert LinkTarget(" docs/a.md ").href == " docs/a.md "
