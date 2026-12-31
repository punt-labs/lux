"""The refusal to open a file or folder."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, Self, final

from punt_lux.kernel.read_refusal import ReadReason, ReadRefusalError

from .screen_text import ScreenText

__all__ = ["OpenRefusedError"]


@final
class OpenRefusedError(Exception):
    """A file or folder was not opened; ``str()`` is the line to show."""

    # Both constructor values stay in ``args``, so a copied refusal keeps them.
    def __str__(self) -> str:
        """Return the words to show."""
        return str(self.args[0])

    @property
    def reason(
        self,
    ) -> ReadReason | Literal["unsupported_link", "unsendable", "no_readme"]:
        """Return which rule refused."""
        reason: ReadReason | Literal["unsupported_link", "unsendable", "no_readme"]
        reason = self.args[1]
        return reason

    @property
    def code(self) -> Literal["not_found", "rejected"]:
        """Return the code a relayed request is answered with."""
        return "not_found" if self.reason == "missing" else "rejected"

    @classmethod
    def from_read(cls, refusal: ReadRefusalError) -> Self:
        """Word a refused read, with any file name in it made safe to draw."""
        return cls(str(ScreenText(str(refusal))), refusal.reason)

    @classmethod
    def below(cls, root: Path, refusal: ReadRefusalError) -> Self:
        """Word a read refused below ``root``, which need not be a repository."""
        words = str(ScreenText(str(refusal)))
        leaves = refusal.reason in ("outside", "link_out")
        if leaves and not os.path.lexists(root / ".git"):
            words = words.removesuffix("repository.") + "folder."
        return cls(words, refusal.reason)

    @classmethod
    def home_folder(cls) -> Self:
        """Refuse the home folder, and a file directly in it."""
        words = "Not opened: Files does not open your home folder or a file in it."
        return cls(words, "home")

    @classmethod
    def root_moved(cls) -> Self:
        """Refuse to read through a folder that was replaced by a link."""
        words = "Not opened: this folder is now a link to another place."
        return cls(words, "link_out")

    @classmethod
    def no_readme(cls) -> Self:
        """Say a linked folder has nothing to show."""
        return cls("Not opened: that folder has no README.", "no_readme")

    @classmethod
    def unshown(cls) -> Self:
        """Say the Hub would not take the page."""
        return cls("Not opened: the file could not be shown.", "unreadable")

    @classmethod
    def unsupported_link(cls) -> Self:
        """Refuse an address that names no file, such as ``mailto:``."""
        words = "Not opened: Files does not open that kind of link."
        return cls(words, "unsupported_link")

    @classmethod
    def unsendable_name(cls) -> Self:
        """Refuse a name that cannot be sent, or would rewrite what prints it."""
        words = "Not opened: its name is not UTF-8 or holds control characters."
        return cls(words, "unsendable")
