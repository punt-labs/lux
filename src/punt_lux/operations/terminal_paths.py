"""Open the path clicked in a terminal in Files, or say in the terminal why not.

A relative path starts from the folder of the program in that terminal, which
the terminal service is asked for. Each thing that can go wrong is told in a
few words that never repeat the path.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.files_requests import OpenFilesRequest
from punt_lux.wire.operations.service_requests import RelayRequest
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.folder_reply import FolderProblem, FolderReply

if TYPE_CHECKING:
    from punt_lux.hub.path_clicks import PathClick
    from punt_lux.hub.terminal_notices import TerminalNotices
    from punt_lux.wire.operations.files_results import FilesOpened
    from punt_lux.wire.operations.service_results import RelayReply

__all__ = ["PathServices", "TerminalPathOpening"]

logger = logging.getLogger(__name__)

_NO_OWNER = "No agent owns this terminal: nothing opened"
_NO_ANSWER = "The terminal service did not answer; click again"
_NO_FOLDER = "Can't tell which folder that is"
_TERMINAL_WORDS = {
    # A helper from before this operation.
    "not_found": "Restart the terminal service to open this",
    "provider_unavailable": "Can't reach the terminal service",
    "timeout": "The terminal service is slow; click again",
    "provider_lost": _NO_ANSWER,
}
_NOT_THERE = "That path is not there"
# Files' own words may quote the path, and a message is there for anyone who
# inspects the scene to read.
_NOT_OPENED = "Files could not open that"
# How the Hub's relay says a provider lacks the service or the operation, which
# it codes as it codes a missing path.
_UNSERVED = ("Files does not serve", "this helper does not serve")
_PROBLEMS: dict[FolderProblem, str] = {
    "tmux": "Inside tmux only full paths open",
    "deleted": "That program's folder is gone",
    "unreadable": _NO_FOLDER,
    "ended": "This terminal's program has ended: full paths only",
}


class PathServices(Protocol):
    """The two operations a path click needs."""

    def relay(
        self, request: RelayRequest | OpError, *, scope: Scope
    ) -> RelayReply | OpError:
        """Relay a request to the client serving its service."""
        ...

    def open_files(
        self, request: OpenFilesRequest | OpError, *, scope: Scope
    ) -> FilesOpened | OpError:
        """Show a folder or file in the Files window."""
        ...


class _NoFolderError(Exception):
    """There is no folder to start a relative path from; the message says why."""


@final
class TerminalPathOpening:
    """Take one click to its end: the Files window, or words in the terminal."""

    _services: PathServices
    _notices: TerminalNotices
    __slots__ = ("_notices", "_services")

    def __new__(cls, services: PathServices, notices: TerminalNotices) -> Self:
        self = super().__new__(cls)
        self._services, self._notices = services, notices
        return self

    def open(self, click: PathClick) -> None:
        """Open what the click names, waiting on the providers it needs."""
        if not click.current:
            return
        self._notices.clear(click)
        try:
            # As the element's owner, and from its terminal: Files opens its
            # window in that terminal's Room.
            scope = (
                click.bound.scope
                if click.bound
                else Scope.on_behalf_of(self._notices.owner(click)).from_terminal(
                    TerminalOrigin(click.session)
                )
            )
        except LookupError:
            # Its owner has gone, or the terminal has: the latter shows nothing.
            self._notices.say(click, _NO_OWNER)
            return
        if words := self._opened(click, scope):
            self._notices.say(click, words)

    def busy(self, click: PathClick) -> None:
        """Tell a click there was no room for to try again."""
        self._notices.say(click, "Files is busy; click again")

    def _opened(self, click: PathClick, scope: Scope) -> str:
        """Return empty once Files shows the path, else what to say."""
        try:
            path = self._full(click, scope)
        except _NoFolderError as refusal:
            return str(refusal)
        if not click.current:
            return ""
        outcome = self._services.open_files(OpenFilesRequest.parse(path), scope=scope)
        if not isinstance(outcome, OpError):
            return ""
        logger.info("terminal path not opened: code=%s", outcome.code)
        return self._files_words(outcome)

    def _full(self, click: PathClick, scope: Scope) -> str:
        """Return the path as a full one, or raise ``_NoFolderError``."""
        if click.path.startswith(("/", "~")):
            return click.path
        request = RelayRequest(
            service="terminal",
            operation="folder",
            payload={"session": click.session},
        )
        reply = self._services.relay(request, scope=scope)
        if isinstance(reply, OpError):
            logger.info("terminal folder not read: code=%s", reply.code)
            raise _NoFolderError(self._terminal_words(reply))
        try:
            found = FolderReply.from_result(reply.payload)
        except ControlError as error:
            logger.warning("terminal folder reply was malformed")
            raise _NoFolderError(_NO_FOLDER) from error
        if found.problem:
            logger.info("terminal path not opened: code=%s", found.problem)
            raise _NoFolderError(_PROBLEMS[found.problem])
        return f"{found.folder.rstrip('/')}/{click.path}"

    @staticmethod
    def _terminal_words(error: OpError) -> str:
        if error.code == "rejected" and error.reason.startswith("provider busy"):
            return "The terminal service is busy; click again"
        if error.code == "fault" and error.retryable:
            return _NO_ANSWER  # the helper gave up on a stalled daemon
        return _TERMINAL_WORDS.get(error.code, _NO_FOLDER)

    @staticmethod
    def _files_words(error: OpError) -> str:
        match error.code:
            case "not_found" if not error.reason.startswith(_UNSERVED):
                return _NOT_THERE
            case "provider_unavailable":
                return "Files is not running"
            case "timeout":
                return "Files is slow; it may still open"
            case "rejected" if error.reason.startswith("provider busy"):
                return "Files is busy; click again"
            case _:
                return _NOT_OPENED
