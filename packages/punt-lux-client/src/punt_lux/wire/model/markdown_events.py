"""``MarkdownEvent`` — the three clicks a markdown element sends to the Hub."""

from __future__ import annotations

from punt_lux.wire.model.heading_interaction import HeadingClicked
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.wikilink_interaction import WikilinkClicked

__all__ = ["MarkdownEvent"]

type MarkdownEvent = LinkClicked | WikilinkClicked | HeadingClicked
