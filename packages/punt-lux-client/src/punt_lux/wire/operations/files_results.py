"""What the Files window says it opened."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

__all__ = ["FilesCheckouts", "FilesOpened", "FilesScenes"]


class FilesScenes(BaseModel):
    """Only this provider's live local scene identifiers."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    scene_ids: tuple[str, ...]


class FilesCheckouts(BaseModel):
    """Approved local checkout roots, without client or Room information."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    roots: tuple[str, ...]


class FilesOpened(BaseModel):
    """The folder or file now shown, as the Files daemon resolved it."""

    model_config = ConfigDict(frozen=True)

    path: str
    heading: str = ""  # the slug the page was asked to start at; empty: none
    line: int = 0  # the line shown, counted from 1; 0: none
    no_heading: bool = False  # a line was asked for and no heading is above it
    not_shown: str = ""  # why a notice stands in place of the file; empty: shown

    def told(self) -> str:
        """Return the words for the person or agent who asked."""
        if self.not_shown:
            return f"opened in Files, but not shown ({self.not_shown}): {self.path}"
        if self.no_heading:
            return (
                f"shown in Files: {self.path}, at the top; "
                "it has no heading on or above the line asked for"
            )
        # Files does not know which headings the page draws.
        unsure = "(the top if there is no such heading)"
        if self.line and self.heading:
            return (
                f"shown in Files: {self.path}, asked to start at #{self.heading} "
                f"on line {self.line}, the nearest heading at or above the line "
                f"asked for {unsure}"
            )
        if self.line:
            return f"shown in Files: {self.path}, at line {self.line}"
        if self.heading:
            return (
                f"shown in Files: {self.path}, asked to start at "
                f"#{self.heading} {unsure}"
            )
        return f"shown in Files: {self.path}"
