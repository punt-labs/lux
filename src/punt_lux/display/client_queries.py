"""ClientQueries -- answers the questions a client asks that need render state.

An introspection, a scene listing and a generic query change no scene the display
holds: each is a question, and each answer goes back through the handoff's outbox,
addressed to the asking client's generation. The connection thread answers pings
and the queries that read no render state. This owns the handlers that answer the
generic queries too: the router is told, once, which object answers
``inspect_scene``, the window and theme facts, and a frame's dock state. The
``screenshot`` query alone is held until the next swap, when the layout has
settled and the renderer can paint the requested Room out of sight.
"""

from __future__ import annotations

import logging
from functools import singledispatchmethod
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.frame_commands import FrameCommands
from punt_lux.display.process_report import ProcessReport
from punt_lux.display.scene_inspector import SceneInspector
from punt_lux.display.screenshot_queue import ScreenshotQueue
from punt_lux.wire.model import (
    IntrospectRequest,
    IntrospectResponse,
    ListScenesRequest,
    ListScenesResponse,
    QueryRequest,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.connection.client_generation import ClientGeneration
    from punt_lux.display.connection.raw_frame import RoomFrame
    from punt_lux.display.geometry import GeometryRecorder
    from punt_lux.display.handoff import Handoff
    from punt_lux.display.query_dispatcher import QueryRouter
    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.window_settings import WindowSettings

logger = logging.getLogger(__name__)

__all__ = ["ClientQueries"]

_SCREENSHOT = "screenshot"


@final
class ClientQueries:
    """Answer introspect, list-scenes, screenshot and generic-query requests."""

    _handoff: Handoff
    _query_router: QueryRouter
    _screenshots: ScreenshotQueue
    __slots__ = ("_handoff", "_query_router", "_screenshots")

    def __new__(
        cls,
        *,
        handoff: Handoff,
        query_router: QueryRouter,
        capture: Callable[[str], RoomFrame],
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = handoff
        self._query_router = query_router
        self._screenshots = ScreenshotQueue(query_router.record_error, handoff, capture)
        return self

    def register(
        self, scenes: SceneReplica, geometry: GeometryRecorder, settings: WindowSettings
    ) -> None:
        """Register the synchronous queries against this Display's live state."""
        query_router = self._query_router
        query_router.register_handler(
            "inspect_scene", SceneInspector(scenes=scenes, geometry=geometry).inspect
        )
        query_router.register_handler("get_display_info", ProcessReport().display_info)
        query_router.register_handler("get_window_settings", settings.window_report)
        query_router.register_handler("get_theme", settings.theme_report)
        query_router.register_handler(
            "set_frame_state", FrameCommands(scenes).set_state
        )

    def departed(self, generation: ClientGeneration) -> None:
        """Discard work still waiting for a disconnected client."""
        self._screenshots.departed(generation)

    def before_swap(self) -> None:
        """Capture the requested Room for the queued screenshot, if any."""
        self._screenshots.before_swap()

    @singledispatchmethod
    def answer(self, request: object, generation: ClientGeneration) -> None:
        """Answer ``request`` to the client ``generation``."""
        msg = f"unhandled question {type(request).__name__} from {generation}"
        self._query_router.record_error("error", msg, "answer")

    @answer.register(IntrospectRequest)
    def _introspect(self, msg: IntrospectRequest, generation: ClientGeneration) -> None:
        """Return the element tree for a scene to the requesting client."""
        qr = self._query_router.handle_query(
            "inspect_scene", {"scene_id": msg.scene_id}
        )
        if qr.error is not None:
            resp = IntrospectResponse(scene_id=msg.scene_id, error=qr.error)
        else:
            resp = IntrospectResponse(
                scene_id=msg.scene_id, elements=qr.result["elements"]
            )
        self._handoff.reply(generation, resp)

    @answer.register(ListScenesRequest)
    def _list_scenes(
        self, _msg: ListScenesRequest, generation: ClientGeneration
    ) -> None:
        """Return the list of active scenes and frames."""
        qr = self._query_router.handle_query("list_scenes", None)
        if qr.error is not None:
            resp = ListScenesResponse(error=qr.error)
        else:
            resp = ListScenesResponse(
                scenes=qr.result["scenes"], frames=qr.result["frames"]
            )
        self._handoff.reply(generation, resp)

    @answer.register(QueryRequest)
    def _query(self, msg: QueryRequest, generation: ClientGeneration) -> None:
        """Dispatch a generic QueryRequest to the registered handler.

        ``screenshot`` waits for the next swap (:class:`ScreenshotQueue`).
        """
        if msg.method == _SCREENSHOT:
            self._screenshots.request(generation, msg)
            return
        self._handoff.reply(generation, self._query_router.respond(msg))
