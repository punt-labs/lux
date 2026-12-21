"""``MarkdownContent`` — everything a markdown block shows, as one immutable value."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.elements.markdown_features import (
    PLAIN_FEATURES,
    MarkdownFeatures,
)
from punt_lux.wire.model.elements.patch_field import PatchField

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["MarkdownContent"]


@dataclass(frozen=True, slots=True)
class MarkdownContent:
    """The source, tooltip and capabilities of a markdown block.

    Each ``with_*`` method coerces a patch value and returns a new content with
    that one piece replaced. ``tooltip`` stays ``str | None``: absence is the
    documented contract for no tooltip.
    """

    content: str
    tooltip: str | None = None
    features: MarkdownFeatures = PLAIN_FEATURES

    def with_content(self, value: object) -> Self:
        """Return this content with the markdown source replaced."""
        return replace(self, content=PatchField("content").as_str(value))

    def with_tooltip(self, value: object) -> Self:
        """Return this content with the tooltip replaced."""
        return replace(self, tooltip=PatchField("tooltip").as_optional_str(value))

    def with_features(self, value: object) -> Self:
        """Return this content with every feature replaced from a wire object."""
        return replace(self, features=MarkdownFeatures.from_wire(value))

    def resolved(self) -> Mapping[str, object]:
        """Return the full resolved state, including defaulted fields."""
        return {
            "content": self.content,
            "tooltip": self.tooltip,
            **self.features.resolved(),
        }
