"""FrameEndingConflictError — a show that contradicts its frame's held declaration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from punt_lux.wire.model.frame_ending import FrameEnding

__all__ = ["FrameEndingConflictError"]


@final
class FrameEndingConflictError(ValueError):
    """Raised when a show declares an ending its frame already fixed differently.

    A plain exception class for the reason :class:`NestingExceededError` gives:
    ``contextlib`` sets ``__traceback__`` on whatever passes through a
    ``@contextmanager``. :meth:`of` is its named constructor.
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
    def of(cls, frame_id: str, held: FrameEnding, offered: FrameEnding) -> Self:
        """Return the refusal naming ``frame_id``, its held declaration and the offer.

        The frame is named as the caller chose it: the connection prefix the Hub
        scopes ids with is dropped, and an id that was never scoped is named as is.
        """
        try:
            name = ConnectionScopedId.from_composed(frame_id).local_id
        except ValueError:
            name = frame_id
        return cls(
            f"frame {name!r} declares {held.declaration()}; "
            f"this show declares {offered.differences_from(held)}"
        )

    @property
    def reason(self) -> str:
        """Why the show was refused, in the agent's terms."""
        return self._reason

    def __str__(self) -> str:
        return self._reason
