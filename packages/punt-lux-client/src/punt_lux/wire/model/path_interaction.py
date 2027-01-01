"""``PathClicked`` — the event a clicked file path in a terminal sends to the Hub.

The path is screen text, which any program can print, so the event carries it
as data alone: the Hub asks Files to open it and nothing runs it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Final, Literal, Self

from punt_lux.wire.model.event_payload import EventPayload
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.wire_value import WireValue

__all__ = ["MAX_PATH_CHARS", "PathClicked"]

# A path with its line and column, as far as the Display reads a run of text.
MAX_PATH_CHARS: Final = 1100
_EXPECTED: Final = "a path_clicked payload (a path of up to 1100 printable chars)"


@dataclass(frozen=True, slots=True, init=False)
class PathClicked:
    """A typed path-click event carrying the path as written on the screen."""

    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId
    path: str  # its line and column included; see __repr__
    hub_token: str  # the Hub the Display addresses it to; "" off the Display
    kind: ClassVar[Literal["path_clicked"]] = "path_clicked"

    def __new__(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        path: str,
        hub_token: str = "",
    ) -> Self:
        if not cls.accepts(path):
            raise WrongKindError.of(scene_id, element_id, _EXPECTED, "other text")
        self = object.__new__(cls)
        object.__setattr__(self, "scene_id", scene_id)
        object.__setattr__(self, "element_id", element_id)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "path", path)
        object.__setattr__(self, "hub_token", hub_token)
        return self

    @staticmethod
    def accepts(path: str) -> bool:
        """Return whether the event can carry ``path``.

        Whatever offers a path to click asks this first, so it never offers one
        the event would refuse.
        """
        return path.isprintable() and 0 < len(path) <= MAX_PATH_CHARS

    def __repr__(self) -> str:
        """Name the event without the path, so no log line carries screen text."""
        return f"PathClicked(element_id={self.element_id!r})"

    @classmethod
    def from_wire(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        value: object,
    ) -> Self:
        """Build the event from a wire payload; the payload is the path."""
        return cls(
            scene_id=scene_id,
            element_id=element_id,
            owner_id=owner_id,
            path=WireValue(value, scene_id=scene_id, element_id=element_id).as_str(
                _EXPECTED
            ),
        )

    def to_wire_value(self) -> object:
        """Return the wire value a path click sends: the path."""
        return self.path

    def to_payload(self) -> Mapping[str, object]:
        """Return the published payload: identity plus the clicked ``path``."""
        return EventPayload.of(self, self.kind).to_mapping(path=self.path)
