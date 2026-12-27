"""Which token started each process the daemon still holds."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.wire.stream.new_request import NewRequest

from punt_lux.pty.request_shape import RequestShape

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Launch:
    """One launch the record remembers, under the token that started it."""

    session: str
    shape: RequestShape
    left_behind: bool  # the process never became a recorded session


class LaunchRecord:
    """Name the token behind a held session, for as long as it is held.

    The token memory forgets old launches; a shell that outlives its entry must
    still be named by its token if it survives shutdown.
    """

    _launches: dict[str, Launch]  # by the token that started each

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._launches = {}
        return self

    def record(self) -> list[dict[str, object]]:
        """Return the record for a hand-over."""
        return [
            {
                "token": token,
                "session": launch.session,
                "shape": launch.shape.record(),
                "left_behind": launch.left_behind,
            }
            for token, launch in self._launches.items()
        ]

    def resume(self, launches: tuple[RecordFields, ...]) -> None:
        """Take back the launches recorded before this code started."""
        self._launches = {
            item.text("token"): Launch(
                item.text("session"),
                RequestShape.from_record(item.child("shape")),
                item.flag("left_behind"),
            )
            for item in launches
        }

    def remember(
        self,
        name: str,
        request: NewRequest,
        held: Iterable[str],
        *,
        left_behind: bool = False,
    ) -> None:
        """Record ``request``'s token for ``name``; forget sessions no longer held.

        ``left_behind`` says the process never became a recorded session.
        """
        self.forget_unheld(held)
        if request.token:
            self._launches[request.token] = Launch(
                name, RequestShape.of(request), left_behind
            )

    def forget_unheld(self, held: Iterable[str]) -> None:
        """Forget every session that is not in ``held``."""
        keep = set(held)
        self._launches = {k: v for k, v in self._launches.items() if v.session in keep}

    def session_of(self, request: NewRequest) -> str | None:
        """Return the held session ``request``'s token started, if still recorded.

        Raises:
            SessionRejectedError: The token started a different request.
        """
        shape = RequestShape.of(request)
        launch = self._launches.get(request.token)
        if launch is None:
            return None
        shape.require_repeat_of(launch.shape)
        return launch.session

    def left_behind(self, name: str) -> bool:
        """Whether ``name``'s process was left behind by a failed start."""
        return any(
            launch.session == name and launch.left_behind
            for launch in self._launches.values()
        )

    def log_survivors(self, survivors: Mapping[str, int]) -> None:
        """Log each surviving shell (session name to pid) with its token."""
        tokens = {launch.session: token for token, launch in self._launches.items()}
        for name, pid in survivors.items():
            logger.error(
                "terminal %s: pid %d survived shutdown (token %s)",
                name,
                pid,
                tokens.get(name) or "none",
            )
