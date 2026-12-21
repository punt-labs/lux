"""The files markdown may read on the Display host: one directory, nothing outside."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from punt_lux.display.markdown_reports import MarkdownReports

__all__ = ["MarkdownFiles"]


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

    A path that leaves the root (``..``, an absolute path, a symlink out) is
    refused, as is a file of another type or over the size cap. Each refusal is
    recorded once for the element, with its reason; nothing here logs, because
    the reads sit under the paint call.
    """

    _root: Path
    _refusals: _Refusals
    __slots__ = ("_refusals", "_root")

    IMAGE_SUFFIXES: ClassVar[frozenset[str]] = frozenset(
        {".png", ".jpg", ".jpeg", ".gif", ".bmp"}
    )
    TEXT_SUFFIXES: ClassVar[frozenset[str]] = frozenset(
        {".md", ".markdown", ".txt", ".py", ".c", ".cc", ".cpp", ".cxx", ".h"}
        | {".hh", ".hpp", ".glsl", ".vert", ".frag", ".js", ".mjs"}
    )
    MAX_BYTES: ClassVar[int] = 2_000_000

    def __new__(cls, root: str, reports: MarkdownReports, elem_id: str) -> Self:
        self = super().__new__(cls)
        self._root = Path(root).resolve()
        self._refusals = _Refusals(reports, elem_id)
        return self

    def image(self, name: str) -> Path | None:
        """Return the file an image name refers to, or None when it may not be read."""
        return self._allowed(self._root / name, self.IMAGE_SUFFIXES, name)

    @classmethod
    def is_barred(cls, root: str, name: str) -> bool:
        """Return whether an image ``name`` under ``root`` is barred by policy.

        Policy bars a file wherever it is; absence is not a bar, since the file
        may be written later.
        """
        base = Path(root).resolve()
        try:
            resolved = (base / name).resolve()
        except (OSError, ValueError):
            return True
        return bool(
            cls._where(resolved, base)
            or resolved.suffix.lower() not in cls.IMAGE_SUFFIXES
        )

    def text(self, path: str) -> str | None:
        """Return the text of ``path`` (an embed target), or None when unreadable."""
        found = self._allowed(Path(path), self.TEXT_SUFFIXES, path)
        if found is None:
            return None
        try:
            return found.read_text(encoding="utf-8", errors="replace")
        except OSError:
            self._refusals.record(path, "cannot be read")
            return None

    def _allowed(
        self, candidate: Path, suffixes: frozenset[str], shown: str
    ) -> Path | None:
        """Return ``candidate`` resolved, only if it is a small file below the root."""
        try:
            resolved = candidate.resolve()
            reason = self._reason(resolved, self._root, suffixes)
        except (OSError, ValueError):
            self._refusals.record(shown, "cannot be read")
            return None
        if reason:
            self._refusals.record(shown, reason)
            return None
        return resolved

    @classmethod
    def _reason(cls, resolved: Path, root: Path, suffixes: frozenset[str]) -> str:
        """Return why ``resolved`` may not be read, or ``""`` when it may."""
        return cls._where(resolved, root) or cls._what(resolved, suffixes)

    @staticmethod
    def _where(resolved: Path, root: Path) -> str:
        if Path.home().is_relative_to(root):
            return "is refused: sources.files_root holds the home directory"
        if not resolved.is_relative_to(root):
            return "is outside sources.files_root"
        return ""

    @classmethod
    def _what(cls, resolved: Path, suffixes: frozenset[str]) -> str:
        if resolved.suffix.lower() not in suffixes:
            return "is not a supported file type"
        if not resolved.is_file():
            return "was not found"
        if resolved.stat().st_size > cls.MAX_BYTES:
            return "is too large"
        return ""
