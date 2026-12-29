"""Lay out one browser's tree, buttons, refusal line and page."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.button_publish import ButtonPublish
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.elements.tree import TreeElement
from punt_lux.wire.model.elements.tree_node import TreeNode

from .page import PageElement
from .topics import Topic

__all__ = ["BrowserFrame"]

_TREE_SHARE: Final = 0.28  # of the width, until the person drags it
_AMBER: Final = "#AB7200"  # 4 to 1 or better on both themes' frame backgrounds


@dataclass(frozen=True, slots=True)
class BrowserFrame:
    """What one frame shows at this moment."""

    scene_id: str
    nodes: tuple[TreeNode, ...]
    selected: str  # a node id in ``nodes``, or empty
    listing_problem: str  # empty: the listing is complete
    path: str  # the open file as drawn, or empty
    refusal: str  # empty: nothing was refused
    page: PageElement
    can_back: bool
    can_forward: bool
    can_remove: bool = False  # listed on the menu only because it was opened by path
    heading: str = ""  # the slug a document page is to open at; empty: none

    def elements(self) -> list[dict[str, object]]:
        """Return the frame's element tree in wire form."""
        nav = [
            self._button("back", "< Back", Topic.BACK, enabled=self.can_back),
            self._button(
                "forward", "Forward >", Topic.FORWARD, enabled=self.can_forward
            ),
        ]
        if self.can_remove:
            label = "Remove from menu"
            nav.append(self._button("remove", label, Topic.REMOVE, enabled=True))
        path = TextElement(id="path", content=self.path, elide=True).to_dict()
        # A third button leaves too little beside it to read a path.
        if not self.can_remove:
            nav.append(path)
        side: list[dict[str, object]] = [self._group("nav", "columns", nav)]
        if self.can_remove and self.path:
            side.append(path)
        if self.refusal:
            side.append(self._line("refusal", self.refusal))
        side.append(self._page())
        left = [self._tree()]
        if self.listing_problem:
            left.insert(0, self._line("listing", self.listing_problem))
        halves = [
            self._group("left", "rows", left),
            self._group("side", "rows", side),
        ]
        split = self._group("files", "columns", halves) | {"split_ratio": _TREE_SHARE}
        return [split]

    def _tree(self) -> dict[str, object]:
        tree = TreeElement(
            id="tree",
            nodes=self.nodes,
            filter=True,
            selection_mode="single",
            selected_node_ids=frozenset({self.selected} if self.selected else ()),
        )
        return tree.to_dict() | {
            "handlers": [
                self._publishing("node_selected", Topic.CHOSE),
                self._publishing("node_toggled", Topic.TOGGLED),
            ]
        }

    def _page(self) -> dict[str, object]:
        if not isinstance(self.page, MarkdownElement):
            return self.page.to_dict()
        link = self._publishing("link_clicked", Topic.LINK)
        wire = self.page.to_dict() | {"handlers": [link]}
        document = self.page.features.document
        if self.heading and document is not None:
            wire["document"] = replace(document, start_at=self.heading).to_dict()
        return wire

    def _button(
        self, id_: str, label: str, topic: Topic, *, enabled: bool
    ) -> dict[str, object]:
        publish = ButtonPublish.from_wire(
            {"topic": topic.value, "payload": {"scene_id": self.scene_id}}
        )
        return ButtonElement(
            id=id_, label=label, disabled=not enabled, publish=publish
        ).to_dict()

    @staticmethod
    def _line(id_: str, words: str) -> dict[str, object]:
        return TextElement(id=id_, content=words, color=_AMBER).to_dict()

    @staticmethod
    def _publishing(event: str, topic: Topic) -> dict[str, object]:
        wrap = [{"decorator": "publish", "topics": [topic.value]}]
        return {"event": event, "factory": "noop", "wrap": wrap}

    @staticmethod
    def _group(
        id_: str, layout: str, children: list[dict[str, object]]
    ) -> dict[str, object]:
        return {"kind": "group", "id": id_, "layout": layout, "children": children}
