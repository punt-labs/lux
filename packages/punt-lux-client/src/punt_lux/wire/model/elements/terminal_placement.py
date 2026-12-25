"""Validated session placement shared by terminal construction and scene validation."""

from __future__ import annotations

from abc import abstractmethod

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.validation import ValidationError
from punt_lux.wire.stream.control_fields import ControlError, ControlFields


class TerminalPlacement(Element):
    @property
    @abstractmethod
    def session(self) -> str: ...

    @staticmethod
    def checked(session: str) -> str:
        ControlFields({"session": session}).session()
        return session

    def validate(self) -> tuple[ValidationError, ...]:
        try:
            self.checked(self.session)
        except ControlError as error:
            return (ValidationError(self.id, "terminal", str(error)),)
        return ()
