"""The terminal helper's answers to requests the Hub relays to it (DES-107).

The helper serves the ``terminal`` service for its machine. It validates each
request again, whatever the front door did, then asks its own daemon, which stays
the authority for sessions, ids, labels and launchers. A request that starts a
terminal names a launcher and never carries a command line: an unknown field is
refused here as well as at the front door and in the daemon's own request type.

No rule here depends on who asked. Lux cannot tell a person's call from an agent's,
the Hub requires only that a caller has identified itself, and identity is declared
rather than proved (the same-user, loopback trust model). Each route is gated by
what it can do, not by its caller: a ``new`` names a launcher and nothing else, and
the daemon, not this helper, decides which launchers exist.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.client.request_server import RequestRefusedError
from punt_lux.pty.daemon_exchange import (
    DaemonExchange,
    DaemonStalledError,
    RetryableRefusalError,
    SessionRefusedError,
)
from punt_lux.pty.relayed_request import RelayedRequest
from punt_lux.wire.stream.launcher_changes import (
    LauncherAddRequest,
    LauncherRemoveRequest,
)
from punt_lux.wire.stream.launcher_requests import LauncherListRequest
from punt_lux.wire.stream.session_requests import ListRequest

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.stream.control import ControlRequest

logger = logging.getLogger(__name__)


class TerminalRequests:
    """Answer ``terminal`` requests by asking the local daemon."""

    SERVICE: ClassVar[str] = RelayedRequest.SERVICE
    _RESTART: ClassVar[str] = (
        "luxd-pty did not answer in time; run `lux terminal restart`. If that "
        "gets no answer either, `lux terminal restart --end-programs` ends the "
        "programs in its open terminals"
    )

    _exchange: DaemonExchange

    def __new__(cls, exchange: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._exchange = exchange
        return self

    def serve(
        self, service: str, operation: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        """Answer one relayed request with the daemon's reply payload.

        Raises:
            RequestRefusedError: The request is not ours or not valid, the daemon
                refused it (with its own code), or the daemon could not be reached.
        """
        request = RelayedRequest(service, operation, payload).control_request()
        return self._ask(request)

    def _ask(self, request: ControlRequest) -> Mapping[str, object]:
        try:
            return self._exchange.ask(request).result
        except SessionRefusedError as refusal:
            raise self._relayed(refusal) from refusal
        except DaemonStalledError as error:
            logger.warning("luxd-pty did not answer the hello in time")
            raise RequestRefusedError.coded(
                "fault", self._RESTART, retryable=True
            ) from error
        except TimeoutError as error:
            raise self._unanswered(request) from error
        except OSError as error:
            raise self._unreachable(error) from error

    @staticmethod
    def _relayed(refusal: SessionRefusedError) -> RequestRefusedError:
        """Return the daemon's refusal with its own code and retry decision."""
        return RequestRefusedError.coded(
            refusal.code,
            str(refusal),
            retryable=isinstance(refusal, RetryableRefusalError),
        )

    @classmethod
    def _unanswered(cls, request: ControlRequest) -> RequestRefusedError:
        """Return the fault for a daemon that took too long to answer."""
        logger.warning("luxd-pty did not answer %s in time", type(request).__name__)
        reason = "luxd-pty did not answer in time"
        if isinstance(request, LauncherAddRequest | LauncherRemoveRequest):
            # Unknown whether it took effect, so the caller looks before retrying.
            reason += "; the change may have been made"
            return RequestRefusedError.coded("fault", reason, retryable=False)
        if isinstance(request, ListRequest | LauncherListRequest):
            reason = cls._RESTART
        return RequestRefusedError.coded("fault", reason, retryable=True)

    @staticmethod
    def _unreachable(error: OSError) -> RequestRefusedError:
        """Return the fault for a daemon that could not be reached."""
        logger.warning("terminal request could not reach luxd-pty: %s", error)
        return RequestRefusedError.coded(
            "fault",
            f"luxd-pty could not be reached: {type(error).__name__}; "
            "start it with `lux terminal install`",
            retryable=True,
        )
