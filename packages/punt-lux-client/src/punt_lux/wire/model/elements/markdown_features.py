"""``MarkdownFeatures`` — every optional capability of a markdown element."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from typing import Final, Literal, Self, cast

from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownDocument,
    MarkdownFold,
    MarkdownSizes,
    MarkdownSources,
)

__all__ = ["FencedKind", "MarkdownFeatures"]

type FencedKind = Literal["csv", "tsv"]

_FENCED_KINDS: Final[tuple[FencedKind, ...]] = ("csv", "tsv")


@dataclass(frozen=True, slots=True)
class MarkdownFeatures:
    """The wire fields a markdown element adds to ``content``.

    ``document`` and ``fold`` are absent for plain markdown, which is data: the
    markdown is neither a document nor a folding text. Every field's default is
    the element's behaviour before the field existed.
    """

    dialect: MarkdownDialect = field(default_factory=MarkdownDialect)
    document: MarkdownDocument | None = None  # absent: not a document
    fold: MarkdownFold | None = None  # absent: does not fold
    sources: MarkdownSources = field(default_factory=MarkdownSources)
    fenced: tuple[FencedKind, ...] = ()
    selectable: bool = True
    fill: bool = False  # a lone code listing takes the height its pane has left
    start_line: int = 0  # the line a filling listing opens at; 0: none
    sizes: MarkdownSizes = field(default_factory=MarkdownSizes)

    def __post_init__(self) -> None:
        """Refuse a document that also folds."""
        if self.document is not None and self.fold is not None:
            msg = "markdown 'document' and 'fold' cannot be combined"
            raise ElementWireContext.refusal(msg)

    def to_dict(self) -> dict[str, object]:
        """Return the wire fields that differ from the defaults."""
        # A group encodes {} when it holds only defaults and is then left out;
        # document and fold are present-or-absent, so an empty one still counts.
        groups = {
            "dialect": self.dialect.to_dict(),
            "sources": self.sources.to_dict(),
            "sizes": self.sizes.to_dict(),
            "fenced": list(self.fenced),
        }
        out: dict[str, object] = {key: wire for key, wire in groups.items() if wire}
        if self.document is not None:
            out["document"] = self.document.to_dict()
        if self.fold is not None:
            out["fold"] = self.fold.to_dict()
        if not self.selectable:
            out["selectable"] = False
        if self.fill:
            out["fill"] = True
        if self.start_line:
            out["start_line"] = self.start_line
        return out

    @classmethod
    def from_wire(cls, value: object) -> Self:
        """Decode the feature fields of an element mapping."""
        if not isinstance(value, Mapping):
            msg = f"markdown 'features' must be an object, got {type(value).__name__}"
            raise ElementWireContext.refusal(msg)
        raw = cast("Mapping[str, object]", value)
        if "start_at" in raw:
            msg = "markdown 'start_at' needs a document: put it in 'document'"
            raise ElementWireContext.refusal(msg)
        features = cls(
            dialect=MarkdownDialect.from_wire(raw.get("dialect", {})),
            document=cls._document(raw.get("document")),
            fold=cls._fold(raw.get("fold")),
            sources=MarkdownSources.from_wire(raw.get("sources", {})),
            fenced=cls._fenced(raw.get("fenced", [])),
            selectable=cls._flag("selectable", raw.get("selectable", True)),
            fill=cls._flag("fill", raw.get("fill", False)),
            start_line=cls._line(raw.get("start_line", 0)),
            sizes=MarkdownSizes.from_wire(raw.get("sizes", {})),
        )
        for msg in features.errors():
            raise ElementWireContext.refusal(msg)
        return features

    def errors(self) -> tuple[str, ...]:
        """Return why these features cannot be shown together; empty when they can.

        Not checked on construction: a patch sets one field at a time.
        """
        if self.start_line and not self.fill:
            msg = "markdown 'start_line' needs a listing that fills: add 'fill': true"
            return (msg,)
        return ()

    def with_dialect(self, value: object) -> Self:
        """Return these features with the dialect replaced from a wire object."""
        return replace(self, dialect=MarkdownDialect.from_wire(value))

    def with_document(self, value: object) -> Self:
        """Return these features with the document replaced; ``None`` clears it."""
        return replace(self, document=self._document(value))

    def with_fold(self, value: object) -> Self:
        """Return these features with the fold replaced; ``None`` clears it."""
        return replace(self, fold=self._fold(value))

    def with_sources(self, value: object) -> Self:
        """Return these features with the sources replaced from a wire object."""
        return replace(self, sources=MarkdownSources.from_wire(value))

    def with_fenced(self, value: object) -> Self:
        """Return these features with the fenced block kinds replaced."""
        return replace(self, fenced=self._fenced(value))

    def with_selectable(self, value: object) -> Self:
        """Return these features with text selection switched."""
        return replace(self, selectable=self._flag("selectable", value))

    def with_fill(self, value: object) -> Self:
        """Return these features with filling switched."""
        return replace(self, fill=self._flag("fill", value))

    def with_start_line(self, value: object) -> Self:
        """Return these features opening at another line; 0 names none."""
        return replace(self, start_line=self._line(value))

    def with_sizes(self, value: object) -> Self:
        """Return these features with the type sizes replaced from a wire object."""
        return replace(self, sizes=MarkdownSizes.from_wire(value))

    @property
    def has_contents(self) -> bool:
        """Whether the markdown shows a contents panel beside its text."""
        return self.document is not None and self.document.toc

    def resolved(self) -> dict[str, object]:
        """Return every feature including the defaulted ones, for introspection."""
        return {
            "dialect": asdict(self.dialect),
            "document": None if self.document is None else asdict(self.document),
            "fold": None if self.fold is None else asdict(self.fold),
            "sources": asdict(self.sources),
            "fenced": list(self.fenced),
            "selectable": self.selectable,
            "fill": self.fill,
            "start_line": self.start_line,
            "sizes": asdict(self.sizes),
        }

    @staticmethod
    def _document(raw: object) -> MarkdownDocument | None:
        return None if raw is None else MarkdownDocument.from_wire(raw)

    @staticmethod
    def _fold(raw: object) -> MarkdownFold | None:
        return None if raw is None else MarkdownFold.from_wire(raw)

    @classmethod
    def _fenced(cls, raw: object) -> tuple[FencedKind, ...]:
        if not isinstance(raw, list):
            msg = f"markdown element 'fenced' must be a list, got {type(raw).__name__}"
            raise ElementWireContext.refusal(msg)
        return tuple(cls._fenced_kind(item) for item in cast("list[object]", raw))

    @staticmethod
    def _fenced_kind(item: object) -> FencedKind:
        for kind in _FENCED_KINDS:
            if kind == item:
                return kind
        msg = f"markdown 'fenced' entry {item!r} is not one of {list(_FENCED_KINDS)}"
        raise ElementWireContext.refusal(msg)

    @staticmethod
    def _line(raw: object) -> int:
        if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
            msg = f"markdown element 'start_line' must be 0 or a line, got {raw!r}"
            raise ElementWireContext.refusal(msg)
        return raw

    @staticmethod
    def _flag(name: str, raw: object) -> bool:
        if not isinstance(raw, bool):
            msg = (
                f"markdown element {name!r} must be a boolean, got {type(raw).__name__}"
            )
            raise ElementWireContext.refusal(msg)
        return raw


# The features of a block that turns nothing on; frozen, so safely shared.
PLAIN_FEATURES: Final = MarkdownFeatures()
