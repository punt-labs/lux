"""The title a program gave its terminal, as the name it stands for."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from punt_lux.pty.local_host import LocalHost
from punt_lux.pty.name_text import NameText


@dataclass(frozen=True, slots=True)
class ProgramTitle:
    """A title as a program set it: untrusted, and often decorated."""

    raw: str

    GLYPHS: ClassVar[tuple[tuple[int, int], ...]] = (
        (0x002A, 0x002A),
        (0x00B7, 0x00B7),
        (0x2022, 0x2022),
        (0x200D, 0x200D),
        (0x23E9, 0x23FA),
        (0x25A0, 0x25FF),
        (0x2600, 0x27BF),
        (0x2800, 0x28FF),
        (0x2B00, 0x2BFF),
        (0xFE0F, 0xFE0F),
        (0x1F300, 0x1FAFF),
    )
    # A remote shell's prompt: ``user@host: ~/dir``.
    _PROMPT: ClassVar[re.Pattern[str]] = re.compile(
        r"[\w.+-]+@(?P<host>[\w.-]+):\s*[~/].*"
    )
    _HOSTED: ClassVar[re.Pattern[str]] = re.compile(
        r"(?P<host>[^:]+?)\s*::\s*(?P<rest>.+)"
    )

    # A frame name's separator, which a title must not be able to imitate.
    _SEPARATOR: ClassVar[re.Pattern[str]] = re.compile(r"\s*:{2,}\s*")

    def label(self, host: LocalHost) -> str:
        """Return the name this title gives, or ``""`` when it gives none."""
        text = self._undecorated()
        hosted = self._HOSTED.fullmatch(text)
        if hosted and host.is_called(hosted["host"]):
            text = hosted["rest"]
        if prompt := self._PROMPT.fullmatch(text):
            text = prompt["host"]
        text = self._SEPARATOR.sub(": ", text)
        return NameText(text).name

    def _undecorated(self) -> str:
        """Return the title without the status glyphs at either end."""
        words = list(NameText(self.raw).words)
        while words and self._is_status(words[0]):
            del words[0]
        while words and self._is_status(words[-1]):
            del words[-1]
        return " ".join(words)

    @classmethod
    def _is_status(cls, word: str) -> bool:
        return all(
            any(low <= ord(char) <= high for low, high in cls.GLYPHS) for char in word
        )
