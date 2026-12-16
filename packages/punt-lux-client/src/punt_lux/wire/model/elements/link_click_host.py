"""``LinkClickHost`` — what an element answers when its links are clicked.

An element that renders links routes a click to the Hub as ``LinkClicked``. This
mixin owns that contract once: the click bucket's remote-dispatch spec, so the
element itself carries only its content. It holds no instance data (PY-IC-3).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec

__all__ = ["LinkClickHost"]


class LinkClickHost:
    """Mixin: an element whose rendered links fire ``LinkClicked``."""

    __slots__ = ()

    if TYPE_CHECKING:
        # Provided by the composing ``Element``.
        @property
        def id(self) -> str: ...

    def _remote_dispatch_specs(self) -> tuple[RemoteDispatchSpec, ...]:
        """Return the link bucket's spec, dispatched under the element id."""
        return (RemoteDispatchSpec(LinkClicked, self.id, "link_clicked"),)
