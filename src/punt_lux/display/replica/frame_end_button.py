"""FrameEndButton — a frame's close button: whether it is offered and what it sends."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.wire.model.frame_ending import EndAction

__all__ = ["FrameEndButton"]


@final
class FrameEndButton:
    """The close-button action the Hub declared for one frame.

    The Display ends nothing itself (D21): pressing the button sends the owning
    Hub a frame-end invocation, and the Hub checks the declaration and removes
    the content.
    """

    _end_action: EndAction
    __slots__ = ("_end_action",)

    def __new__(cls, end_action: EndAction = "hub_remove") -> Self:
        self = super().__new__(cls)
        self._end_action = end_action
        return self

    @property
    def offered(self) -> bool:
        """Return whether the frame's window shows a close button."""
        return self._end_action != "none"

    def adopt(self, end_action: EndAction) -> None:
        """Take the action the Hub last declared for the frame."""
        self._end_action = end_action

    def request(
        self, frame_id: str, scene_order: Sequence[str], hub_token: str
    ) -> RemoteEventHandlerInvocation:
        """Return the invocation that asks the owning Hub to end ``frame_id``.

        It names the frame's own Hub by ``hub_token``, since two Hubs can hold
        the same local scene and frame ids, and carries the frame's first scene
        for the Hub to check against its own frame.

        Raises:
            ValueError: no close button is offered, or the frame holds no scene
                and so has no owning Hub.
        """
        if not self.offered:
            raise ValueError(f"frame {frame_id!r} offers no close button")
        if not scene_order:
            raise ValueError(f"frame {frame_id!r} holds no scene to route by")
        return RemoteEventHandlerInvocation(
            element_id=frame_id,
            action="frame_end",
            event_kind="frame_end",
            ts=time.time(),
            scene_id=scene_order[0],
            hub_token=hub_token,
        )
