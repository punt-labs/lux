"""RenderQuestions -- the questions only the render thread can answer."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.arrivals import QueryAsked
from punt_lux.display.connection.frame_handler import FrameDecision
from punt_lux.wire.model import IntrospectRequest, ListScenesRequest, QueryRequest

if TYPE_CHECKING:
    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.wire.model import Message

logger = logging.getLogger(__name__)

__all__ = ["RenderQuestions"]


@final
class RenderQuestions:
    """Hands each question the connection thread cannot answer to the render thread."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def ask(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        """Pass a question on; a message that is no question is ignored."""
        match message:
            case IntrospectRequest() | ListScenesRequest() | QueryRequest():
                return FrameDecision(arrivals=(QueryAsked(generation, message),))
            case _:
                logger.debug("ignoring %s from %s", type(message).__name__, generation)
                return FrameDecision()
