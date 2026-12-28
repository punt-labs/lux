"""The display-family wire methods :class:`_RestTransport` composes and delegates to."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final
from urllib.parse import urlencode

from pydantic import ValidationError

from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_reply import RestReply
from punt_lux.kernel.display_defaults import DEFAULT_RECV_TIMEOUT
from punt_lux.wire.operations import (
    DisplayInfo,
    DisplayModeState,
    DisplayStateSnapshot,
    OpError,
    Screenshot,
    ThemeState,
    WindowSettings,
)
from punt_lux.wire.operations.display_perf import DisplayPerf

if TYPE_CHECKING:
    from punt_lux.client.rest_transport import HttpTransport

__all__ = ["_DisplayRestOps"]

logger = logging.getLogger(__name__)

# The Hub may queue behind one Display wait before spending its own on the capture.
_SCREENSHOT_PATIENCE = 3 * DEFAULT_RECV_TIMEOUT


@final
class _DisplayRestOps:
    """Wraps the ``/display`` and ``/display-mode`` REST routes."""

    _transport: HttpTransport
    _headers: dict[str, str]
    __slots__ = ("_headers", "_transport")

    def __new__(cls, transport: HttpTransport, headers: dict[str, str]) -> Self:
        self = super().__new__(cls)
        self._transport = transport
        self._headers = headers
        return self

    def get_display_info(self) -> DisplayInfo | OpError:
        """Return the display's backend/geometry through ``GET /display``."""
        call = HttpCall.read("/display", self._headers)
        return RestReply(self._transport.request(call)).read(DisplayInfo)

    def get_display_state(self) -> DisplayStateSnapshot | OpError:
        """Return the Display's widget/frame state through ``GET /display/state``."""
        call = HttpCall.read("/display/state", self._headers)
        return RestReply(self._transport.request(call)).read(DisplayStateSnapshot)

    def get_display_perf(self) -> DisplayPerf | OpError:
        """Return the frame-smoothness readout through ``GET /display/perf``."""
        call = HttpCall.read("/display/perf", self._headers)
        return RestReply(self._transport.request(call)).read(DisplayPerf)

    def get_theme(self) -> ThemeState | OpError:
        """Return the active theme through ``GET /display/theme``."""
        call = HttpCall.read("/display/theme", self._headers)
        return RestReply(self._transport.request(call)).read(ThemeState)

    def get_window_settings(self) -> WindowSettings | OpError:
        """Return the window's settings through ``GET /display/window``."""
        call = HttpCall.read("/display/window", self._headers)
        return RestReply(self._transport.request(call)).read(WindowSettings)

    def read_display_mode(self, repo: str) -> DisplayModeState | OpError:
        """Read a project's display mode through ``GET /display-mode``."""
        query = urlencode({"repo": repo})
        call = HttpCall.read(f"/display-mode?{query}", self._headers)
        return RestReply(self._transport.request(call)).read(DisplayModeState)

    def screenshot(self) -> Screenshot | OpError:
        """Capture the display framebuffer through ``GET /display/screenshot``."""
        call = HttpCall.read("/display/screenshot", self._headers).waiting(
            _SCREENSHOT_PATIENCE
        )
        body = RestReply(self._transport.request(call)).read_json()
        if isinstance(body, OpError):
            return body
        # Not ``RestReply.read``: its error previews the body, which holds the picture.
        try:
            return Screenshot.model_validate(body)
        except ValidationError as exc:
            logger.warning("Screenshot body refused: %s", exc)
            reason = (
                "luxd returned no valid picture; the Hub may be an older version, "
                "run `lux hub restart`"
            )
            return OpError(code="fault", reason=reason)
