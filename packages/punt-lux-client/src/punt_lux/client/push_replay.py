"""PushReplay — what an owner's handshake asks of the pushes the Hub has not applied."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.client.push_buffer import PushBuffer
    from punt_lux.wire.operations import OpError, RenderRequest, SceneShown

__all__ = ["NoPushes", "PushReplay"]


class PushReplay(Protocol):
    """Send again each push the Hub has not applied."""

    def replay(
        self, shown: Callable[[RenderRequest, SceneShown | OpError], None]
    ) -> None:
        """Send each held push; ``shown`` hears the Hub's answer to each."""

    def discard_pending(self, frame_id: str) -> None:
        """Discard buffered content when a new menu click supersedes it."""

    def forget(self, frame_id: str) -> None:
        """Drop the push held for ``frame_id``: its content was ended or removed."""

    def forget_scene(self, scene_id: str) -> None:
        """Drop the push held for ``scene_id``: the owner cleared that scene."""

    def forget_all(self) -> None:
        """Drop every held push."""

    def share(self, pushes: PushBuffer) -> None:
        """Hold unapplied pushes in ``pushes`` from now on, keeping those held."""

    def bequeath(self, heir: PushReplay) -> None:
        """Give ``heir`` the unapplied pushes to share."""


@final
class NoPushes:
    """The replay of an owner that holds no pushes: nothing to send."""

    __slots__ = ()

    def replay(
        self, shown: Callable[[RenderRequest, SceneShown | OpError], None]
    ) -> None:
        """Send nothing."""

    def discard_pending(self, frame_id: str) -> None:
        """Hold no pending pushes."""

    def forget(self, frame_id: str) -> None:
        """Hold nothing, so drop nothing."""

    def forget_scene(self, scene_id: str) -> None:
        """Hold nothing, so drop nothing."""

    def forget_all(self) -> None:
        """Hold nothing, so drop nothing."""

    def share(self, pushes: PushBuffer) -> None:
        """Hold nothing, so keep nothing."""

    def bequeath(self, heir: PushReplay) -> None:
        """Hold nothing, so give nothing."""
