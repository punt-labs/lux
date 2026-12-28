"""The render thread's end of the terminal link the connection thread owns."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from itertools import count

    from punt_lux.display.handoff import Handoff
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.stream.frames import Frame


class PoolLink:
    """Track whether the daemon link is wanted and up, and post its requests.

    Each wanted link carries a fresh id so arrivals from a link given up since
    are recognised and ignored. Pools that succeed one another draw from the same
    ``link_ids``, so a Hub's new pool ignores what was addressed to its retired one.
    """

    _handoff: Handoff
    _hub: HubId
    _link_ids: count[int]
    _link_id: int
    _is_wanted: bool
    _has_replicas: bool  # as last told to the connection thread
    _is_up: bool
    _is_busy: bool

    def __new__(cls, handoff: Handoff, hub: HubId, link_ids: count[int]) -> Self:
        self = super().__new__(cls)
        self._handoff, self._hub = handoff, hub
        self._link_ids = link_ids
        self._link_id = 0
        self._is_wanted = self._is_up = self._is_busy = False
        self._has_replicas = False
        return self

    @property
    def is_up(self) -> bool:
        """Whether the connection thread has reported the daemon connected."""
        return self._is_up

    def accepts(self, link_id: int) -> bool:
        """Return whether an arrival belongs to the current link."""
        return link_id == self._link_id

    def want(self, *, has_replicas: bool) -> None:
        """Ask for the daemon link, and say again when its use changes."""
        if not self._is_wanted:
            self._is_wanted = True
            self._link_id = next(self._link_ids)
        elif has_replicas == self._has_replicas:
            return
        self._has_replicas = has_replicas
        self._handoff.want_terminal(self._hub, self._link_id, has_replicas=has_replicas)

    def release(self) -> None:
        """Tell the connection thread to drop the daemon connection."""
        if self._is_wanted:
            self._is_wanted = False
            self._handoff.release_terminal(self._hub)
        self._is_up = False

    def send(self, frame: Frame) -> None:
        """Post a frame for the daemon while the link is wanted."""
        if self._is_wanted:
            self._handoff.send_terminal(self._hub, frame)

    def up(self) -> None:
        """Record that the daemon connection is open."""
        self._is_up = True

    def down(self) -> None:
        """Record that the daemon connection is gone."""
        self._is_up = False

    def establish(self) -> None:
        """Tell the connection thread the daemon accepted the hello."""
        self._handoff.establish_terminal(self._hub)

    def drop(self, message: str, *, is_refusal: bool) -> None:
        """Ask for a redial under a new link id after a bad stream."""
        self._is_up = False
        self._link_id = next(self._link_ids)
        self._handoff.drop_terminal(
            self._hub, self._link_id, message, is_refusal=is_refusal
        )

    def note_output(self) -> None:
        """Record that terminal output arrived this frame."""
        self._is_busy = True

    def take_busy(self) -> bool:
        """Return whether output arrived since the last call, and clear it."""
        busy, self._is_busy = self._is_busy, False
        return busy
