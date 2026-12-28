"""The git listing of a checkout as tree nodes."""

from __future__ import annotations

import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Final, Self, final

from punt_lux.wire.model.elements.tree_node import TreeNode

from .git_listing import GitListing
from .screen_text import ScreenText

__all__ = ["FolderTree"]

_READMES: Final = ("readme.md", "readme.markdown", "readme.txt", "readme")


@final
class FolderTree:
    """The listed files of one checkout, folder by folder.

    A node's id is its path from the root. Names starting with ``.`` are left
    out, as are names that are not UTF-8, which cannot be sent to the Display.
    """

    # Folder path ("" is the root) to its entries: name to "is a folder".
    _folders: Mapping[str, Mapping[str, bool]]
    _problem: str
    _cause: str
    __slots__ = ("_cause", "_folders", "_problem")

    def __new__(cls, root: Path, listing: GitListing) -> Self:
        """Arrange ``listing`` of the checkout at ``root`` into folders."""
        self = super().__new__(cls)
        folders: dict[str, dict[str, bool]] = {"": {}}
        for listed in listing.paths:
            path = listed.rstrip("/")
            parts = path.split("/")
            if any(part.startswith(".") for part in parts) or not cls._sendable(path):
                continue
            for depth, name in enumerate(parts[:-1]):
                folders.setdefault("/".join(parts[:depth]), {})[name] = True
            parent = folders.setdefault("/".join(parts[:-1]), {})
            # A submodule or nested repository is listed as one path.
            parent[parts[-1]] = parent.get(parts[-1], False) or cls._is_folder(
                root, path
            )
        self._folders = folders
        self._problem = listing.problem
        self._cause = listing.cause
        return self

    @classmethod
    def of(cls, root: Path) -> Self:
        """Read the tree of the checkout at ``root``."""
        return cls(root, GitListing.of(root))

    @property
    def problem(self) -> str:
        """Return the line to show about the listing, empty when it is complete."""
        return self._problem

    @property
    def cause(self) -> str:
        """Return why git gave no listing, in words for the log; empty if it did."""
        return self._cause

    def nodes(self, open_folders: frozenset[str] = frozenset()) -> tuple[TreeNode, ...]:
        """Return the root's nodes, folders first, with ``open_folders`` open."""
        return self._nodes("", open_folders)

    def lists(self, path: str) -> bool:
        """Report whether ``path``, a file or folder, is a node of the tree."""
        folder, _, name = path.rpartition("/")
        return name in self._folders.get(folder, {})

    def readme(self, folder: str) -> str:
        """Return the path of ``folder``'s README, empty when it has none."""
        files = {
            name.casefold(): name
            for name, is_folder in self._folders.get(folder, {}).items()
            if not is_folder
        }
        found = next((files[name] for name in _READMES if name in files), "")
        return self._joined(folder, found) if found else ""

    def _nodes(self, folder: str, open_folders: frozenset[str]) -> tuple[TreeNode, ...]:
        entries = sorted(
            self._folders.get(folder, {}).items(),
            key=lambda entry: (not entry[1], entry[0].casefold(), entry[0]),
        )
        return tuple(
            self._node(self._joined(folder, name), open_folders, is_folder=is_folder)
            for name, is_folder in entries
        )

    def _node(
        self, path: str, open_folders: frozenset[str], *, is_folder: bool
    ) -> TreeNode:
        children = self._nodes(path, open_folders) if is_folder else ()
        label = str(ScreenText(path.rpartition("/")[2]))
        if is_folder and not children:
            label += "/"  # with no arrow, the slash is what says it is a folder
        return TreeNode(
            label=label,
            id=path,
            children=children,
            open=path in open_folders,
        )

    @staticmethod
    def _joined(folder: str, name: str) -> str:
        return f"{folder}/{name}" if folder else name

    @staticmethod
    def _sendable(path: str) -> bool:
        return not any("\ud800" <= char <= "\udfff" for char in path)

    @staticmethod
    def _is_folder(root: Path, path: str) -> bool:
        """Report whether ``path`` is a folder, or a link to one inside ``root``.

        A link is never descended into: git lists nothing below it.
        """
        entry = root / path
        try:
            if not stat.S_ISLNK(mode := entry.lstat().st_mode):
                return stat.S_ISDIR(mode)
            target = entry.resolve()
            return target.is_relative_to(root.resolve()) and target.is_dir()
        except OSError:  # deleted but still tracked: a click says it is missing
            return False
