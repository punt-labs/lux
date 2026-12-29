"""The listed files of a folder as tree nodes."""

from __future__ import annotations

import stat
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Final, Protocol, Self, final

from punt_lux.wire.model.elements.tree_node import TreeNode

from .git_listing import GitListing
from .plain_listing import PlainListing
from .screen_text import ScreenText

__all__ = ["FolderTree"]

_READMES: Final = ("readme.md", "readme.markdown", "readme.txt", "readme")
# Each nested node adds two levels of JSON, and the Hub refuses an element
# nested past its limit.
_MOST_FOLDERS: Final = 16
_MOVED: Final = "Cannot list files: this folder is now a link to another place."


class Listing(Protocol):
    """Paths below a root, and what to say when some are missing."""

    @property
    def paths(self) -> tuple[str, ...]: ...
    @property
    def problem(self) -> str: ...
    @property
    def cause(self) -> str: ...


@final
class FolderTree:
    """The listed files of one root, folder by folder.

    A node's id is its path from the root. Names starting with ``.`` are left
    out, as are names that are not UTF-8, which cannot be sent to the Display.
    Folders nest only so deep; the deepest lists everything below it flat.
    """

    # Folder path ("" is the root) to its entries: name to "is a folder".
    _folders: Mapping[str, Mapping[str, bool]]
    _problem: str
    _cause: str
    __slots__ = ("_cause", "_folders", "_problem")

    def __new__(
        cls, root: Path, listing: Listing, named: frozenset[str] = frozenset()
    ) -> Self:
        """Arrange ``listing`` of ``root`` into folders, with the files ``named``.

        A named file is shown even when the listing leaves it out.
        """
        self = super().__new__(cls)
        folders: dict[str, dict[str, bool]] = {"": {}}
        kept = (name for name in named if (root / name).is_file())
        for listed in (*listing.paths, *kept):
            path = listed.rstrip("/")
            parts = path.split("/")
            if not cls._shows(path, named):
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
    def of(
        cls, root: Path, *, plain: bool = False, named: frozenset[str] = frozenset()
    ) -> Self:
        """Read the tree of ``root``: by git, or with ``plain`` by walking it.

        ``root`` is a real path; once it is a link, nothing is listed.
        """
        if root.resolve() != root:
            moved = PlainListing(problem=_MOVED, cause="the folder is now a link")
            return cls(root, moved)
        listing = PlainListing.of(root) if plain else GitListing.of(root)
        return cls(root, listing, named)

    @property
    def problem(self) -> str:
        """Return the line to show about the listing, empty when it is complete."""
        return self._problem

    @property
    def why_empty(self) -> str:
        """Return why no file is listed, empty when some are or nothing is wrong."""
        if self._folders[""]:
            return ""
        return self._problem.removeprefix("Cannot list files: ").removesuffix(".")

    @property
    def cause(self) -> str:
        """Return why git gave no listing, in words for the log; empty if it did."""
        return self._cause

    def nodes(self, open_folders: frozenset[str] = frozenset()) -> tuple[TreeNode, ...]:
        """Return the root's nodes, folders first, with ``open_folders`` open."""
        return self._nodes("", open_folders, depth=1)

    def lists(self, path: str) -> bool:
        """Report whether ``path``, a file or folder, is a node of the tree."""
        folder, _, name = path.rpartition("/")
        if name not in self._folders.get(folder, {}):
            return False
        # Too deep to nest, only what has nothing under it is listed.
        return path.count("/") < _MOST_FOLDERS or not self._folders.get(path)

    def holds(self, folder: str) -> bool:
        """Report whether the listing holds ``folder``, at any depth; "" is the root."""
        return folder in self._folders or self.lists(folder)

    def readme(self, folder: str) -> str:
        """Return the path of ``folder``'s README, empty when it has none."""
        entries = self._folders.get(folder, {}).items()
        found = self.readme_among(name for name, is_folder in entries if not is_folder)
        return self._joined(folder, found) if found else ""

    @staticmethod
    def readme_among(names: Iterable[str]) -> str:
        """Return which of a folder's file ``names`` is its README, or empty."""
        files = {name.casefold(): name for name in names}
        return next((files[name] for name in _READMES if name in files), "")

    def _nodes(
        self, folder: str, open_folders: frozenset[str], *, depth: int
    ) -> tuple[TreeNode, ...]:
        """Return the nodes of ``folder``, whose entries are ``depth`` folders deep."""
        entries = sorted(
            self._folders.get(folder, {}).items(),
            key=lambda entry: (not entry[1], entry[0].casefold(), entry[0]),
        )
        nodes: list[TreeNode] = []
        for name, is_folder in entries:
            path = self._joined(folder, name)
            children: tuple[TreeNode, ...] = ()
            if is_folder and depth < _MOST_FOLDERS:
                children = self._nodes(path, open_folders, depth=depth + 1)
            elif is_folder:
                children = self._flat(path)
            node = self._node(name, path, children, is_folder=is_folder)
            nodes.append(replace(node, open=path in open_folders))
        return tuple(nodes)

    def _flat(self, folder: str) -> tuple[TreeNode, ...]:
        """Return all that is below ``folder``, each labelled with its path from it."""
        below = len(folder) + 1
        leaves: list[TreeNode] = []
        pending = [folder]
        while pending:
            holder = pending.pop()
            for name, is_folder in self._folders.get(holder, {}).items():
                path = self._joined(holder, name)
                if self._folders.get(path):
                    pending.append(path)
                    continue
                leaves.append(self._node(path[below:], path, (), is_folder=is_folder))
        return tuple(sorted(leaves, key=lambda n: (n.label.casefold(), n.id)))

    @staticmethod
    def _node(
        name: str, path: str, children: tuple[TreeNode, ...], *, is_folder: bool
    ) -> TreeNode:
        label = str(ScreenText(name))
        if is_folder and not children:
            label += "/"  # with no arrow, the slash is what says it is a folder
        return TreeNode(label=label, id=path, children=children)

    @staticmethod
    def _joined(folder: str, name: str) -> str:
        return f"{folder}/{name}" if folder else name

    @staticmethod
    def _shows(path: str, named: frozenset[str]) -> bool:
        """Report whether ``path`` gets a node: hidden only when it was named."""
        hidden = any(part.startswith(".") for part in path.split("/"))
        return ScreenText(path).is_sendable and (path in named or not hidden)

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
