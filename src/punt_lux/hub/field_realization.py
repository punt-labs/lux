"""Field-mutation realization behind the ``FieldRealization`` Protocol.

A field patch on an ABC element is realized in place: identity, handlers, and
observers survive the mutation. The realization stages the patch — rank a
candidate, commit — so the writer stages, validates, and commits a batch through a
single uniform loop. The batch's undo lives in the judge that sees every write.

Child-bearing fields (``children`` / ``tabs``) are refused before the seam and
deferred to ``show``.
"""

from __future__ import annotations

from copy import deepcopy
from typing import (
    TYPE_CHECKING,
    Protocol,
    Self,
    cast,
    final,
)

from punt_lux.hub.write_result import WriteRejected
from punt_lux.wire.model.element_abc import Element as AbcElement
from punt_lux.wire.model.handler_writes import HandlerWrites
from punt_lux.wire.model.nesting_cap import NestingCap
from punt_lux.wire.model.setter_priority import SetterPriority
from punt_lux.wire.model.validation import ValidationReport

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.element import Element as WireElement

__all__ = ["AbcFieldRealization", "FieldRealization"]


class FieldRealization(Protocol):
    """A staged field mutation: rank a candidate, or commit.

    The writer treats every target uniformly through this contract:
    ``rejection`` decides the batch before any ``commit`` runs.
    """

    def rejection(self) -> WriteRejected | None:
        """Return why the patch may not be written, or ``None`` if it may."""
        ...

    def current(self) -> WireElement:
        """Return the unmodified target from the store."""
        ...

    def projected(self) -> tuple[str, WireElement]:
        """Preview the target ID and resulting element without applying the patch."""
        ...

    def write(self) -> tuple[AbcElement, Mapping[str, object]]:
        """Return the element and mapping used to apply the patch."""
        ...

    def commit(self) -> None:
        """Apply the mutation in place."""
        ...


@final
class AbcFieldRealization:
    """Realize a field patch on an ABC element by in-place ``apply_patch``.

    The object *is* the identity, so mutating it in place preserves its handlers
    and observers and the change is visible through any parent that holds it.
    Validation, and the check that the scene would not nest too deeply, run on a
    throwaway deep copy so a rejected write never touches the element, and no
    observer hears of it.
    """

    _element: AbcElement
    _fields: Mapping[str, object]
    _patched: AbcElement | None
    __slots__ = ("_element", "_fields", "_patched")

    def __new__(cls, element: AbcElement, fields: Mapping[str, object]) -> Self:
        self = super().__new__(cls)
        self._element = element
        self._fields = fields
        self._patched = None  # PY-TS-14 OK: absent until first asked for
        return self

    def rejection(self) -> WriteRejected | None:
        """Return why these fields may not be written to the element, or ``None``.

        An unknown field (no ``_set_<field>`` setter), a setter that refuses a bad
        value, and a self-validation failure all surface here as the agent-facing
        reason; any other exception is an internal bug and propagates.
        """
        return self._unknown_field() or self._invalid_once_patched()

    def _unknown_field(self) -> WriteRejected | None:
        for key in self._fields:
            if SetterPriority.find_setter(self._element, key) is None:
                return WriteRejected(
                    f"cannot set unknown field {key!r} on element {self._element.id!r}"
                )
        return None

    def _invalid_once_patched(self) -> WriteRejected | None:
        try:
            errors = self._patched_copy().validate()
        except (ValueError, TypeError) as exc:
            return WriteRejected(str(exc))
        except RecursionError:  # a form too deep to even build is past the cap
            return WriteRejected(NestingCap.reason())
        return WriteRejected(ValidationReport(errors).describe()) if errors else None

    def current(self) -> WireElement:
        """Return the untouched element from the store."""
        return self._wire(self._element)

    def projected(self) -> tuple[str, WireElement]:
        """Preview the target ID and resulting element after the patch.

        A throwaway deep copy, made once and shared with ``rejection``: the element
        itself, and any observer of it, is untouched.
        """
        return self._element.id, self._wire(self._patched_copy())

    def write(self) -> tuple[AbcElement, Mapping[str, object]]:
        """Return the element and mapping used by the commit."""
        return self._element, self._fields

    @staticmethod
    def _wire(element: AbcElement) -> WireElement:
        """View the ABC element through its wire contract.

        Every ABC kind the store holds has a wire form (``to_dict``); the ABC base
        leaves it to the kind, so a kind without one fails loudly where the cap
        asks for it, never passes unmeasured.
        """
        # PY-TS-12 OK: the ABC does not expose the wire surface (``kind``, ``tooltip``,
        # ``to_dict``) the cap measurement needs; every concrete kind does.
        return cast("WireElement", element)

    def _patched_copy(self) -> AbcElement:
        if self._patched is None:
            # A copy is no element of any scene: the transaction in force, if there is
            # one, has nothing to judge, record or undo about it.
            with HandlerWrites.unjudged():
                self._patched = deepcopy(self._element).apply_patch(self._fields)
        return self._patched

    def commit(self) -> None:
        """Patch the element in place."""
        self._element.apply_patch(self._fields)
