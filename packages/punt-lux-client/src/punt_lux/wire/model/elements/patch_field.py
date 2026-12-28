"""PatchField — boundary coercion for one ``apply_patch`` field (PY-EH-1)."""

from __future__ import annotations

from typing import Self, final

from punt_lux.wire.model.patch_value_error import PatchValueError

__all__ = ["PatchField"]


@final
class PatchField:
    """Coerce a JSON-decoded ``apply_patch`` value for one named field.

    ``Element.apply_patch`` dispatches wire values to the ``_set_<field>`` setters
    as ``object``; a wrong-typed value is a construction bypass, so each coercer
    validates at the boundary and raises ``PatchValueError`` naming the field.
    Binding the name once reads as intent:
    ``self._label = PatchField("label").as_str(value)``.
    """

    _name: str
    __slots__ = ("_name",)

    def __new__(cls, name: str) -> Self:
        self = super().__new__(cls)
        self._name = name
        return self

    def as_str(self, value: object) -> str:
        """Return ``value`` as ``str`` or raise ``PatchValueError``."""
        if not isinstance(value, str):
            msg = f"{self._name} must be str, got {type(value).__name__}"
            raise PatchValueError(msg)
        return value

    def as_optional_str(self, value: object) -> str | None:
        """Return ``value`` as ``str | None`` or raise ``PatchValueError``."""
        if value is None or isinstance(value, str):
            return value
        msg = f"{self._name} must be str or None, got {type(value).__name__}"
        raise PatchValueError(msg)

    def as_bool(self, value: object) -> bool:
        """Return ``value`` as ``bool`` or raise ``PatchValueError``."""
        if not isinstance(value, bool):
            msg = f"{self._name} must be bool, got {type(value).__name__}"
            raise PatchValueError(msg)
        return value

    def as_number(self, value: object) -> float:
        """Return ``value`` as ``float`` — ``int`` coerced, ``bool`` rejected."""
        if isinstance(value, bool) or not isinstance(value, int | float):
            msg = f"{self._name} must be a number, got {type(value).__name__}"
            raise PatchValueError(msg)
        return PatchValueError.float_of(value, self._name)

    def as_int(self, value: object) -> int:
        """Return ``value`` as an ``int`` or raise ``PatchValueError``.

        Rejects ``bool`` (a subclass of ``int``) and ``float``: a selection
        index must be an exact whole number, never a truncated float, so
        ``as_number``'s int-coercion is deliberately not reused here.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            msg = f"{self._name} must be an int, got {type(value).__name__}"
            raise PatchValueError(msg)
        return value

    def as_choice[T](self, value: object, choices: tuple[T, ...]) -> T:
        """Return the member of ``choices`` equal to ``value``, else raise."""
        for choice in choices:
            if choice == value:
                return choice
        msg = f"{self._name} must be one of {choices}; got {value!r}"
        raise PatchValueError(msg)

    def as_optional_number(self, value: object) -> float | None:
        """Return ``value`` as ``float | None`` or raise; ``None`` clears the field.

        The optional twin of ``as_number`` for ``min`` / ``max`` / ``step``.
        """
        return None if value is None else self.as_number(value)

    def as_optional_extent(self, value: object) -> int | None:
        """Read an explicit logical pixel extent; None restores content sizing."""
        extent = self.as_optional_int(value)
        if extent is not None and not 1 <= extent <= 16384:
            message = f"{self._name} must be between 1 and 16384 logical pixels"
            raise PatchValueError(message)
        return extent

    def as_optional_int(self, value: object) -> int | None:
        """Return ``value`` as ``int | None`` or raise; ``None`` clears the field.

        The optional twin of ``as_int`` for an image's ``width`` / ``height``,
        where ``None`` means "use the natural pixel size".
        """
        return None if value is None else self.as_int(value)
