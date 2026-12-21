"""The option groups of a markdown element: dialect, document, sources, fold, sizes.

Each group is a frozen value that owns its wire form. Its defaults are today's
behaviour, so an element that names no group encodes exactly as before, and
``to_dict`` omits whatever still has its default.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, Self, cast, final

from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.markdown_group_wire import GroupWire

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

__all__ = [
    "MarkdownDialect",
    "MarkdownDocument",
    "MarkdownFold",
    "MarkdownSizes",
    "MarkdownSources",
]

type HeadingFolding = Literal["plain", "foldable", "folded"]
type ScrollAnimation = Literal["follow_system", "always", "never"]

_HEADINGS: Final[tuple[HeadingFolding, ...]] = ("plain", "foldable", "folded")
_SCROLLS: Final[tuple[ScrollAnimation, ...]] = ("follow_system", "always", "never")
_HEADER_FACTORS: Final = (1.42, 1.33, 1.24, 1.15, 1.10, 1.05)


@final
class _Changed:
    """The fields of an option group that differ from their defaults, as JSON."""

    @staticmethod
    def of(value: DataclassInstance) -> dict[str, object]:
        """Return ``value``'s non-default fields; a tuple becomes a list."""
        out: dict[str, object] = {}
        for spec in fields(value):
            current = getattr(value, spec.name)
            if current != spec.default:
                out[spec.name] = (
                    list(cast("tuple[object, ...]", current))
                    if isinstance(current, tuple)
                    else current
                )
        return out


@dataclass(frozen=True, slots=True)
class MarkdownDialect:
    """What the markdown parser recognises.

    ``wikilinks`` turns ``[[target]]`` and ``[[target|label]]`` into links whose
    click reaches the agent as ``wikilink_clicked``. ``headings`` says whether
    headings are plain, carry a fold arrow (``foldable``, from
    ``foldable_min_level`` down) or open with every foldable heading folded.
    """

    latex: bool = True
    autolinks: bool = True
    hard_breaks: bool = False
    subscripts: bool = False
    superscripts: bool = False
    highlight: bool = True
    wikilinks: bool = False
    headings: HeadingFolding = "plain"
    foldable_min_level: int = 2

    @property
    def is_foldable(self) -> bool:
        """Whether headings carry a fold arrow."""
        return self.headings != "plain"

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return _Changed.of(self)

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
            headings=wire.choice("headings", default="plain", options=_HEADINGS),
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
    ``narrow_width`` is the width, in text lines' ems, under which the panel
    gives way to a line above the content.
    """

    toc: bool = True
    toc_min_headings: int = 3
    toc_max_level: int = 3
    narrow_width: float = 40.0
    search: bool = True
    scroll_animation: ScrollAnimation = "follow_system"
    scroll_animation_seconds: float = 0.3
    scroll_anchoring: bool = True
    lines: int = 30

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return _Changed.of(self)

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Decode the ``document`` object, refusing an unknown or mistyped option."""
        wire = GroupWire("document", raw)
        document = cls(
            toc=wire.flag("toc", default=True),
            toc_min_headings=wire.count("toc_min_headings", default=3, low=1, high=100),
            toc_max_level=wire.count("toc_max_level", default=3, low=1, high=6),
            narrow_width=wire.number("narrow_width", default=40.0, low=0.0, high=500.0),
            search=wire.flag("search", default=True),
            scroll_animation=wire.choice(
                "scroll_animation", default="follow_system", options=_SCROLLS
            ),
            scroll_animation_seconds=wire.number(
                "scroll_animation_seconds", default=0.3, low=0.0, high=5.0
            ),
            scroll_anchoring=wire.flag("scroll_anchoring", default=True),
            lines=wire.count("lines", default=30, low=8, high=200),
        )
        wire.done()
        return document


@dataclass(frozen=True, slots=True)
class MarkdownSources:
    """What the Display host may read for the markdown, off until named.

    ``files_root`` is an absolute directory on the Display host, never ``/``:
    images given as paths and ``![[file]]`` embeds are read from below it and
    nowhere else. ``image_urls`` lets the Display download ``http(s)`` images.
    """

    files_root: str = ""
    image_urls: bool = False

    def __post_init__(self) -> None:
        """Refuse a root that is relative, ``/`` or the home directory itself."""
        root = self.files_root
        if root and (root[0] != "/" or root.rstrip("/") in ("", str(Path.home()))):
            msg = (
                f"markdown sources.files_root {root!r} must be an absolute "
                "directory other than / or the home directory"
            )
            raise ElementWireContext.refusal(msg)

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return _Changed.of(self)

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
    animation_seconds: float = 0.25

    def to_dict(self) -> dict[str, object]:
        """Return the options that differ from the defaults."""
        return _Changed.of(self)

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Decode the ``fold`` object, refusing an unknown or mistyped option."""
        wire = GroupWire("fold", raw)
        fold = cls(
            start_folded=wire.flag("start_folded", default=False),
            fold_on_click_elsewhere=wire.flag("fold_on_click_elsewhere", default=False),
            animation_seconds=wire.number(
                "animation_seconds", default=0.25, low=0.0, high=5.0
            ),
        )
        wire.done()
        return fold


@dataclass(frozen=True, slots=True)
class MarkdownSizes:
    """The type sizes of the markdown, the font files staying rich_md's own.

    ``regular_size`` is the body size in pixels; ``header_size_factors`` scale
    it for headings 1 to 6; ``code_size_factor`` scales inline code and, while
    ``code_block_size_factor`` is negative, code blocks too.
    """

    regular_size: float = 16.0
    header_size_factors: tuple[float, ...] = _HEADER_FACTORS
    code_size_factor: float = 1.0
    code_block_size_factor: float = -1.0

    def to_dict(self) -> dict[str, object]:
        """Return the sizes that differ from the defaults."""
        return _Changed.of(self)

    @classmethod
    def from_wire(cls, raw: object) -> Self:
        """Decode the ``sizes`` object, refusing an unknown or mistyped option."""
        wire = GroupWire("sizes", raw)
        sizes = cls(
            regular_size=wire.number("regular_size", default=16.0, low=6.0, high=96.0),
            header_size_factors=wire.numbers(
                "header_size_factors", default=_HEADER_FACTORS, low=0.5, high=4.0
            ),
            code_size_factor=wire.number(
                "code_size_factor", default=1.0, low=0.1, high=4.0
            ),
            code_block_size_factor=wire.number(
                "code_block_size_factor", default=-1.0, low=-1.0, high=4.0
            ),
        )
        wire.done()
        return sizes
