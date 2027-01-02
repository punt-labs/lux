"""One checkout being browsed: where the person is, and what the frame shows."""

from __future__ import annotations

import hashlib
import logging
import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Self, final

from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.operations.render import FrameSpec, RenderRequest

from .browser_frame import BrowserFrame
from .folder_tree import FolderTree
from .history import History
from .link_target import LinkTarget
from .open_refused import OpenRefusedError
from .open_target import STAY, Arrival, Landing, OpenTarget
from .page import Page, Place
from .remembered_view import RememberedView
from .screen_text import ScreenText
from .trouble_log import TroubleLog

__all__ = ["RepositoryBrowser"]

logger = logging.getLogger(__name__)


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
    _page: Page
    _selected: str
    _refusal: str
    _is_loaded: bool
    _label: str
    _is_removable: bool
    __slots__ = (
        "_is_loaded",
        "_is_removable",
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
        self._is_loaded = self._is_removable = False
        self._page = Page("", TextElement(id="choose", content=""))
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

    @property
    def is_removable(self) -> bool:
        """Report whether the menu lists this root only because it was opened."""
        return self._is_removable

    def offer_removal(self, *, is_removable: bool) -> None:
        """Show, or hide, the button that takes this root off the menu."""
        self._is_removable = is_removable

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
        return self.mark()

    def mark(self) -> Place:
        """Return where the person is, reading and saving nothing new."""
        return Place(self._page, self._selected, self._memory.view, self._is_loaded)

    def return_to(self, place: Place) -> None:
        """Go back to ``place`` because what came after it could not be shown."""
        self._page, self._selected = place.page, place.selected
        self._is_loaded = place.is_loaded
        self._memory.keep(place.view)
        self._refusal = "Not opened: the file could not be shown."

    def open(self) -> None:
        """Show the frame where it was left, on the README the first time."""
        self._memory.keep(replace(self._memory.view, frame="open"))
        self._load()

    def open_at(self, target: OpenTarget) -> Arrival:
        """Open the frame on ``target``, and keep this root on the menu.

        Raises:
            OpenRefusedError: the file may no longer be read.
        """
        kept = replace(self._memory.view, frame="open", is_opened=True)
        if not target.is_folder:
            kept = kept.naming(target.path)
        self._relist(opening=True, named=kept.named)
        path = target.path
        if target.is_folder and path:
            path = self._tree.readme(path)
        # Read before anything is saved, so a refused open changes nothing.
        hidden = self._may_be_hidden(path, kept.named)
        page = Page.read(self._root, path, hidden=hidden) if path else self._page
        self._memory.keep(kept)
        self._settle()
        if path:
            self._arrive(page)
        elif target.path:
            self._selected, self._refusal = target.path, ""
        if target.is_folder:
            self._reveal(target.path, is_folder=True)
            return Arrival(not_shown=self._tree.why_empty)
        if withheld := page.withheld:
            return Arrival(not_shown=withheld.removesuffix("."))
        return Arrival(page.landing(target.heading, target.line))

    def release(self) -> None:
        """Forget that this root was opened by path."""
        view = self._memory.view
        self._memory.keep(replace(view, is_opened=False, frame="unseen"))

    def close(self) -> None:
        """Remember that the person closed the frame."""
        self._memory.keep(replace(self._memory.view, frame="closed"))

    def choose(self, node_id: str) -> None:
        """Open the file or folder clicked in the tree."""
        self._ready()
        self._relist()
        try:
            hidden = self._may_be_hidden(node_id, self._memory.view.named)
            self._go(LinkTarget.from_path(self._root, node_id, hidden=hidden))
        except OpenRefusedError as refusal:
            self._refusal = str(refusal)

    def follow(self, document: str, href: str) -> Landing:
        """Open what ``href``, a link in ``document``, names.

        Return where the page is to open.
        """
        self._ready()
        self._relist()
        try:
            target = LinkTarget.from_link(self._root, document, href)
            if not self._is_left_out(target):
                self._go(target)
            else:  # so a folder's README is found on disk
                file = target.readme(self._root) if target.is_folder else target
                self._show_linked(file.path)
        except OpenRefusedError as refusal:
            self._refusal = str(refusal)
            return STAY
        return STAY if target.is_folder else Landing(target.heading)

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

    def request(
        # None: nothing asked for, so the page stays where it is.
        self,
        *,
        landing: Landing | None = None,
        is_worth_a_look: bool = False,
    ) -> RenderRequest:
        """Return the request that shows the frame as it now stands.

        ``landing`` scrolls the page there and ``is_worth_a_look`` dots the
        window, each for this one request only: a later one must do neither.
        """
        self._ready()
        view = self._memory.view
        frame = BrowserFrame(
            scene_id=self.scene_id,
            nodes=self._tree.nodes(view.open_folders),
            selected=self._selected if self._tree.lists(self._selected) else "",
            listing_problem=self._tree.problem,
            path=str(ScreenText(view.history.current)),
            refusal=self._refusal,
            page=self._page.element,
            can_back=view.history.can_back,
            can_forward=view.history.can_forward,
            can_remove=self._is_removable,
            landing=landing or STAY,
        )
        return RenderRequest(
            scene_id=self.scene_id,
            elements=frame.elements(),
            worth_a_look=is_worth_a_look,
            frame=FrameSpec(
                frame_title=self._label, lifetime="owned", end_action="owner"
            ),
        )

    def _ready(self) -> None:
        if not self._is_loaded:
            self._load()

    def _is_left_out(self, target: LinkTarget) -> bool:
        """Report whether the tree leaves ``target`` out: hidden, or not listed."""
        if any(part.startswith(".") for part in target.path.split("/")):
            return True
        return target.is_folder and not self._tree.holds(target.path)

    def _may_be_hidden(self, path: str, named: tuple[str, ...]) -> bool:
        """Report whether ``path`` may be read though hidden.

        It must be one of ``named``, or lead to one, and still be no link: what
        replaced a named file was never named.
        """
        if path not in named and not any(n.startswith(f"{path}/") for n in named):
            return False
        return (self._root / path).resolve() == self._root / path

    def _read(self, path: str) -> Page:
        """Return the page of ``path``, hidden only if it was named."""
        hidden = self._may_be_hidden(path, self._memory.view.named)
        return Page.read(self._root, path, hidden=hidden)

    def _relist(self, *, opening: bool = False, named: tuple[str, ...] = ()) -> None:
        """List the tree; ``opening`` and ``named`` count what is about to be."""
        view = self._memory.view
        is_opened = opening or view.is_opened
        plain = is_opened and not os.path.lexists(self._root / ".git")
        shown = frozenset((*view.named, *named))
        self._tree = FolderTree.of(self._root, plain=plain, named=shown)
        self._unlisted.note(self._tree.cause)

    def _load(self) -> None:
        """Read the tree and the remembered file, or the README before any."""
        self._relist()
        self._settle()

    def _settle(self) -> None:
        """Show the remembered file, or the README, from the tree as listed."""
        self._is_loaded = True
        self._refusal = ""
        current = self._memory.view.history.current
        first = current or self._tree.readme("")
        self._selected = first
        choose = TextElement(id="choose", content="Choose a file in the tree.")
        self._page = Page(first, choose)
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

    def _show_linked(self, path: str) -> None:
        """Show a file the tree leaves out, linked from a document, and name it."""
        hidden = self._may_be_hidden(path, (path,))  # the link allowed it
        page = Page.read(self._root, path, hidden=hidden)
        self._memory.keep(self._memory.view.naming(path))  # only once read
        self._relist()
        self._arrive(page)

    def _visit(self, path: str) -> None:
        self._arrive(self._read(path))

    def _arrive(self, page: Page) -> None:
        path = page.path
        self._page = page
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
                page = self._read(history.current)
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
