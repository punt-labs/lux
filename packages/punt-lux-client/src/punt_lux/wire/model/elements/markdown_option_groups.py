"""The option groups of a markdown element: dialect, document, sources, fold.

Each group is a frozen value that owns its wire form. Its defaults are today's
behaviour, so an element that names no group encodes exactly as before, and
``to_dict`` omits whatever still has its default.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

from punt_lux.wire.model.elements.markdown_group_wire import GroupWire

__all__ = ["MarkdownDialect", "MarkdownDocument", "MarkdownFold", "MarkdownSources"]


@dataclass(frozen=True, slots=True)
class MarkdownDialect:
    """What the markdown parser recognises.

    ``wikilinks`` turns ``[[target]]`` and ``[[target|label]]`` into links whose
    click reaches the agent as ``wikilink_clicked``. ``foldable_headings`` puts a
    fold arrow beside each heading from ``foldable_min_level`` down.
    """

    latex: bool = True
    autolinks: bool = True
    hard_breaks: bool = False
    subscripts: bool = False
    superscripts: bool = False
    highlight: bool = True
    wikilinks: bool = False
    foldable_headings: bool = False
    foldable_min_level: int = 2

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return GroupWire.changed(self)

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Decode the ``dialect`` object, refusing an unknown or mistyped option."""
        wire = GroupWire("dialect", raw)
        dialect = cls(
            latex=wire.flag("latex", default=True),
            autolinks=wire.flag("autolinks", default=True),
            hard_breaks=wire.flag("hard_breaks", default=False),
            subscripts=wire.flag("subscripts", default=False),
            superscripts=wire.flag("superscripts", default=False),
            highlight=wire.flag("highlight", default=True),
            wikilinks=wire.flag("wikilinks", default=False),
            foldable_headings=wire.flag("foldable_headings", default=False),
            foldable_min_level=wire.count(
                "foldable_min_level", default=2, low=1, high=6
            ),
        )
        wire.done()
        return dialect


@dataclass(frozen=True, slots=True)
class MarkdownDocument:
    """Show the markdown as a document: a contents panel and Ctrl+F search.

    ``lines`` is the document's height in text lines when its frame sizes to
    content; a frame the user has sized gives the document all of its room.
    """

    toc: bool = True
    toc_min_headings: int = 3
    toc_max_level: int = 3
    search: bool = True
    foldable_headings: bool = False
    lines: int = 30

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return GroupWire.changed(self)

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Decode the ``document`` object, refusing an unknown or mistyped option."""
        wire = GroupWire("document", raw)
        document = cls(
            toc=wire.flag("toc", default=True),
            toc_min_headings=wire.count("toc_min_headings", default=3, low=1, high=100),
            toc_max_level=wire.count("toc_max_level", default=3, low=1, high=6),
            search=wire.flag("search", default=True),
            foldable_headings=wire.flag("foldable_headings", default=False),
            lines=wire.count("lines", default=30, low=8, high=200),
        )
        wire.done()
        return document


@dataclass(frozen=True, slots=True)
class MarkdownSources:
    """What the Display host may read for the markdown, off until named.

    ``files_root`` is an absolute directory on the Display host: images given as
    paths and ``![[file]]`` embeds are read from below it and nowhere else.
    ``image_urls`` lets the Display download ``http(s)`` images.
    """

    files_root: str = ""
    image_urls: bool = False

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return GroupWire.changed(self)

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Decode the ``sources`` object, refusing an unknown or mistyped option."""
        wire = GroupWire("sources", raw)
        sources = cls(
            files_root=wire.text("files_root", default=""),
            image_urls=wire.flag("image_urls", default=False),
        )
        wire.done()
        return sources


@dataclass(frozen=True, slots=True)
class MarkdownFold:
    """Fold the text to its first paragraph, or to a ``<!--more-->`` line."""

    start_folded: bool = False
    fold_on_click_elsewhere: bool = False

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return GroupWire.changed(self)

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Decode the ``fold`` object, refusing an unknown or mistyped option."""
        wire = GroupWire("fold", raw)
        fold = cls(
            start_folded=wire.flag("start_folded", default=False),
            fold_on_click_elsewhere=wire.flag("fold_on_click_elsewhere", default=False),
        )
        wire.done()
        return fold
