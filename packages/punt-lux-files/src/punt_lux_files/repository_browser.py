"""One checkout being browsed: where the person is, and what the frame shows."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Self, final

from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.operations.render import FrameSpec, RenderRequest

from .browser_frame import BrowserFrame
from .folder_tree import FolderTree
from .history import History
from .link_target import LinkTarget
from .open_refused import OpenRefusedError
from .page import Page, PageElement
from .remembered_view import RememberedView
from .screen_text import ScreenText
from .trouble_log import TroubleLog

__all__ = ["Place", "RepositoryBrowser"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Place:
    """The page a person was on, to return to."""

    page: PageElement
    selected: str
    history: History


@final
class RepositoryBrowser:
    """The frame of one checkout: its history, open folders and last refusal.

    Every method that moves leaves the person where they were when the move is
    refused, and keeps the refusal's words for the frame.
    """

    _root: Path
    _memory: RememberedView
    _tree: FolderTree
    _unlisted: TroubleLog
    _page: PageElement
    _selected: str
    _refusal: str
    _is_loaded: bool
    _label: str
    __slots__ = (
        "_is_loaded",
        "_label",
        "_memory",
        "_page",
        "_refusal",
        "_root",
        "_selected",
        "_tree",
        "_unlisted",
    )

    def __new__(cls, root: Path, memory: RememberedView) -> Self:
        """Browse the checkout at ``root``; nothing is read until asked."""
        self = super().__new__(cls)
        self._root = root
        self._memory = memory
        self._selected = self._refusal = ""
        self._is_loaded = False
        self._label = str(ScreenText(root.name))
        self._unlisted = TroubleLog(logger, "Files not listed")
        return self

    @staticmethod
    def scene_id_for(root: Path) -> str:
        """Return the scene, frame and menu entry id of the checkout at ``root``."""
        digest = hashlib.sha256(str(root).encode(errors="surrogateescape"))
        return f"files-{digest.hexdigest()[:12]}"

    @property
    def scene_id(self) -> str:
        """Return this browser's scene id."""
        return self.scene_id_for(self._root)

    @property
    def is_open(self) -> bool:
        """Report whether the person left the frame open."""
        return self._memory.view.is_open

    @property
    def is_closed(self) -> bool:
        """Report whether the person closed the frame."""
        return self._memory.view.frame == "closed"

    def rename(self, label: str) -> None:
        """Title the frame ``label``, as the menu lists it."""
        self._label = label

    def hold(self) -> None:
        """Count a frame the Hub still holds as open, unless it was closed.

        Nothing is written while the state file is unread: the stand-in view
        would replace what it holds.
        """
        view = self._memory.view
        if self._memory.is_known and view.frame == "unseen":
            self._memory.keep(replace(view, frame="open"))

    def place(self) -> Place:
        """Return the page shown now."""
        self._ready()
        return Place(self._page, self._selected, self._memory.view.history)

    def return_to(self, place: Place) -> None:
        """Go back to ``place`` because what came after it could not be shown."""
        self._page, self._selected = place.page, place.selected
        self._memory.keep(replace(self._memory.view, history=place.history))
        self._refusal = "Not opened: the file could not be shown."

    def open(self) -> None:
        """Show the frame where it was left, on the README the first time."""
        self._memory.keep(replace(self._memory.view, frame="open"))
        self._load()

    def close(self) -> None:
        """Remember that the person closed the frame."""
        self._memory.keep(replace(self._memory.view, frame="closed"))

    def choose(self, node_id: str) -> None:
        """Open the file or folder clicked in the tree."""
        self._ready()
        self._relist()
        try:
            self._go(LinkTarget.from_path(self._root, node_id))
        except OpenRefusedError as refusal:
            self._refusal = str(refusal)

    def follow(self, document: str, href: str) -> None:
        """Open what ``href``, a link in ``document``, names."""
        self._ready()
        self._relist()
        try:
            self._go(LinkTarget.from_link(self._root, document, href))
        except OpenRefusedError as refusal:
            self._refusal = str(refusal)

    def back(self) -> None:
        """Return to the nearest earlier file that still opens."""
        self._move(History.back)

    def forward(self) -> None:
        """Return to the nearest later file that still opens."""
        self._move(History.forward)

    def toggle(self, folder: str, *, is_open: bool) -> None:
        """Remember a folder opened or closed in the tree."""
        view = self._memory.view
        others = view.open_folders - {folder}
        folders = others | {folder} if is_open else others
        self._memory.keep(replace(view, open_folders=folders))

    def flush(self) -> None:
        """Save a choice the state file does not hold yet."""
        self._memory.flush()

    def request(self) -> RenderRequest:
        """Return the request that shows the frame as it now stands."""
        self._ready()
        view = self._memory.view
        frame = BrowserFrame(
            scene_id=self.scene_id,
            nodes=self._tree.nodes(view.open_folders),
            selected=self._selected if self._tree.lists(self._selected) else "",
            listing_problem=self._tree.problem,
            path=str(ScreenText(view.history.current)),
            refusal=self._refusal,
            page=self._page,
            can_back=view.history.can_back,
            can_forward=view.history.can_forward,
        )
        return RenderRequest(
            scene_id=self.scene_id,
            elements=frame.elements(),
            frame=FrameSpec(
                frame_title=self._label, lifetime="owned", end_action="owner"
            ),
        )

    def _ready(self) -> None:
        if not self._is_loaded:
            self._load()

    def _relist(self) -> None:
        self._tree = FolderTree.of(self._root)
        self._unlisted.note(self._tree.cause)

    def _load(self) -> None:
        """Read the tree and the remembered file, or the README before any."""
        self._relist()
        self._is_loaded = True
        self._refusal = ""
        current = self._memory.view.history.current
        first = current or self._tree.readme("")
        self._selected = first
        self._page = TextElement(id="choose", content="Choose a file in the tree.")
        if first:
            try:
                self._visit(first)
            except OpenRefusedError as refusal:
                self._refusal = str(refusal)

    def _go(self, target: LinkTarget) -> None:
        if not target.is_folder:
            self._visit(target.path)
            return
        if readme := self._tree.readme(target.path):
            self._visit(readme)
        else:
            self._selected, self._refusal = target.path, ""
        self._reveal(target.path, is_folder=True)

    def _visit(self, path: str) -> None:
        self._page = Page.read(self._root, path).element
        self._selected, self._refusal = path, ""
        view = self._memory.view
        self._memory.keep(replace(view, history=view.history.visit(path)))
        self._reveal(path, is_folder=False)

    def _reveal(self, path: str, *, is_folder: bool) -> None:
        """Open the folders that lead to ``path``, and ``path`` if it is one."""
        parts = path.split("/") if path else []
        depth = len(parts) if is_folder else len(parts) - 1
        above = frozenset("/".join(parts[:n]) for n in range(1, depth + 1))
        view = self._memory.view
        self._memory.keep(replace(view, open_folders=view.open_folders | above))

    def _move(self, step: Callable[[History], History]) -> None:
        """Step through the history, passing over files that no longer open."""
        self._ready()
        view = self._memory.view
        history, passed = view.history, ""
        while (following := step(history)) != history:
            history = following
            try:
                page = Page.read(self._root, history.current).element
            except OpenRefusedError as refusal:
                passed = passed or str(refusal)
                continue
            self._page, self._selected, self._refusal = page, history.current, passed
            self._memory.keep(replace(view, history=history))
            self._relist()
            self._reveal(history.current, is_folder=False)
            return
        if passed:
            self._refusal = passed
