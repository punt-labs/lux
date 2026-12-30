"""Route QueryRequest messages to handler methods, and keep the display's log."""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.scene_reports import SceneReports
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import QueryRequest

if TYPE_CHECKING:
    from punt_lux.display.display_log import DisplayLog, ErrorSeverity
    from punt_lux.display.replica import SceneReplica
    from punt_lux.wire.model import QueryResponse
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

logger = logging.getLogger(__name__)

_UNSENT = 0  # a peer numbers its queries from one


@final
class QueryRouter:
    """Dispatch query requests to registered handlers.

    Registers the reports it can answer itself -- the scenes it was handed and its
    own log -- and takes every other handler from the object that owns the facts.
    No ImGui dependency: this is routing and the record of what went wrong.
    """

    _log: DisplayLog
    _query_handlers: dict[str, Callable[..., dict[str, Any]]]

    def __new__(
        cls,
        scenes: SceneReplica,
        log: DisplayLog,
        room_of: Callable[[HubScopedKey], int],
    ) -> Self:
        self = super().__new__(cls)
        self._log = log
        reports = SceneReports(scenes, room_of)
        self._query_handlers = {
            "list_scenes": reports.list_scenes,
            "display_state": reports.display_state,
            "list_recent_events": functools.partial(self._log.report, "events"),
            "list_errors": functools.partial(self._log.report, "errors"),
        }
        return self

    def register_handler(
        self, method: str, handler: Callable[..., dict[str, Any]]
    ) -> None:
        """Register the handler that answers a query method name."""
        self._query_handlers[method] = handler

    def handle_query(self, method: str, params: dict[str, Any] | None) -> QueryResponse:
        """Answer a query the Display raises itself, which no peer numbered."""
        return self.respond(
            QueryRequest(id=_UNSENT, method=method, params=params or {})
        )

    def respond(self, request: QueryRequest) -> QueryResponse:
        """Dispatch ``request`` to its registered handler and return the response."""
        method = request.method
        handler = self._query_handlers.get(method)
        if handler is None:
            return request.failed(f"Unknown method: {method}")
        try:
            return request.answered(handler(**request.params))
        except ProgrammerError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("Query handler %s failed: %s", method, exc)
            self._log.record_error("error", str(exc), f"query:{method}")
            return request.failed(str(exc))

    def record_event(self, event: dict[str, Any]) -> None:
        """Append an event dict to the log for introspection."""
        self._log.record_event(event)

    def record_error(
        self, severity: ErrorSeverity, message: str, context: str = ""
    ) -> None:
        """Record an error in the log for introspection."""
        self._log.record_error(severity, message, context)
