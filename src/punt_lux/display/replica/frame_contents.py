"""What kinds of element a frame holds, found once per scene."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.terminal import TerminalElement

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model import SceneMessage

__all__ = ["FrameContents"]


@dataclass(frozen=True, slots=True)
class _SceneContents:
    """Whether one scene shows a terminal, markdown, or a markdown document.

    The Display receives each scene whole and never edits it, so the answers
    belong to the scene object: the tree is walked the first time the scene is
    asked about, never once per painted frame. The last few scenes are kept.
    """

    terminal: bool
    markdown: bool
    document: bool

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
        return cls(
            terminal=walk.contains(scene.elements, TerminalElement),
            markdown=walk.contains(scene.elements, MarkdownElement),
            document=walk.any_where(scene.elements, cls._is_document),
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
    __slots__ = ("_scenes",)

    def __new__(cls, scenes: Iterable[SceneMessage]) -> Self:
        self = super().__new__(cls)
        self._scenes = tuple(_SceneContents.of(scene) for scene in scenes)
        return self

    @property
    def holds_terminal(self) -> bool:
        """Whether any scene shows a terminal."""
        return any(scene.terminal for scene in self._scenes)

    @property
    def holds_markdown(self) -> bool:
        """Whether any scene shows a markdown block."""
        return any(scene.markdown for scene in self._scenes)

    @property
    def holds_document(self) -> bool:
        """Whether any scene shows markdown as a document."""
        return any(scene.document for scene in self._scenes)
