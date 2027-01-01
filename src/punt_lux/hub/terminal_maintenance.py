"""Authenticate local terminal maintenance separately from Room membership."""

from __future__ import annotations

import fcntl
import logging
import os
import secrets
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING, Self, final

from starlette.requests import Request
from starlette.responses import JSONResponse

from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from collections.abc import Generator

    from starlette.types import ASGIApp, Receive, Scope, Send

    from punt_lux.kernel.connection_id import ConnectionId

logger = logging.getLogger(__name__)


@final
class TerminalMaintenance:
    """Keep proof local to the authenticated HTTP request and its exact owner."""

    _owner: ContextVar[ConnectionId | None] = ContextVar("pty_owner", default=None)
    _key = secrets.token_hex(32)
    _app: ASGIApp
    __slots__ = ("_app",)

    def __new__(cls, app: ASGIApp) -> Self:
        self = super().__new__(cls)
        self._app = app
        return self

    @staticmethod
    @contextmanager
    def publication(directory: Path) -> Generator[None]:
        """Serialize ownership checks, port, PID and key changes across Hubs."""
        descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)

    @classmethod
    def publish(cls, directory: Path) -> None:
        """Publish this Hub process's capability in its private runtime directory."""
        key = directory / "pty.key"
        with NamedTemporaryFile(dir=directory, delete=False) as file:
            temporary = Path(file.name)
            try:
                file.write(cls._key.encode("ascii"))
                file.flush()
                temporary.replace(key)
            finally:
                temporary.unlink(missing_ok=True)

    @classmethod
    def retire(cls, directory: Path) -> None:
        """Remove only this process's proof, preserving a successor's publication."""
        try:
            key = directory / "pty.key"
            if secrets.compare_digest(key.read_bytes(), cls._key.encode("ascii")):
                key.unlink()
        except FileNotFoundError:
            return
        except OSError:
            logger.warning("Could not remove terminal maintenance key", exc_info=True)

    @classmethod
    def permits(cls, owner: ConnectionId) -> bool:
        """Require the same owner after transport decoding and operation dispatch."""
        return cls._owner.get() == owner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Reserve terminal writes for the helper, even after it has a listener."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request = Request(scope)
        identity = ClientHeaders.identity_from(request)
        if not identity or not identity.is_terminal_daemon:
            await self._app(scope, receive, send)
            return
        keys = request.headers.getlist("X-Lux-PTY-Key")
        if (
            len(keys) != 1
            or not secrets.compare_digest(keys[0].encode(), self._key.encode())
            or TerminalOrigin.from_headers(request.headers)
        ):
            response = JSONResponse(
                {
                    "detail": "Terminal maintenance unavailable",
                    "code": "rejected",
                    "retryable": False,
                },
                status_code=409,
            )
            await response(scope, receive, send)
            return
        path = scope["path"]
        if path not in ("/menus/callbacks", "/scenes") and not path.startswith(
            "/scenes/"
        ):
            await self._app(scope, receive, send)
            return
        token = self._owner.set(identity.connection_id)
        try:
            await self._app(scope, receive, send)
        finally:
            self._owner.reset(token)
