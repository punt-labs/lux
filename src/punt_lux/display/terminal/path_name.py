"""Whether a piece of text reads as the name of a file or folder.

Lux underlines before it knows the file exists, so this prefers missing a rare
path to underlining prose.
"""

from __future__ import annotations

from typing import Final, Self, final

__all__ = ["PathName"]

_EXTENSIONS: Final = frozenset(
    {
        "py",
        "pyi",
        "ts",
        "tsx",
        "js",
        "jsx",
        "mjs",
        "json",
        "jsonl",
        "yaml",
        "yml",
        "toml",
        "ini",
        "cfg",
        "md",
        "rst",
        "txt",
        "tex",
        "sh",
        "bash",
        "zsh",
        "c",
        "h",
        "cc",
        "cpp",
        "hpp",
        "rs",
        "go",
        "java",
        "kt",
        "kts",
        "vue",
        "svelte",
        "bak",
        "gz",
        "swift",
        "rb",
        "php",
        "html",
        "css",
        "scss",
        "sql",
        "xml",
        "csv",
        "log",
        "lock",
        "env",
        "proto",
        "tf",
        "lua",
        "ex",
        "exs",
        "zig",
        "nix",
        "pdf",
        "png",
        "jpg",
        "svg",
    }
)
_BARE_NAMES: Final = frozenset(
    {
        "Makefile",
        "Dockerfile",
        "README",
        "LICENSE",
        "CHANGELOG",
        ".gitignore",
        ".env",
        ".envrc",
        ".dockerignore",
    }
)
_FORBIDDEN: Final = frozenset("$*?{}\\")
_MAX_CHARS: Final = 1024


@final
class PathName:
    """One candidate name, its line suffix already taken off."""

    _name: str
    __slots__ = ("_name",)

    def __new__(cls, name: str) -> Self:
        self = super().__new__(cls)
        self._name = name
        return self

    def is_path(self) -> bool:
        """Return whether the text reads as a path."""
        name = self._name
        if not 0 < len(name) <= _MAX_CHARS or _FORBIDDEN.intersection(name):
            return False
        if name.startswith(("@", "-", "//")):
            return False
        if name.startswith(("~/", "./", "../")):
            return len(name) > name.index("/") + 1
        if name.startswith("/"):
            return len(name.strip("/").split("/")) > 1 or self.is_known_file()
        return self._is_relative_path()

    def _is_relative_path(self) -> bool:
        name = self._name
        if self.is_known_file() or (name.endswith("/") and len(name) > 1):
            return True
        stem, dot, extension = name.rpartition("/")[2].rpartition(".")
        return "/" in name and bool(dot and stem) and extension[:1].isalpha()

    def is_known_file(self) -> bool:
        """Return whether the last part is a file name Lux knows by its ending."""
        last = self._name.rpartition("/")[2]
        stem, dot, extension = last.rpartition(".")
        known = bool(dot and stem) and extension.lower() in _EXTENSIONS
        return known or last in _BARE_NAMES
