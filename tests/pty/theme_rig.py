"""A dispatch on fake processes, with Displays that send it their theme."""

from __future__ import annotations

from typing import Self

from punt_lux.pty.core import SessionCore
from punt_lux.pty.dispatch import SessionDispatch
from punt_lux.wire.model.messages.menu import ThemeName
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.theme_request import ThemeRequest
from tests.pty.fake_process import FakeFactory, FakeProcess
from tests.pty.peer_link import PeerLink

LIGHT_NOTICE = b"\x1b[?997;2n"
DARK_NOTICE = b"\x1b[?997;1n"
ASK_BACKGROUND = b"\x1b]11;?\x07"
WHITE = b"\x1b]11;rgb:ffff/ffff/ffff\x07"
BLACK = b"\x1b]11;rgb:1616/1616/1616\x07"
TELL_ME = b"\x1b[?2031h"
LIGHT_RED = b"\x1b]4;1;rgb:b3b3/2626/1e1e\x07"


class ThemeRig:
    """The daemon's dispatch with fake programs and any number of Displays."""

    _factory: FakeFactory
    _core: SessionCore
    _dispatch: SessionDispatch
    _links: list[PeerLink]
    _ids: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._factory = FakeFactory()
        self._core = SessionCore(self._factory)
        self._dispatch = SessionDispatch(self._core)
        self._links = []
        self._ids = 0
        return self

    def display(self) -> PeerLink:
        link = PeerLink()
        self._links.append(link)
        return link

    def declare(self, link: PeerLink, theme: ThemeName) -> None:
        """Send ``theme`` on ``link``: its first is a declaration."""
        reply = link.request(self._dispatch, ThemeRequest(self._next(), theme))
        assert isinstance(reply, SuccessReply), reply

    def drop(self, link: PeerLink) -> None:
        self._dispatch.detach(link.peer)
        link.close()

    def start(self, link: PeerLink, sent: bytes = b"") -> FakeProcess:
        """Start a session through a ``new`` from ``link``."""
        reply = link.request(self._dispatch, NewRequest(self._next()))
        assert isinstance(reply, SuccessReply), reply
        process = self._factory.created[-1]
        self.says(process, sent)
        return process

    def program(self, sent: bytes = b"") -> FakeProcess:
        """Start a session as the menu helper does, which declares no theme."""
        return self.start(self.display(), sent)

    def attach(self, link: PeerLink, index: int) -> int:
        """View the ``index``-th session from ``link``; return the channel."""
        name = str(self._core.describe()[index]["session"])
        reply = link.request(self._dispatch, AttachRequest(self._next(), name))
        assert isinstance(reply, SuccessReply), reply
        channel = reply.result["channel"]
        assert isinstance(channel, int)
        return channel

    def types(self, link: PeerLink, channel: int, data: bytes) -> None:
        self._dispatch.receive(link.peer, Frame(channel, FrameKind.DATA, data))

    def says(self, process: FakeProcess, sent: bytes) -> None:
        process.output.append(sent)
        self._dispatch.pump()

    def asked_background(self, process: FakeProcess) -> bytes:
        """Return what ``process`` is told when it asks for the background."""
        return self.asked(process, ASK_BACKGROUND)

    def asked(self, process: FakeProcess, query: bytes) -> bytes:
        """Return what ``process`` is told when it sends ``query``."""
        before = len(process.written)
        self.says(process, query)
        return b"".join(process.written[before:])

    def close(self) -> None:
        for link in self._links:
            link.close()
        self._core.close()

    def _next(self) -> int:
        self._ids += 1
        return self._ids
