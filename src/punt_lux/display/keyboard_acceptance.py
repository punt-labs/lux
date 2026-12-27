"""KeyboardAcceptance -- whether a frame takes typed keys, from the kinds it holds."""

from __future__ import annotations

from collections import OrderedDict
from typing import TYPE_CHECKING, ClassVar, Self, cast, final

from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.wire.model.element_abc import Element as ABCElement

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.display.replica import Frame
    from punt_lux.wire.model import Element, SceneMessage

__all__ = ["KeyboardAcceptance"]


@final
class KeyboardAcceptance:
    """Decide whether a frame accepts keyboard input.

    The decision is one table keyed by element kind. A test holds the table to
    every migrated kind, so a new kind cannot ship without a decision. A frame
    accepts when any element it holds does; the answer is found once per scene,
    never once per painted frame.
    """

    # A kind that reads typed text. A table does not: a search box over one is an
    # ``input_text`` of its own.
    BY_KIND: ClassVar[dict[str, bool]] = {
        "terminal": True,
        "input_text": True,
        "input_number": True,
        "table": False,
        "text": False,
        "button": False,
        "checkbox": False,
        "dialog": False,
        "progress": False,
        "slider": False,
        "color_picker": False,
        "combo": False,
        "radio": False,
        "selectable": False,
        "group": False,
        "collapsing_header": False,
        "tab_bar": False,
        "modal": False,
        "window": False,
        "markdown": False,
        "spinner": False,
        "separator": False,
        "image": False,
        "tree": False,
        "plot": False,
        "draw": False,
        "log": False,
    }

    _KEPT: ClassVar[int] = 256
    # Keyed by scene identity; the scene is held beside its answer.
    _MEMO: ClassVar[OrderedDict[int, tuple[SceneMessage, bool]]] = OrderedDict()

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @classmethod
    def accepts_kind(cls, kind: str) -> bool:
        """Return whether an element of ``kind`` takes typed keys.

        Raises:
            KeyError: ``kind`` has no decision in the table.
        """
        return cls.BY_KIND[kind]

    def accepts_frame(self, frame: Frame) -> bool:
        """Return whether any scene of ``frame`` holds an element taking typed keys."""
        return self.accepts_scenes(frame.scenes.values())

    def accepts_scenes(self, scenes: Iterable[SceneMessage]) -> bool:
        """Return whether any of ``scenes`` holds an element taking typed keys."""
        return any(self._scene_accepts(scene) for scene in scenes)

    @classmethod
    def _takes_keys(cls, element: object) -> bool:
        return (
            isinstance(element, ABCElement)
            and cls.BY_KIND[cast("Element", element).kind]
        )

    @classmethod
    def _scene_accepts(cls, scene: SceneMessage) -> bool:
        held = cls._MEMO.get(id(scene))
        if held is None:
            answer = SceneTreeWalk().any_where(scene.elements, cls._takes_keys)
            held = cls._MEMO[id(scene)] = (scene, answer)
            if len(cls._MEMO) > cls._KEPT:
                cls._MEMO.popitem(last=False)
        return held[1]
