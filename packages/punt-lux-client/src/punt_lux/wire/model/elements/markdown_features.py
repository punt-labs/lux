"""``MarkdownFeatures`` — every optional capability of a markdown element."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Final, Literal, Self, cast

from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownDocument,
    MarkdownFold,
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

    def __post_init__(self) -> None:
        """Refuse a document that also folds, and a files root that is not absolute."""
        if self.document is not None and self.fold is not None:
            msg = "markdown 'document' and 'fold' cannot be combined"
            raise ElementWireContext.refusal(msg)
        root = self.sources.files_root
        if root[:1] not in ("", "/"):
            msg = f"markdown sources.files_root {root!r} must be absolute"
            raise ElementWireContext.refusal(msg)

    def to_dict(self) -> dict[str, object]:
        """Return the wire fields that differ from the defaults."""
        out: dict[str, object] = {}
        if self.dialect != MarkdownDialect():
            out["dialect"] = self.dialect.to_dict()
        if self.document is not None:
            out["document"] = self.document.to_dict()
        if self.fold is not None:
            out["fold"] = self.fold.to_dict()
        if self.sources != MarkdownSources():
            out["sources"] = self.sources.to_dict()
        if self.fenced:
            out["fenced"] = list(self.fenced)
        if not self.selectable:
            out["selectable"] = False
        return out

    @classmethod
    def from_wire(cls, value: object) -> Self:
        """Decode the feature fields of an element mapping."""
        if not isinstance(value, Mapping):
            msg = f"markdown 'features' must be an object, got {type(value).__name__}"
            raise ElementWireContext.refusal(msg)
        raw = cast("Mapping[str, object]", value)
        return cls(
            dialect=MarkdownDialect.from_wire(raw.get("dialect", {})),
            document=(
                None
                if raw.get("document") is None
                else MarkdownDocument.from_wire(raw["document"])
            ),
            fold=(
                None if raw.get("fold") is None else MarkdownFold.from_wire(raw["fold"])
            ),
            sources=MarkdownSources.from_wire(raw.get("sources", {})),
            fenced=cls._fenced(raw.get("fenced", [])),
            selectable=cls._selectable(raw.get("selectable", True)),
        )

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
        }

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
    def _selectable(raw: object) -> bool:
        if not isinstance(raw, bool):
            msg = (
                "markdown element 'selectable' must be a boolean, "
                f"got {type(raw).__name__}"
            )
            raise ElementWireContext.refusal(msg)
        return raw


# The features of a block that turns nothing on; frozen, so safely shared.
PLAIN_FEATURES: Final = MarkdownFeatures()
