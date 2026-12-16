"""ModalElement — a composite Element whose visibility is owned by a private model.

The interactive-composite shape, copied from ``DialogElement``: the private
``ModalModel`` holds visibility and the single dismiss verb; the ``ModalElement``
is the view (its ``open`` flag reflects the model, its ``_children()`` exposes the
popup body). Unlike a dialog its children are arbitrary ABC elements, not
model-bound controllers, so it recurses them through the shared container
dispatcher like ``GroupElement`` rather than decoding them against the model.

A user close routes to the Hub as a ``ModalClosed`` interaction (declared via
``_remote_dispatch_specs``), where the built-in dismiss handler drives
``model.close`` -> ``mark_removed``; the Element ABC's observer cascade then
removes the modal from both tiers — the same D21 removal path a dialog dismiss
uses. The codec body lives in ``modal_codec.py``; ``to_dict`` / ``from_dict``
stay here as short delegators so the structural ``wire.model.element.Element``
Protocol stays satisfied (PY-OO-2).
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, ClassVar, Literal, Self, cast

from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.modal_codec import JsonModalDecoder, JsonModalEncoder
from punt_lux.wire.model.elements.patch_field import PatchField
from punt_lux.wire.model.elements.window import WindowElement
from punt_lux.wire.model.handler_writes import HandlerWrites
from punt_lux.wire.model.patch_value_error import PatchValueError
from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec
from punt_lux.wire.model.validation import ValidationError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from punt_lux.wire.model.ids import ClientId, SceneId
    from punt_lux.wire.model.renderer import Emit, RendererFactory
    from punt_lux.wire.model.wire_event import WireEvent

__all__ = ["ModalElement", "ModalModel"]


class ModalModel:
    """The Modal's private visibility state and single dismiss verb.

    Owned by ``ModalElement`` — nothing outside the modal component constructs
    this or calls its methods. ``close`` reaches the Element ABC's
    ``mark_removed`` via the ``on_dismiss`` callback installed at construction,
    so the one removal mechanism (agent ``RemoveElement``, user dismiss,
    connection disconnect) stays shared.
    """

    _visible: bool
    _generation: int
    _on_dismiss: Callable[[], None]
    _before_change: Callable[[], None]

    def __new__(
        cls,
        *,
        visible: bool,
        generation: int,
        on_dismiss: Callable[[], None],
        before_change: Callable[[], None],
    ) -> Self:
        self = super().__new__(cls)
        self._visible = visible
        self._generation = generation
        self._on_dismiss = on_dismiss
        # Told before the model's own state moves, so a transaction in force can
        # checkpoint it: the model changes in place, with no patch to name it.
        self._before_change = before_change
        return self

    def __reduce__(self) -> tuple[object, ...]:
        """Support ``copy.deepcopy`` of the Hub's elements (scene snapshot)."""
        return (object.__new__, (type(self),), self.__dict__.copy())

    def __setstate__(self, state: dict[str, object]) -> None:
        """Restore instance state after ``copy.deepcopy``."""
        for key, value in state.items():
            object.__setattr__(self, key, value)

    @property
    def visible(self) -> bool:
        """Return whether the modal should currently be drawn."""
        return self._visible

    @property
    def generation(self) -> int:
        """Return the number of this showing; 0 until the Hub stamps it."""
        return self._generation

    def stamp_show(self, generation: int) -> None:
        """Record the Hub's number for this showing."""
        self._generation = generation

    def close(self) -> None:
        """Drop visibility and notify the owning Element through the callback."""
        self._before_change()
        self._visible = False
        self._on_dismiss()


class ModalElement(Element):
    """A composite Element whose visibility is owned by a private ModalModel.

    The modal renders only while the model reports ``visible``. Holds only ABC
    children — the render template calls ``child.render()``, which only ABC
    elements provide; the decoder guarantees this by decoding a ``modal`` onto
    this class only when its entire subtree is migrated-ABC.

    PY-TS-14: ``tooltip`` stays ``str | None`` — absence is the documented
    contract for an optional tooltip.
    """

    # The model changes in place, so a checkpoint of the modal copies it too.
    OWNED_PARTS: ClassVar[tuple[str, ...]] = ("_model",)
    _id: str
    _title: str
    _model: ModalModel
    _children_tuple: tuple[Element, ...]
    _tooltip: str | None
    _kind: Literal["modal"]

    # A window always floats top-level (see WindowElement), so nesting one in a
    # modal makes it escape while the modal blocks its escaped child — incoherent,
    # so forbidden at both boundaries anywhere in the subtree.
    _NO_WINDOW_IN_MODAL: ClassVar[str] = (
        "a window cannot nest inside a modal — a window always floats top-level; "
        "use group or collapsing_header for panels"
    )

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        title: str = "",
        open: bool = True,
        tooltip: str | None = None,
        generation: int = 0,
    ) -> Self:
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._title = title
        self._tooltip = tooltip
        self._children_tuple = ()
        self._kind = "modal"
        # ``open`` seeds the initial visibility; the user's only visibility
        # transition is the dismiss, which removes the modal via ``mark_removed``.
        self._model = ModalModel(
            visible=open,
            generation=generation,
            on_dismiss=self.mark_removed,
            before_change=partial(HandlerWrites.will_derive, self),
        )
        return self

    # -- read-only accessors -----------------------------------------------

    @property
    def id(self) -> str:
        """Return the modal's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["modal"]:
        """Return the wire discriminator — always ``"modal"``."""
        return self._kind

    @property
    def title(self) -> str:
        """Return the modal title text."""
        return self._title

    @property
    def generation(self) -> int:
        """Return the number of this showing; 0 until the Hub stamps it."""
        return self._model.generation

    def stamp_show(self, generation: int) -> None:
        """Record the Hub's number for this showing (see ``ShowStamped``)."""
        self._model.stamp_show(generation)

    @property
    def open(self) -> bool:
        """Return the modal's open flag — the view is a function of model state.

        Named for the wire field an agent sets and reads; it reflects the private
        model's visibility, which the dismiss flips to closed before removal.
        """
        return self._model.visible

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or ``None`` for no tooltip."""
        return self._tooltip

    @property
    def model(self) -> ModalModel:
        """Return the model — the display adapter reads visibility from it.

        The model is otherwise internal to the component; agents and renderers
        never construct it or call its methods except through the dismiss path.
        """
        return self._model

    @property
    def children(self) -> tuple[Element, ...]:
        """Return the modal's body children (read-only view)."""
        return self._children_tuple

    # ``_children()``, ``child_elements``, ``remove_child`` and factory
    # rebinding come from the Element ABC, backed by ``_children_tuple``.

    # -- decoder seam ------------------------------------------------------

    def install_children(self, children: tuple[Element, ...]) -> None:
        """Install the modal's body children after the model is bound.

        Used by ``JsonModalDecoder`` once the element exists. Calling twice
        replaces the previous children — the decoder owns the lifecycle.
        """
        self._children_tuple = children

    # -- minimal setters for the scene patch path --------------------------

    def _set_title(self, value: object) -> None:
        """Replace the modal title."""
        self._title = PatchField("title").as_str(value)

    def _set_tooltip(self, value: object) -> None:
        """Replace the tooltip text."""
        self._tooltip = PatchField("tooltip").as_optional_str(value)

    def build_remote_event(
        self,
        *,
        event_kind: str | None,
        scene_id: SceneId,
        owner_id: ClientId,
        value: object,
    ) -> WireEvent:
        """Build the event, refusing a close of a showing that is not this one."""
        event = super().build_remote_event(
            event_kind=event_kind, scene_id=scene_id, owner_id=owner_id, value=value
        )
        if isinstance(event, ModalClosed):
            event.require_showing(self._model.generation)
        return event

    def _remote_dispatch_specs(self) -> tuple[RemoteDispatchSpec, ...]:
        """Return the modal-closed bucket's spec under the element-id action."""
        return (RemoteDispatchSpec(ModalClosed, self.id, "modal_closed"),)

    # -- self-validation ---------------------------------------------------

    def validate(self) -> tuple[ValidationError, ...]:
        """Reject a ``window`` anywhere in the subtree (see ``_NO_WINDOW_IN_MODAL``)."""
        if self._first_window_descendant() is None:
            return ()
        return (ValidationError(self._id, self._kind, self._NO_WINDOW_IN_MODAL),)

    def _first_window_descendant(self) -> Element | None:
        """Return the first ``window`` anywhere in the subtree, or ``None``."""
        stack = list(self.child_elements())
        while stack:
            elem = stack.pop()
            if isinstance(elem, WindowElement):
                return elem
            stack.extend(elem.child_elements())
        return None

    # -- codec delegators --------------------------------------------------

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonModalEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a ModalElement from a JSON-decoded mapping.

        Recurses children through the shared container dispatcher, which rejects
        an unknown child kind (PY-EH-1). A wire ``publish`` handler resolves
        against a ``RaisingPublishSink`` so a stray publish on this no-tier path
        fails loud rather than silently.
        """
        modal = cast("Self", JsonModalDecoder.standalone(cls).decode(d))
        # The invariant rides with the decode boundary too (PY-EH-1): a modal
        # whose subtree nests a window is rejected here, not only at validate().
        if modal._first_window_descendant() is not None:
            raise PatchValueError(f"modal {modal.id!r}: {cls._NO_WINDOW_IN_MODAL}")
        return modal

    # -- introspection (Inspectable) ---------------------------------------

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state, including the model-derived open flag."""
        return {
            "title": self._title,
            "open": self._model.visible,
            "generation": self._model.generation,
            "children": [child.id for child in self._children_tuple],
            "tooltip": self._tooltip,
        }
