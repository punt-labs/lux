"""What the Files window says it opened."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

__all__ = ["FilesOpened"]


class FilesOpened(BaseModel):
    """The folder or file now shown, as the Files daemon resolved it."""

    model_config = ConfigDict(frozen=True)

    path: str
    heading: str = ""  # the slug the page was asked to start at; empty: none
    not_shown: str = ""  # why a notice stands in place of the file; empty: shown

    def told(self) -> str:
        """Return the words for the person or agent who asked."""
        if self.not_shown:
            return f"opened in Files, but not shown ({self.not_shown}): {self.path}"
        if self.heading:  # Files does not know a document's headings
            return (
                f"shown in Files: {self.path}, asked to start at #{self.heading} "
                "(the top if there is no such heading)"
            )
        return f"shown in Files: {self.path}"
