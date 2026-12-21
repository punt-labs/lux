"""``MarkdownClickHost`` — what a markdown element answers when its text is clicked.

A markdown element routes three kinds of click to the Hub: a link
(``LinkClicked``), a ``[[wikilink]]`` (``WikilinkClicked``) and a heading
(``HeadingClicked``). This mixin owns those contracts once: the remote-dispatch
specs of the three buckets, each dispatched under the element id, so the element
itself carries only its content. It holds no instance data (PY-IC-3).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.wire.model.heading_interaction import HeadingClicked
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec
from punt_lux.wire.model.wikilink_interaction import WikilinkClicked

__all__ = ["MarkdownClickHost"]


class MarkdownClickHost:
    """Mixin: an element whose rendered text fires link, wikilink and heading clicks."""

    __slots__ = ()

    if TYPE_CHECKING:
        # Provided by the composing ``Element``.
        @property
        def id(self) -> str: ...

    def _remote_dispatch_specs(self) -> tuple[RemoteDispatchSpec, ...]:
        """Return the click buckets' specs, each dispatched under the element id."""
        return (
            RemoteDispatchSpec(LinkClicked, self.id, "link_clicked"),
            RemoteDispatchSpec(WikilinkClicked, self.id, "wikilink_clicked"),
            RemoteDispatchSpec(HeadingClicked, self.id, "heading_clicked"),
        )
