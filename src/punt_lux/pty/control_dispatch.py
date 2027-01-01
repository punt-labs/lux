"""Control operations over authenticated local terminal connections."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.launcher_control import LauncherControl
from punt_lux.pty.peer_admission import PeerAdmission
from punt_lux.pty.session_attach import SessionAttach
from punt_lux.pty.stream_output import StreamPublisher
from punt_lux.wire.stream.control import (
    AttachRequest,
    FolderRequest,
    HelloRequest,
    KillRequest,
    LauncherAddRequest,
    LauncherListRequest,
    LauncherRemoveRequest,
    ListRequest,
    NewRequest,
    RenameRequest,
    Request,
    ThemeRequest,
    WatchRequest,
)
from punt_lux.wire.stream.rename_request import Renamed

if TYPE_CHECKING:
    from punt_lux.pty.peer import Peer
    from punt_lux.pty.session_roster import SessionRoster
    from punt_lux.pty.theme_book import ThemeBook


class ControlDispatch:
    """Negotiate, create, resume, inspect and explicitly terminate sessions."""

    _roster: SessionRoster
    _admission: PeerAdmission
    _attach: SessionAttach
    _launchers: LauncherControl
    _themes: ThemeBook

    def __new__(
        cls, roster: SessionRoster, attach: SessionAttach, themes: ThemeBook
    ) -> Self:
        self = super().__new__(cls)
        self._roster, self._attach, self._themes = roster, attach, themes
        self._admission = PeerAdmission.current()
        self._launchers = LauncherControl(roster.launchers)
        return self

    def execute(self, peer: Peer, request: Request) -> None:
        if isinstance(request, HelloRequest):
            result = self._admission.admit(peer, request)
            StreamPublisher.success(peer, request.request_id, result)
            return
        self._admission.require_ready(peer)
        if isinstance(request, AttachRequest):
            self._roster.require_not_watching(peer)
            self._attach.execute(peer, request)  # it sends its own reply
        else:
            result = self._answer(peer, request)
            StreamPublisher.success(peer, request.request_id, result)

    def _answer(self, peer: Peer, request: Request) -> dict[str, object]:
        """Return what the request asks for; empty when it only wants something done."""
        match request:
            case FolderRequest():
                return self._roster.working_folder(request.session).to_result()
            case ListRequest():
                return {"sessions": self._roster.describe()}
            case LauncherListRequest() | LauncherAddRequest() | LauncherRemoveRequest():
                return self._launchers.answer(request)
            case NewRequest():
                return self._roster.launch(request)
            case RenameRequest():
                label = self._roster.rename(request.session, request.label)
                return Renamed(label).to_result()
            case _:
                self._act(peer, request)
                return {}

    def _act(self, peer: Peer, request: Request) -> None:
        match request:
            case ThemeRequest():
                self._themes.heard(peer, request.theme)
            case WatchRequest():
                self._roster.watch(peer)
            case KillRequest():
                self._roster.kill(request.session)
            case _:
                raise ValueError(f"unsupported operation {request.OP}")
