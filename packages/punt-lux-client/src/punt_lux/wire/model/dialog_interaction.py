"""A dialog's dismissal: the event the user's close sends and the handler that runs.

Kept apart from the other container events so no module holds more than three
classes. A close names the showing it closes, so the Hub drops a close of any
other showing of the same id.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal, Self

from punt_lux.wire.model.event_payload import EventPayload
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.stale_showing import StaleShowingError
from punt_lux.wire.model.wire_value import WireValue

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.dialog import DialogModel

__all__ = ["CloseModelOnClose", "DialogClosed"]


@dataclass(frozen=True, slots=True, init=False)
class DialogClosed:
    """A typed dismissal event for a ``dialog`` — the user closed it.

    Unlike the other container events it carries no selection payload: a close
    names only the showing it closes (``generation``, the number the Hub stamped
    when the dialog entered its scene); the Hub drops a close of any other
    showing. The Hub fires the dialog's built-in dismiss
    handler (``model.close`` -> ``mark_removed``) so the removal cascade drops the
    dialog from both tiers. Same ``init=False`` + ``__new__`` construction as the
    leaf events.
    """

    scene_id: SceneId
    element_id: ElementId
    owner_id: ClientId
    generation: int
    hub_token: str  # the Hub the Display's close is addressed to; "" off the Display
    kind: ClassVar[Literal["dialog_closed"]] = "dialog_closed"

    def __new__(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        generation: int,
        hub_token: str = "",
    ) -> Self:
        self = object.__new__(cls)
        object.__setattr__(self, "scene_id", scene_id)
        object.__setattr__(self, "element_id", element_id)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "generation", generation)
        object.__setattr__(self, "hub_token", hub_token)
        return self

    @classmethod
    def from_wire(
        cls,
        *,
        scene_id: SceneId,
        element_id: ElementId,
        owner_id: ClientId,
        value: object,
    ) -> Self:
        """Build the dismissal event; ``value`` is the generation it closes."""
        return cls(
            scene_id=scene_id,
            element_id=element_id,
            owner_id=owner_id,
            generation=WireValue(
                value, scene_id=scene_id, element_id=element_id
            ).as_int("a dialog_closed payload (int generation)"),
        )

    def require_showing(self, generation: int) -> None:
        """Raise unless this close names showing ``generation``.

        Raises:
            StaleShowingError: the close names a showing the Hub has replaced.
            WrongKindError: the close names a showing the Hub never made.
        """
        StaleShowingError.require_made(
            self.scene_id, self.element_id, self.generation, generation
        )
        StaleShowingError.require_current(self.generation, generation)

    def to_wire_value(self) -> object:
        """Return the wire value a close sends: the showing it closes."""
        return self.generation

    def to_payload(self) -> Mapping[str, object]:
        """Return the published payload: identity alone; the generation is plumbing."""
        return EventPayload.of(self, self.kind).to_mapping()


class CloseModelOnClose:
    """Serializable handler that closes a dialog's model when the user dismisses it.

    On the Hub it calls ``model.close``, whose removal cascade drops the dialog
    from the store; on the Display the group wrapping forwards the close to the
    Hub instead and this handler never runs.
    """

    _model: DialogModel

    def __new__(cls, model: DialogModel) -> Self:
        self = super().__new__(cls)
        self._model = model
        return self

    def __reduce__(self) -> tuple[object, ...]:
        return (object.__new__, (type(self),), {"_model": self._model})

    def __setstate__(self, state: dict[str, object]) -> None:
        for key, value in state.items():
            object.__setattr__(self, key, value)

    def __call__(self, _event: DialogClosed) -> None:
        self._model.close()
