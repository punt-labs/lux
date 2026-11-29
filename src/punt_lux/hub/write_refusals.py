"""Refusals by the judge: a write the Hub will not make, whichever door it came by.

Both are :class:`~punt_lux.wire.model.handler_writes.WriteRefusedError`, which an
observer fan-out lets through after the other observers have run, so the
transaction that woke the observer rolls back and the agent is told why:

- :class:`NestingExceededError` -- a write that would nest an element's wire form past
  the cap.
- :class:`UnheldTargetError` -- a write to an element no scene the Hub holds contains.

:class:`FrameEndingConflictError` is a show the Hub refuses because the target
frame already carries a different lifetime or close-button action.
"""

from __future__ import annotations

from typing import Self, final

from punt_lux.wire.model.handler_writes import WriteRefusedError

__all__ = ["FrameEndingConflictError", "NestingExceededError", "UnheldTargetError"]


@final
class NestingExceededError(WriteRefusedError, ValueError):
    """Raised when a write would nest an element's wire form past the cap.

    The write seam raises it for an install and a store-level property write; the
    ``update`` path reports the same ``reason`` as a ``WriteRejected`` and the install
    door as a rejection, so the agent reads one message whichever door it used.

    A plain exception class, not a frozen dataclass: ``contextlib`` sets
    ``__traceback__`` on whatever passes through a ``@contextmanager``, which a
    frozen instance refuses. :meth:`of` is its named constructor.
    """

    _reason: str

    def __new__(cls, *args: object) -> Self:
        match args:
            case (str() as reason,):
                pass
            case _:
                msg = f"{cls.__name__} takes (reason: str), got {args!r}"
                raise TypeError(msg)
        refusal = super().__new__(cls, *args)
        refusal._reason = reason
        return refusal

    @classmethod
    def of(cls, reason: str) -> Self:
        """Return the refusal that says ``reason``."""
        return cls(reason)

    @property
    def reason(self) -> str:
        """Why the write was refused, in the agent's terms."""
        return self._reason

    def __str__(self) -> str:
        return self._reason


@final
class UnheldTargetError(WriteRefusedError, LookupError):
    """Raised when a write names an element no scene the Hub holds contains.

    Its scene, and so its nesting cap, cannot be known: the judge refuses it.
    """

    _element_id: str

    def __new__(cls, *args: object) -> Self:
        match args:
            case (str() as element_id,):
                pass
            case _:
                msg = f"{cls.__name__} takes (element_id: str), got {args!r}"
                raise TypeError(msg)
        refusal = super().__new__(cls, *args)
        refusal._element_id = element_id
        return refusal

    @classmethod
    def of(cls, element_id: str) -> Self:
        """Return the refusal for a write to ``element_id``."""
        return cls(element_id)

    @property
    def element_id(self) -> str:
        """The element the write named."""
        return self._element_id

    def __str__(self) -> str:
        return (
            f"write target {self._element_id!r} is installed in no scene the Hub holds"
        )


@final
class FrameEndingConflictError(ValueError):
    """Raised when a show declares an ending its frame's other scenes do not share."""

    @property
    def reason(self) -> str:
        """Why the show was refused, in the agent's terms."""
        return str(self)
