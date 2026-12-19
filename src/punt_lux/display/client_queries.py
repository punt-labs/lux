"""ClientQueries -- answers the questions a client asks that need render state.

An introspection, a scene listing and a generic query change no scene the display
holds: each is a question, and each answer goes back through the handoff's outbox,
addressed to the asking client's generation. The connection thread answers pings
and the queries that read no render state. This owns the handlers that answer the
generic queries too: the router is told, once, which object answers
``inspect_scene``, the window and theme facts, and a frame's dock state. The
``screenshot`` query alone is held for the next swap, since its answer is the frame
about to be painted. Extracted from :class:`~punt_lux.display.render_loop.RenderLoop`,
which keeps the messages that mutate scenes, menus and identity.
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
    from pathlib import Path

    from punt_lux.display.connection.client_generation import ClientGeneration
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
        scenes: SceneReplica,
        geometry: GeometryRecorder,
        settings: WindowSettings,
        screenshot_dir: Path,
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = handoff
        self._query_router = query_router
        self._screenshots = ScreenshotQueue(
            query_router.record_error, handoff, screenshot_dir
        )
        query_router.register_handler(
            "inspect_scene", SceneInspector(scenes=scenes, geometry=geometry).inspect
        )
        query_router.register_handler("get_display_info", ProcessReport().display_info)
        query_router.register_handler("get_window_settings", settings.window_report)
        query_router.register_handler("get_theme", settings.theme_report)
        query_router.register_handler(
            "set_frame_state", FrameCommands(scenes).set_state
        )
        return self

    def before_swap(self) -> None:
        """Read the frame just drawn for the queued screenshot, if any."""
        self._screenshots.before_swap()

    def after_swap(self) -> None:
        """Answer the queued screenshot, if any, now the frame has been swapped."""
        self._screenshots.after_swap()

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

        ``screenshot`` is the one query answered a frame late: its reply is the
        frame about to be painted, so the requester waits for the next swap
        (:class:`ScreenshotQueue`) instead of being answered here.
        """
        if msg.method == _SCREENSHOT:
            self._screenshots.request(generation)
            return
        resp = self._query_router.handle_query(msg.method, msg.params)
        self._handoff.reply(generation, resp)
