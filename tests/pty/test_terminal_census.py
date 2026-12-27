"""The one line ``lux terminal status`` says about a running daemon."""

from __future__ import annotations

from collections.abc import Callable

import pytest

pytest.importorskip("pyghostty")

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.pty.daemon_exchange import (
    DaemonExchange,
    DaemonStalledError,
    SessionRefusedError,
)
from punt_lux.pty.terminal_census import TerminalCensus
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.query_scenes import SceneList, SceneSummary
from punt_lux.wire.stream.control import ControlRequest
from punt_lux.wire.stream.replies import SuccessReply


class _Daemon(DaemonExchange):
    """A daemon that lists ``states`` by session id, or fails with ``error``."""

    _states: dict[str, str]
    _error: Exception | None

    def __new__(cls, states: dict[str, str], error: Exception | None = None) -> _Daemon:
        self = object.__new__(cls)
        self._states, self._error = states, error
        return self

    def ask(self, request: ControlRequest) -> SuccessReply:
        if self._error is not None:
            raise self._error
        rows = [
            {"session": s, "label": s, "state": state}
            for s, state in self._states.items()
        ]
        return SuccessReply(request.request_id, {"sessions": rows})


def _hub(*shown: str, quarantined: str = "") -> Callable[[], SceneList]:
    scenes = [
        SceneSummary(
            scene_id=f"helper/{scene}",
            local_id=scene,
            element_count=1,
            frame_id=scene,
            owners=[],
            status="quarantined" if scene == quarantined else "live",
        )
        for scene in shown
    ]
    return lambda: SceneList(scenes=scenes, frames=[])


def _unreachable_hub() -> SceneList:
    raise HubUnavailableError("luxd is not running")


def _refusing_hub() -> OpError:
    return OpError(code="fault", reason="the store is busy")


def test_it_counts_running_and_held_terminals_and_the_ones_lux_shows() -> None:
    daemon = _Daemon({"a": "running", "b": "held", "c": "running", "d": "exited"})
    hub = _hub("terminal-a", "terminal-b", "terminal-elsewhere", "report")

    said = TerminalCensus(daemon, hub).sentence()

    assert said == "3 terminals, 2 with a frame in Lux"


def test_one_terminal_is_singular_and_a_quarantined_window_is_not_shown() -> None:
    hub = _hub("terminal-a", quarantined="terminal-a")

    said = TerminalCensus(_Daemon({"a": "running"}), hub).sentence()

    assert said == "1 terminal, 0 with a frame in Lux"


def test_with_no_terminals_the_hub_is_not_asked() -> None:
    said = TerminalCensus(_Daemon({}), _unreachable_hub).sentence()

    assert said == "0 terminals, 0 with a frame in Lux"


@pytest.mark.parametrize(
    ("hub", "reason"),
    [(_unreachable_hub, "luxd is not running"), (_refusing_hub, "the store is busy")],
    ids=["unreachable", "refused"],
)
def test_it_says_when_it_cannot_know_what_is_shown(
    hub: Callable[[], SceneList | OpError], reason: str
) -> None:
    said = TerminalCensus(_Daemon({"a": "running"}), hub).sentence()

    assert said == f"1 terminal; how many have a frame in Lux is not known ({reason})"


@pytest.mark.parametrize(
    "error",
    [DaemonStalledError("no hello"), TimeoutError("late"), ConnectionError("hung up")],
    ids=["no-hello", "no-reply", "hung-up"],
)
def test_it_says_when_the_daemon_does_not_answer(error: Exception) -> None:
    said = TerminalCensus(_Daemon({}, error), _unreachable_hub).sentence()

    assert said == (
        "its daemon does not answer, so how many terminals it holds is not known "
        f"({error})"
    )


def test_it_says_why_a_daemon_of_another_build_cannot_say() -> None:
    daemon = _Daemon({}, SessionRefusedError("Run `lux terminal restart`"))

    said = TerminalCensus(daemon, _unreachable_hub).sentence()

    assert said == (
        "how many terminals it holds is not known (Run `lux terminal restart`)"
    )
