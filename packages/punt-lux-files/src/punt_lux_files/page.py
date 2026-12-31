"""Turn one file of a checkout into the element that shows it."""

from __future__ import annotations

import base64
import posixpath
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Self, final

from punt_lux.kernel.read_refusal import ReadRefusalError
from punt_lux.kernel.rooted_files import RootedFile, RootedFiles
from punt_lux.wire.model.elements.image import ImageElement, ImageFormat
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDocument,
    MarkdownSources,
)
from punt_lux.wire.model.elements.text import TextElement

from .headings import MarkdownHeadings
from .open_refused import OpenRefusedError
from .open_target import Landing
from .screen_text import ScreenText

if TYPE_CHECKING:
    from .checkout_view import CheckoutView

__all__ = ["Page", "PageElement", "Place"]

type PageElement = MarkdownElement | ImageElement | TextElement

_MARKDOWN: Final = frozenset({".md", ".markdown"})
# None: the renderer infers the encoding, which has no name on the wire.
_PICTURES: Final[dict[str, ImageFormat | None]] = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": None,
    ".bmp": None,
}
_LANGUAGES: Final = {
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    "rs": "rust",
    "sh": "bash",
    "yml": "yaml",
    "h": "c",
    "hpp": "cpp",
    "cc": "cpp",
}
_TEXT_LIMIT: Final = 1_000_000
_PICTURE_LIMIT: Final = 2_000_000
_MARKDOWN_LIMIT: Final = 2_000_000
# A larger file is named by its size alone: telling text from binary would mean
# reading all of it.
_LOOK_LIMIT: Final = 16_000_000
_HEAD: Final = 8192


@final
class Page:
    """One file as the element that shows it, or the notice that says why not."""

    _path: str
    _element: PageElement
    _withheld: str
    __slots__ = ("_element", "_path", "_withheld")

    def __new__(cls, path: str, element: PageElement, withheld: str = "") -> Self:
        """Pair a path from the root with the element that shows it.

        ``withheld`` says why ``element`` is a notice in place of the file.
        """
        self = super().__new__(cls)
        self._path = path
        self._element = element
        self._withheld = withheld
        return self

    @classmethod
    def read(cls, root: Path, path: str, *, hidden: bool = False) -> Self:
        """Read ``path``, a file below ``root``; ``hidden`` lets its name be hidden.

        Raises:
            OpenRefusedError: the file may not be read.
        """
        if root.resolve() != root:  # the window stays bound to its folder
            raise OpenRefusedError.root_moved()
        suffix = posixpath.splitext(path)[1].lower()
        try:
            found = RootedFiles(root, hidden=hidden).named(path)
            if suffix in _PICTURES:
                return cls(path, cls._picture(found, path, _PICTURES[suffix]))
            if suffix in _MARKDOWN:
                return cls._markdown(found, root, path)
            return cls._source(found, path)
        except ReadRefusalError as refusal:
            if refusal.reason == "too_large":
                return cls._notice(path, str(refusal))
            raise OpenRefusedError.below(root, refusal) from refusal

    @property
    def path(self) -> str:
        """Return the path from the root."""
        return self._path

    @property
    def withheld(self) -> str:
        """Return why the file is not shown; empty when it is."""
        return self._withheld

    @property
    def element(self) -> PageElement:
        """Return the element; its id follows the path, so each keeps its place."""
        return self._element

    def landing(self, heading: str, line: int) -> Landing:
        """Return where the page opens when ``heading`` and ``line`` are asked for.

        A line is one of a source file, the last when it is past the end. A
        document goes to the heading at or above it. Only a source file or a
        document has lines.
        """
        element = self._element
        if not line or not isinstance(element, MarkdownElement):
            return Landing(heading)
        if element.features.document is None:
            # A listing is its file between two fence lines.
            last = max(1, element.content.count("\n") - 1)
            return Landing(line=min(line, last))
        return self._under(element.content, line)

    @staticmethod
    def _under(content: str, line: int) -> Landing:
        """Return the heading at or above ``line``, or the top of the document."""
        above = MarkdownHeadings.of(content).at_or_above(line)
        if above is None:
            return Landing(no_heading=True)
        return Landing(above.slug, above.line)

    @classmethod
    def _picture(
        cls, found: RootedFile, path: str, format_: ImageFormat | None
    ) -> ImageElement:
        data = base64.b64encode(found.read(_PICTURE_LIMIT)).decode("ascii")
        return ImageElement(
            id=cls._id(path), data=data, format=format_, alt=str(ScreenText(path))
        )

    @classmethod
    def _markdown(cls, found: RootedFile, root: Path, path: str) -> Self:
        data = found.read(_MARKDOWN_LIMIT)
        if cls._is_binary(data):
            return cls._binary(path, len(data))
        features = MarkdownFeatures(
            document=MarkdownDocument(),
            sources=MarkdownSources(
                files_root=str(root), hidden=False, base=posixpath.dirname(path)
            ),
        )
        content = data.decode("utf-8-sig")
        element = MarkdownElement(id=cls._id(path), content=content, features=features)
        return cls(path, element)

    @classmethod
    def _source(cls, found: RootedFile, path: str) -> Self:
        data = found.read(_LOOK_LIMIT)
        if cls._is_binary(data):
            return cls._binary(path, len(data))
        if len(data) > _TEXT_LIMIT:
            raise ReadRefusalError.too_large(len(data))
        text = data.decode("utf-8-sig")  # a byte-order mark is not content
        # A fence the file cannot close: longer than any run of backticks in it.
        longest = max(map(len, re.findall("`+", text)), default=0)
        fence = "`" * max(3, longest + 1)
        suffix = posixpath.splitext(path)[1][1:].lower()
        # A suffix is the repository's text; only a plain word may follow a fence.
        language = _LANGUAGES.get(suffix, suffix if suffix.isalnum() else "")
        newline = "" if not text or text.endswith("\n") else "\n"
        element = MarkdownElement(
            id=cls._id(path),
            content=f"{fence}{language}\n{text}{newline}{fence}",
            features=MarkdownFeatures(fill=True),
        )
        return cls(path, element)

    @classmethod
    def _binary(cls, path: str, size: int) -> Self:
        if size < 1_000:
            shown = f"{size} bytes"
        elif size < 999_500:  # above this, kB would round to 1000
            shown = f"{size / 1_000:.0f} kB"
        else:
            shown = f"{size / 1_000_000:.1f} MB"
        return cls._notice(path, f"Binary file, {shown}.")

    @classmethod
    def _notice(cls, path: str, words: str) -> Self:
        # The path already stands above the page, so it is not said again.
        return cls(path, TextElement(id=cls._id(path), content=words), words)

    @staticmethod
    def _id(path: str) -> str:
        return f"page:{path}"

    @staticmethod
    def _is_binary(data: bytes) -> bool:
        if b"\x00" in data[:_HEAD]:
            return True
        try:
            data.decode()
        except UnicodeDecodeError:
            return True
        return False


@dataclass(frozen=True, slots=True)
class Place:
    """Where a person was, to return to when what came next cannot be shown."""

    page: Page
    selected: str
    view: CheckoutView
    is_loaded: bool  # False: nothing had been read, so ``page`` shows nothing
