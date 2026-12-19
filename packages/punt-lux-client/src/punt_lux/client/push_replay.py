"""PushReplay — what an owner's handshake asks of the pushes the Hub has not applied."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.wire.operations import OpError, RenderRequest, SceneShown

__all__ = ["NoPushes", "PushReplay"]


class PushReplay(Protocol):
    """Send again each push the Hub has not applied."""

    def replay(
        self, shown: Callable[[RenderRequest, SceneShown | OpError], None]
    ) -> None:
        """Send each held push; ``shown`` hears the Hub's answer to each."""

    def forget(self, frame_id: str) -> None:
        """Drop the push held for ``frame_id``: the frame was ended."""


@final
class NoPushes:
    """The replay of an owner that holds no pushes: nothing to send."""

    __slots__ = ()

    def replay(
        self, shown: Callable[[RenderRequest, SceneShown | OpError], None]
    ) -> None:
        """Send nothing."""

    def forget(self, frame_id: str) -> None:
        """Hold nothing, so drop nothing."""
