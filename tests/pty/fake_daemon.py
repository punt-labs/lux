"""A daemon exchange that answers new, list and kill from a scripted session list."""

from __future__ import annotations

from typing import Self

from punt_lux.pty.daemon_exchange import RetryableRefusalError, SessionRefusedError
from punt_lux.wire.stream.control import ControlRequest
from punt_lux.wire.stream.failure_code import FailureCode
from punt_lux.wire.stream.launcher_requests import LauncherListing, LauncherListRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest


class FakeDaemon:
    """Hand out ``sessions`` in order; ``running`` says whether they still run."""

    _sessions: list[str]
    _started: list[str]
    _killed: list[str]
    _refusal: str
    _retryable: bool
    _code: FailureCode
    _kill_refusal: SessionRefusedError | None
    _new_result: dict[str, object] | None
    _failure: BaseException | None
    _requests: list[NewRequest]
    running: bool
    launchers: tuple[str, ...]
    problems: tuple[str, ...]
    added: int  # how many of the last launchers

    def __new__(cls, *sessions: str) -> Self:
        self = super().__new__(cls)
        self._sessions = list(sessions) or ["t0.1"]
        self._started, self._killed, self._refusal = [], [], ""
        self._retryable, self._code = False, "fault"
        self._kill_refusal = None
        self.running = True
        self.launchers, self.problems, self.added = (), (), 0
        self._new_result, self._failure, self._requests = None, None, []
        return self

    @property
    def requests(self) -> list[NewRequest]:
        return self._requests

    def answer_new_with(self, result: dict[str, object]) -> None:
        """Answer every ``new`` with ``result`` instead of the next session."""
        self._new_result = result

    def go_away(self, error: BaseException) -> None:
        """Fail every request with ``error``, as an unreachable daemon does."""
        self._failure = error

    @property
    def started(self) -> list[str]:
        return self._started

    @property
    def killed(self) -> list[str]:
        return self._killed

    def refuse(
        self, reason: str, *, retryable: bool = False, code: FailureCode = "fault"
    ) -> None:
        self._refusal, self._retryable, self._code = reason, retryable, code

    def refuse_kill(self, reason: str, *, retryable: bool = False) -> None:
        self._kill_refusal = (
            RetryableRefusalError if retryable else SessionRefusedError
        )(reason)

    def allow_kill(self) -> None:
        self._kill_refusal = None

    def ask(self, request: ControlRequest) -> SuccessReply:
        if self._failure is not None:
            raise self._failure
        if self._refusal:
            refusal = RetryableRefusalError if self._retryable else SessionRefusedError
            raise refusal.coded(self._refusal, self._code)
        if isinstance(request, LauncherListRequest):
            listing = LauncherListing(
                self.launchers,
                "/home/u/terminals.toml" if self.problems else "",
                len(self.problems),
                self.problems,
                self.added,
            )
            return SuccessReply(2, listing.to_result())
        if isinstance(request, NewRequest):
            self._requests.append(request)
            if self._new_result is not None:
                return SuccessReply(2, self._new_result)
            self._started.append(self._sessions.pop(0))
            return SuccessReply(2, {"session": self._started[-1]})
        if isinstance(request, KillRequest):
            if self._kill_refusal is not None:
                raise self._kill_refusal
            self._killed.append(request.session)
            return SuccessReply(2, {})
        assert isinstance(request, ListRequest)
        state = "running" if self.running else "exited"
        held = [
            {"session": name, "label": "Terminal", "state": state}
            for name in self._started
            if name not in self._killed
        ]
        return SuccessReply(2, {"sessions": held})
