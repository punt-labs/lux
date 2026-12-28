"""What kinds of element a frame holds, found once per scene."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal, Self, final

from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_header import PictureHeader
from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.wire.model.elements.image import ImageElement
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.split_pane import SplitPaneElement
from punt_lux.wire.model.elements.terminal import TerminalElement

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.display.replica.frame import Frame
    from punt_lux.wire.model import SceneMessage

__all__ = ["FrameContents"]


@dataclass(frozen=True, slots=True)
class _SceneContents:
    """What one scene shows that decides how its frame opens and scrolls.

    The Display receives each scene whole and never edits it, so the answers
    belong to the scene object: the tree is walked the first time the scene is
    asked about, never once per painted frame. The last few scenes are kept.
    """

    terminal: bool
    markdown: bool
    document: bool
    split: bool
    lone_picture: bool
    viewed: Extent  # the size of a lone picture that opens in the viewer

    KEPT: ClassVar[int] = 256
    # Keyed by identity; the scene is held beside its answers so its id stays its own.
    _MADE: ClassVar[OrderedDict[int, tuple[SceneMessage, _SceneContents]]] = (
        OrderedDict()
    )

    @classmethod
    def of(cls, scene: SceneMessage) -> _SceneContents:
        """Return what ``scene`` holds, walking it only the first time."""
        held = cls._MADE.get(id(scene))
        if held is None:
            held = cls._MADE[id(scene)] = (scene, cls._walked(scene))
            if len(cls._MADE) > cls.KEPT:
                cls._MADE.popitem(last=False)
        return held[1]

    @classmethod
    def _walked(cls, scene: SceneMessage) -> _SceneContents:
        walk = SceneTreeWalk()
        lone, viewed = False, Extent.unknown()
        match scene.elements:
            case [ImageElement() as picture]:
                lone = True
                if picture.width is None and picture.height is None:
                    viewed = PictureHeader(picture).size()
            case _:
                pass
        return cls(
            lone_picture=lone,
            viewed=viewed,
            terminal=walk.contains(scene.elements, TerminalElement),
            markdown=walk.contains(scene.elements, MarkdownElement),
            document=walk.any_where(scene.elements, cls._is_document),
            split=walk.contains(scene.elements, SplitPaneElement),
        )

    @staticmethod
    def _is_document(element: object) -> bool:
        return (
            isinstance(element, MarkdownElement)
            and element.features.document is not None
        )


@final
class FrameContents:
    """What the scenes of one frame hold, together."""

    _scenes: tuple[_SceneContents, ...]
    _layout: Literal["tab", "stack"]
    __slots__ = ("_layout", "_scenes")

    def __new__(
        cls,
        scenes: Iterable[SceneMessage],
        layout: Literal["tab", "stack"] = "tab",
    ) -> Self:
        self = super().__new__(cls)
        self._scenes = tuple(_SceneContents.of(scene) for scene in scenes)
        self._layout = layout
        return self

    @classmethod
    def of(cls, frame: Frame) -> Self:
        """Return what ``frame`` holds; its layout matters only with two scenes."""
        scenes = tuple(frame.scenes.values())
        return cls(scenes, frame.hints.layout if len(scenes) > 1 else "tab")

    @property
    def holds_terminal(self) -> bool:
        """Whether any scene shows a terminal."""
        return any(scene.terminal for scene in self._scenes)

    @property
    def holds_split(self) -> bool:
        """Whether any scene shows two panes with a divider between them."""
        return any(scene.split for scene in self._scenes)

    @property
    def holds_markdown(self) -> bool:
        """Whether any scene shows a markdown block."""
        return any(scene.markdown for scene in self._scenes)

    @property
    def holds_only_picture(self) -> bool:
        """Whether the frame holds one scene, and that scene one picture."""
        return len(self._scenes) == 1 and self._scenes[0].lone_picture

    @property
    def viewed_picture(self) -> Extent:
        """The room for the lone pictures shown in the viewer; unknown otherwise.

        Tabs that each hold one picture show one at a time, so the room is the
        widest and tallest of them.
        """
        sizes = [scene.viewed for scene in self._scenes if scene.viewed]
        is_one_at_a_time = len(self._scenes) == 1 or self._layout == "tab"
        if not (sizes and len(sizes) == len(self._scenes) and is_one_at_a_time):
            return Extent.unknown()
        return Extent(max(s.width for s in sizes), max(s.height for s in sizes))

    @property
    def holds_document(self) -> bool:
        """Whether any scene shows markdown as a document."""
        return any(scene.document for scene in self._scenes)
