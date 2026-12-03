"""Which token started each process the daemon still holds."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from punt_lux.wire.stream.new_request import NewRequest

from punt_lux.pty.request_shape import RequestShape

logger = logging.getLogger(__name__)


class LaunchRecord:
    """Name the token behind a held session, for as long as it is held.

    The token memory forgets old launches; a shell that outlives its entry must
    still be named by its token if it survives shutdown.
    """

    _launches: dict[str, tuple[str, RequestShape]]  # token to session and request

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._launches = {}
        return self

    def remember(self, name: str, request: NewRequest, held: Iterable[str]) -> None:
        """Record ``request``'s token for ``name``; forget sessions no longer held."""
        keep = set(held)
        self._launches = {k: v for k, v in self._launches.items() if v[0] in keep}
        if request.token:
            self._launches[request.token] = (name, RequestShape.of(request))

    def session_of(self, request: NewRequest) -> str | None:
        """Return the held session ``request``'s token started, if still recorded.

        Raises:
            SessionRejectedError: The token started a different request.
        """
        shape = RequestShape.of(request)
        name, original = self._launches.get(request.token, (None, shape))
        shape.require_repeat_of(original)
        return name

    def log_survivors(self, survivors: Mapping[str, int]) -> None:
        """Log each surviving shell (session name to pid) with its token."""
        tokens = {name: token for token, (name, _) in self._launches.items()}
        for name, pid in survivors.items():
            logger.error(
                "terminal %s: pid %d survived shutdown (token %s)",
                name,
                pid,
                tokens.get(name) or "none",
            )
