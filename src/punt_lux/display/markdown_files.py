"""The files markdown may read on the Display host: one directory, nothing outside."""

from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Final, Self, final

from punt_lux.kernel.read_refusal import ReadReason, ReadRefusalError
from punt_lux.kernel.rooted_files import RootedFiles

if TYPE_CHECKING:
    from punt_lux.display.markdown_reports import MarkdownReports
    from punt_lux.kernel.rooted_files import RootedFile
    from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSources

__all__ = ["MarkdownFiles"]

# The screen words name a repository; an agent's element names a files_root.
_PHRASES: Final[dict[ReadReason, str]] = {
    "outside": "is outside sources.files_root",
    "link_out": "is outside sources.files_root",
    "home": "is refused: sources.files_root holds the home directory",
    "hidden": "is hidden",
    "missing": "was not found",
    "denied": "cannot be read",
    "not_file": "was not found",
    "not_folder": "was not found",
    "too_large": "is too large",
    "unreadable": "cannot be read",
}


@final
class _Refusals:
    """Records why a file was refused, once per element and name."""

    _reports: MarkdownReports
    _elem_id: str
    __slots__ = ("_elem_id", "_reports")

    def __new__(cls, reports: MarkdownReports, elem_id: str) -> Self:
        self = super().__new__(cls)
        self._reports = reports
        self._elem_id = elem_id
        return self

    def record(self, shown: str, reason: str) -> None:
        """Report that ``shown`` ``reason`` (once)."""
        self._reports.warn_once(
            shown, f"markdown file {shown!r} {reason}", self._elem_id
        )


@final
class MarkdownFiles:
    """Read text and images from below a root the agent's element named.

    Image names resolve from ``sources.base``; with ``sources.hidden`` off, a
    hidden file or folder is refused.

    A path that leaves the root is refused, as is a file of another type or over
    the size cap. Each refusal is recorded once for the element, with its
    reason; nothing here logs, because the reads sit under the paint call.
    """

    _files: RootedFiles
    _refusals: _Refusals
    __slots__ = ("_files", "_refusals")

    IMAGE_SUFFIXES: ClassVar[frozenset[str]] = frozenset(
        {".png", ".jpg", ".jpeg", ".gif", ".bmp"}
    )
    TEXT_SUFFIXES: ClassVar[frozenset[str]] = frozenset(
        {".md", ".markdown", ".txt", ".py", ".c", ".cc", ".cpp", ".cxx", ".h"}
        | {".hh", ".hpp", ".glsl", ".vert", ".frag", ".js", ".mjs"}
    )
    MAX_BYTES: ClassVar[int] = 2_000_000

    def __new__(
        cls, sources: MarkdownSources, reports: MarkdownReports, elem_id: str
    ) -> Self:
        self = super().__new__(cls)
        self._files = RootedFiles(
            sources.files_root, hidden=sources.hidden, base=sources.base
        )
        self._refusals = _Refusals(reports, elem_id)
        return self

    def image(self, name: str) -> Path | None:  # None: refused and recorded
        """Return the file an image name refers to, or None when it may not be read."""
        try:
            found = self._typed(self._files.base_path / name, self.IMAGE_SUFFIXES)
            if found is None:
                self._refusals.record(name, "is not a supported file type")
                return None
            found.require_file(self.MAX_BYTES)
        except ReadRefusalError as exc:
            self._refusals.record(name, _PHRASES[exc.reason])
            return None
        return found.path

    def is_barred(self, name: str) -> bool:
        """Return whether an image ``name`` is barred by policy.

        Policy bars a file wherever it is; absence is not a bar, since the file
        may be written later.
        """
        try:
            path = self._files.base_path / name
            return self._typed(path, self.IMAGE_SUFFIXES) is None
        except ReadRefusalError:
            return True

    def text(self, path: str) -> str | None:  # None: rich_md's "not embedded"
        """Return the text of ``path`` (an embed target), or None when unreadable."""
        try:
            found = self._typed(Path(path), self.TEXT_SUFFIXES)
            if found is None:
                self._refusals.record(path, "is not a supported file type")
                return None
            data = io.BytesIO(found.read(self.MAX_BYTES))
        except ReadRefusalError as exc:
            self._refusals.record(path, _PHRASES[exc.reason])
            return None
        # A text wrapper turns CRLF into newlines, as reading a text file does.
        return io.TextIOWrapper(data, encoding="utf-8", errors="replace").read()

    def _typed(self, path: Path, suffixes: frozenset[str]) -> RootedFile | None:
        """Return the file ``path`` reaches, or None when its type is not allowed."""
        found = self._files.at(path)
        return found if found.path.suffix.lower() in suffixes else None
