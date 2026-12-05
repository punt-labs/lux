"""A failure the daemon raised on purpose, which names its own reply category."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from punt_lux.wire.stream.failure_code import FailureCode


class CodedFailure(ABC):
    """An exception whose text is meant for the caller and whose reply is known.

    An exception is one only by inheriting from this class: one that merely has a
    ``failure`` attribute is not, so its text never reaches a caller.
    """

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Refuse a concrete subclass that leaves ``failure`` abstract.

        Python skips the abstract-method check for exception classes, so a
        subclass that forgot ``failure`` would construct and answer ``None``.
        """
        super().__init_subclass__(**kwargs)
        if getattr(cls.failure, "__isabstractmethod__", False):
            raise TypeError(f"{cls.__name__} must state its failure")

    @property
    @abstractmethod
    def failure(self) -> tuple[FailureCode, bool]:
        """The reply ``(code, retryable)`` for this failure."""
