"""Define typed failures for invalid interaction dispatch.

``HubInteractionDispatch`` drops and logs most invalid interactions rather
than raising (the Display is a replica; there is nobody local to hand an
exception to). ``WrongKindError`` is the one domain-validation failure that
still raises, at the element-mutation call site (``wire_value.py``,
``event_handler_host.py``) rather than the dispatch itself.

Distinct from ``wire.model.error`` and ``wire.model.ownership``, which house
lookup/validation failures modeled as data (per PY-EH-8) rather than as
exceptions -- ``HubDisplay.apply`` itself enforces those same failures
by raising today, so the two families no longer split cleanly along
"apply returns this / interact raises that"; they remain separate
modules because they model the failure differently (value vs.
exception), not because of which call site produces each.
"""

from __future__ import annotations

from typing import Self, final

from punt_lux.wire.model.ids import ElementId, SceneId

__all__ = [
    "InteractionError",
    "WrongKindError",
]


class InteractionError(Exception):
    """Base class for every interaction domain failure."""

    def __str__(self) -> str:
        return self.__class__.__name__


@final
class WrongKindError(InteractionError):
    """Element's wire kind does not match the interaction value shape."""

    _scene_id: SceneId
    _element_id: ElementId
    _expected: str
    _got: str

    def __new__(cls, *args: object) -> Self:
        match args:
            case (str() as scene_id, str() as element_id, str() as want, str() as got):
                pass
            case _:
                msg = (
                    f"{cls.__name__} takes (scene_id, element_id, expected, got), "
                    f"all str, got {args!r}"
                )
                raise TypeError(msg)
        error = super().__new__(cls, *args)
        error._scene_id = SceneId(scene_id)
        error._element_id = ElementId(element_id)
        error._expected = want
        error._got = got
        return error

    @classmethod
    def of(
        cls, scene_id: SceneId, element_id: ElementId, expected: str, got: str
    ) -> Self:
        """Return the error for ``got`` fired at an element that wants ``expected``."""
        return cls(scene_id, element_id, expected, got)

    @classmethod
    def require_match(
        cls, scene_id: SceneId, element_id: ElementId, expected: str, got: str
    ) -> None:
        """Raise unless ``got`` is ``expected``: the invocation names another thing."""
        if got != expected:
            raise cls.of(scene_id, element_id, expected, got)

    @property
    def scene_id(self) -> SceneId:
        """The scene of the element."""
        return self._scene_id

    @property
    def element_id(self) -> ElementId:
        """The element that was fired at."""
        return self._element_id

    @property
    def expected(self) -> str:
        """The wire kinds the element answers to."""
        return self._expected

    @property
    def got(self) -> str:
        """What the invocation carried."""
        return self._got

    def __str__(self) -> str:
        return (
            f"element {self._element_id!r} in scene {self._scene_id!r}: "
            f"expected {self._expected}, got {self._got}"
        )
