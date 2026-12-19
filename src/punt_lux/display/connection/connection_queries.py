"""ConnectionQueries -- the queries the connection thread answers itself."""

from __future__ import annotations

import functools
import time
from typing import TYPE_CHECKING, Any, Self, TypeGuard, final

from punt_lux.display.connection.frame_handler import FrameDecision
from punt_lux.display.connection.render_questions import RenderQuestions
from punt_lux.wire.model import QueryRequest, QueryResponse

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.client_registry import ClientRegistry
    from punt_lux.display.display_log import DisplayLog
    from punt_lux.wire.model import Message

__all__ = ["ConnectionQueries"]


@final
class ConnectionQueries:
    """Answers ``list_clients``, ``list_errors`` and ``list_recent_events``.

    Each reads state the connection thread owns or the thread-safe log, so none
    waits for a frame. Every other query is the render thread's to answer.
    """

    _render: RenderQuestions
    _methods: dict[str, Callable[..., dict[str, Any]]]
    __slots__ = ("_methods", "_render")

    def __new__(
        cls,
        *,
        registry: ClientRegistry,
        log: DisplayLog,
        wall_clock: Callable[[], float] = time.time,
    ) -> Self:
        self = super().__new__(cls)
        self._render = RenderQuestions()
        self._methods = {
            "list_clients": functools.partial(registry.report, wall_clock),
            "list_errors": functools.partial(log.report, "errors"),
            "list_recent_events": functools.partial(log.report, "events"),
        }
        return self

    def decide(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        """Reply to a question this thread answers; pass the rest to the render thread.

        A message that is no question at all means nothing to a Display and is
        ignored.
        """
        if self._is_ours(message):
            return FrameDecision(replies=(self._answer(message),))
        return self._render.ask(generation, message)

    def _is_ours(self, message: Message) -> TypeGuard[QueryRequest]:
        return isinstance(message, QueryRequest) and message.method in self._methods

    def _answer(self, request: QueryRequest) -> QueryResponse:
        try:
            result = self._methods[request.method](**request.params)
        except ValueError as exc:  # a bad count from the caller, not a fault here
            return QueryResponse(method=request.method, error=str(exc))
        return QueryResponse(method=request.method, result=result)
