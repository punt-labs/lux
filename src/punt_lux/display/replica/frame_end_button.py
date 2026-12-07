"""FrameEndButton — a frame's close button: whether it is offered and what it sends."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.frame_generation import FrameGeneration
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
    _adopted: FrameGeneration
    _painted: FrameGeneration
    __slots__ = ("_adopted", "_end_action", "_painted")

    def __new__(
        cls,
        end_action: EndAction,
        generation: FrameGeneration,
    ) -> Self:
        self = super().__new__(cls)
        self._end_action = end_action
        self._adopted = generation
        # Nothing is drawn yet, and a press ImGui recorded for an earlier frame of
        # the same window id must not name this showing.
        self._painted = FrameGeneration.never_shown()
        return self

    @property
    def offered(self) -> bool:
        """Return whether the frame's window shows a close button."""
        return self._end_action != "none"

    def adopt(self, end_action: EndAction, generation: FrameGeneration) -> None:
        """Take the action and generation the Hub last declared for the frame.

        The generation names the showing the window is about to draw; a press is
        answered with the one last drawn (:meth:`painted`), since the press landed
        on what the user saw.
        """
        self._end_action = end_action
        self._adopted = generation

    def painted(self, *, pressed: bool = False) -> None:
        """Record that the window now shows the generation last adopted.

        While a press is held on the window, ImGui is still tracking the close
        control for the showing the press began on, and its release will name
        the painted generation. So a press in progress keeps the generation
        already painted; a replacement drawn meanwhile is not named by it.
        """
        if pressed:
            return
        self._painted = self._adopted

    def request(
        self, frame_id: str, scene_order: Sequence[str], hub_token: str
    ) -> RemoteEventHandlerInvocation:
        """Return the invocation that asks the owning Hub to end ``frame_id``.

        It names the frame's own Hub by ``hub_token``, since two Hubs can hold
        the same local scene and frame ids, and carries the frame's first scene
        for the Hub to check against its own frame, and the generation the frame was
        last drawn on, so a press delayed past a re-show ends nothing.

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
            value=self._painted.model_dump(),
            hub_token=hub_token,
        )
